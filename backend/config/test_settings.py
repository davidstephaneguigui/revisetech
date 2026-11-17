from .settings import *  # noqa: F403

# Algorithme de mot de passe rapide, réservé aux tests (MD5 au lieu de PBKDF2)
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]