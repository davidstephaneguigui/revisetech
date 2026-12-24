from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.accounts.decorators import is_regulator
from apps.pedagogy.models import Chapter, Sequence


@login_required
@is_regulator
def regulator_dashboard(request):
    # 1. Default to an empty string for the global view
    open_section = request.GET.get('section', '')
    
    chapters = Chapter.objects.all().order_by('name')
    chapter_tabs = []

    for chapter in chapters:
        seqs = Sequence.objects.filter(chapter=chapter)
        
        # Prepare the lists
        pending_contents = (
            seqs.filter(status='SUBMITTED')
            .annotate(
                session_count=Count('sessions', distinct=True),
                activity_count=Count('sessions__activities', distinct=True),
            )
            .order_by('created_at')
            if open_section in ['', 'contents']
            else []
        )
        second_reviews = (
            seqs.filter(status='VALIDATED', needs_second_review=True)
            .order_by('created_at')
            if open_section in ['', 'second_review']
            else []
        )
        published = (
            seqs.filter(status='VALIDATED')
            .annotate(prescription_count=Count('classes', distinct=True))
            .order_by('-id')
            if open_section in ['', 'published']
            else []
        )
        
        total_actions = len(pending_contents) + len(second_reviews)
        
        # 2. Show the chapter in the global view (and when there are sequences)
        # OR in a specific section (and when there are actions)
        if (not open_section and seqs.exists()) or (open_section and (total_actions > 0 or len(published) > 0)):
            chapter_tabs.append({
                'chapter': chapter,
                'pending_contents': pending_contents,
                'second_reviews': second_reviews,
                'published': published,
                'all_sequences': seqs, # <-- Add all sequences for the global view
                'total_actions': total_actions
            })

    # Sort so chapters with the most actions come first
    chapter_tabs = sorted(chapter_tabs, key=lambda x: x['total_actions'], reverse=True)

    # Build dynamic breadcrumbs according to the section
    section_labels = {
        'contents': 'Contenus',
        'second_review': 'Second avis',
        'published': 'Publiées',
    }
    
    current_section_label = section_labels.get(open_section)
    
    if current_section_label:
        breadcrumbs = [
            {'label': 'Accueil', 'url': reverse('dashboard_home')},
            {'label': current_section_label, 'url': None}
        ]
    else:
        # Clicking "Espace Régulateur" will now show the global view (no None url on Régulateur)
        breadcrumbs = [
            {'label': 'Accueil', 'url': reverse('dashboard_home')},
            {'label': 'Espace Régulateur', 'url': None}
        ]

    context = {
        'chapter_tabs': chapter_tabs,
        'open_section': open_section,
        'breadcrumbs': breadcrumbs,
    }
    
    return render(request, 'review/regulator_home.html', context)


@login_required
@is_regulator
def regulator_chapter_detail(request, chapter_id):
    chapter = get_object_or_404(Chapter, id=chapter_id)
    
    # Strict sort: Intentions (date), then Contenus (date), then second review
    pending_contents = Sequence.objects.filter(chapter=chapter, status='SUBMITTED').order_by('created_at')
    second_reviews = Sequence.objects.filter(chapter=chapter, status='VALIDATED', needs_second_review=True).order_by('created_at')
    published = Sequence.objects.filter(chapter=chapter, status='VALIDATED').order_by('-id')

    # Simple breadcrumbs for a specific chapter
    breadcrumbs = [
        {'label': 'Accueil', 'url': reverse('dashboard_home')},
        {'label': 'Espace Régulateur', 'url': reverse('regulator_dashboard')},
        {'label': chapter.name, 'url': None}
    ]

    context = {
        'chapter': chapter,
        'pending_contents': pending_contents,
        'second_reviews': second_reviews,
        'published': published,
        'breadcrumbs': breadcrumbs,
    }

    return render(request, 'review/regulator_chapter_detail.html', context)