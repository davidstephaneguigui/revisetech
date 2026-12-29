from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    Custom User Model.
    We use AbstractUser to keep all the default Django features 
    (username, password, email, first_name, last_name, etc.)
    Roles (Student, Teacher, Designer, etc.) will be handled later 
    using Django's native Group and Permission system.
    """
    # You can add custom fields here later (e.g., student_id, phone_number)
    
    def __str__(self):
        return self.username


class StudentActivation(models.Model):
    """Store the current one-time activation code for a student account."""

    student = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="student_activation",
    )
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()


class StudentInvitation(models.Model):
    """One pending e-mail invitation for a provisional student account."""

    student = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="student_invitation",
    )
    email = models.EmailField(verbose_name="Adresse e-mail")
    token_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Invitation de {self.student.username}"