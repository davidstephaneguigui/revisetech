from django.contrib.auth.models import Group
from django.test import TestCase

from apps.accounts.decorators import default_roles
from apps.accounts.models import User
from apps.classroom.models import ActivitySelection, Classe
from apps.pedagogy.models import (
    Activity,
    Chapter,
    Choice,
    Matiere,
    Question,
    Sequence,
    Session,
    SessionActivity,
)

ADMIN = 'Administrateur'

def make_user(username, role_name=None):
    user, created = User.objects.get_or_create(username=username)
    if created:
        user.set_password("password")
        user.save()
    if role_name:
        for name in default_roles(role_name):
            group, _ = Group.objects.get_or_create(name=name)
            user.groups.add(group)
    return user

class RevisetechTestCase(TestCase):
    def _ensure_users(self):
        self.group_regulator, _ = Group.objects.get_or_create(name="Régulateur")
        self.group_designer, _ = Group.objects.get_or_create(name="Concepteur")
        self.group_teacher, _ = Group.objects.get_or_create(name="Enseignant")
        self.group_student, _ = Group.objects.get_or_create(name="Élève")
        self.group_admin, _ = Group.objects.get_or_create(name="Administrateur")

        if not hasattr(self, 'regulator'): self.regulator = make_user("reg", "Régulateur")
        if not hasattr(self, 'regulator2'): self.regulator2 = make_user("reg2", "Régulateur")
        if not hasattr(self, 'regulator3'): self.regulator3 = make_user("reg3", "Régulateur")
        if not hasattr(self, 'designer'): self.designer = make_user("design", "Concepteur")
        if not hasattr(self, 'other_designer'): self.other_designer = make_user("design2", "Concepteur")
        if not hasattr(self, 'teacher'): self.teacher = make_user("teach", "Enseignant")
        if not hasattr(self, 'other_teacher'): self.other_teacher = make_user("teach2", "Enseignant")
        if not hasattr(self, 'student'): self.student = make_user("stud", "Élève")
        if not hasattr(self, 'outsider'): self.outsider = make_user("stud2", "Élève")
        if not hasattr(self, 'admin'): self.admin = make_user("admin", "Administrateur")

    def setUp(self):
        # On crée les utilisateurs ET les objets de base (matière, chapitre, classe)
        self._ensure_base_objects()

    def _ensure_base_objects(self):
        self._ensure_users()
        if not hasattr(self, 'subject') or not self.subject:
            self.subject = Matiere.objects.create(name="Mathématiques", creator=self.designer)
        if not hasattr(self, 'chapter') or not self.chapter:
            self.chapter = Chapter.objects.create(name="Chapitre 1", matiere=self.subject, status="DRAFT")
        if not hasattr(self, 'classe') or not self.classe:
            self.classe = Classe.objects.create(name="6ème A", level="6ème", specialty="Générale", main_teacher=self.teacher)
            self.classe.students.add(self.student)

    def login(self, user):
        self.client.force_login(user)

    def make_sequence(self, status="EN_COURS", name="Séquence de test", **kwargs):
        self._ensure_base_objects()
        kwargs.setdefault('chapter', self.chapter)
        kwargs.setdefault('creator', self.designer)
        return Sequence.objects.create(name=name, status=status, **kwargs)

    def make_session(self, sequence, order=1, name="Séance", status="DRAFT", **kwargs):
        self._ensure_users()
        # Si le nom par défaut est utilisé, on ajoute l'ordre pour qu'ils soient uniques
        if name == "Séance":
            name = f"Séance {order}"
        return Session.objects.create(sequence=sequence, order=order, name=name, objective="Objectif", status=status, **kwargs)

    def make_quiz(self, session, title="Quiz de test", status="DRAFT", questions=1, **kwargs):
        self._ensure_users()
        quiz = Activity.objects.create(title=title, activity_type="QUIZ", status=status, **kwargs)
        quiz.sessions.add(session)
        for i in range(questions):
            q = Question.objects.create(activity=quiz, text=f"Question {i+1}", order=i+1)
            Choice.objects.create(question=q, text="Bonne réponse", is_correct=True)
            Choice.objects.create(question=q, text="Mauvaise réponse", is_correct=False)
        return quiz

    def make_published_quiz(self, questions=1, assign=True, **kwargs):
        seq = self.make_sequence(status="VALIDEE")
        ses = self.make_session(seq, is_validated=True)
        quiz = self.make_quiz(ses, questions=questions, **kwargs)
        SessionActivity.objects.filter(session=ses, activity=quiz).update(is_validated=True)
        if assign:
            self.classe.sequences.add(seq)
            from apps.classroom.models import SessionCompletion
            SessionCompletion.objects.get_or_create(
                classe=self.classe, session=ses, defaults={'is_included': True}
            )
            ActivitySelection.objects.get_or_create(
                classe=self.classe, activity=quiz, defaults={'is_used': True}
            )
        return seq, ses, quiz

    def answers(self, quiz, correct=None):
        ans = {}
        for i, q in enumerate(quiz.questions.all()):
            choice = q.choices.filter(is_correct=True).first() if (correct is None or i < correct) else q.choices.filter(is_correct=False).first()
            if choice:
                ans[str(q.id)] = choice.id
        return ans

    def submit(self, quiz, answers):
        import json

        from django.urls import reverse
        
        self.login(self.student)
        url = reverse('api_submit_quiz', args=[quiz.id])
        return self.client.post(url, data=json.dumps({'answers': answers}), content_type='application/json')