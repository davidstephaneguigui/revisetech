from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from apps.accounts.decorators import can_enroll_as_student
from apps.accounts.models import User
from apps.classroom.enrollment import enroll_student
from apps.classroom.forms import JoinClassForm
from apps.classroom.models import Classe
from apps.learning.preview import (
    can_preview_catalogue,
    clear_preview,
    is_catalogue,
    previewed_student,
    set_catalogue,
    set_preview,
)

CATALOGUE_IDENTITY = {
    'firstName': 'Catalogue',
    'lastName': 'élève fictif',
    'username': 'catalogue',
    'classes': [],
}


def arena_data(student):
    """Les données que la SPA attend dans #student-hub-data."""
    return {
        'firstName': student.first_name or student.get_username(),
        'lastName': student.last_name,
        'username': student.get_username(),
        'classes': list(
            student.student_classes.order_by('name').values_list('name', flat=True)
        ),
    }


@login_required
@ensure_csrf_cookie
def student_home(request: HttpRequest) -> HttpResponse:
    if is_catalogue(request):
        return render(request, 'learning/arena.html', {
            'student_data': CATALOGUE_IDENTITY,
            'catalogue': True,
        })

    subject = previewed_student(request)
    if subject is None:
        if request.user.is_superuser or request.user.groups.filter(
            name__in=('Enseignant', 'Concepteur', 'Régulateur', 'Administrateur')
        ).exists():
            return render(request, 'learning/preview_picker.html', {
                'classes': Classe.objects.filter(
                    main_teacher=request.user
                ).prefetch_related('students'),
                'can_preview_catalogue': can_preview_catalogue(request.user),
            })
        subject = request.user
    return render(request, 'learning/arena.html', {
        'student_data': arena_data(subject),
        'previewed': subject if subject != request.user else None,
    })


@require_POST
@login_required
def preview_start(request, student_id):
    student = get_object_or_404(
        User, pk=student_id, student_classes__main_teacher=request.user
    )
    set_preview(request, student)
    return redirect('student_home')


@require_POST
@login_required
def preview_stop(request):
    clear_preview(request)
    return redirect('student_home')


@require_POST
@login_required
def preview_catalogue(request):
    if not can_preview_catalogue(request.user):
        raise PermissionDenied()
    set_catalogue(request)
    return redirect('student_home')


@login_required
def join_class(request):
    """
    Allow a student to join a class using an invitation code.
    """
    if not can_enroll_as_student(request.user):
        return HttpResponseForbidden("Ce formulaire est réservé aux élèves.")

    form = JoinClassForm()

    if request.method == 'POST':
        form = JoinClassForm(request.POST)
        if form.is_valid():
            code = form.cleaned_data['code_invitation'].upper()
            try:
                classe = Classe.objects.get(code_invitation=code)
                enroll_student(classe, request.user)
                messages.success(request, f"Tu as rejoint la classe {classe.name} !")
                return redirect('student_home')
            except Classe.DoesNotExist:
                form.add_error('code_invitation', "Ce code d'invitation n'est pas valide.")

    context = {
        'form': form,
    }
    return render(request, 'learning/join_class.html', context)
