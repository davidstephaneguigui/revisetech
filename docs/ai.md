# Politique d'usage de l'IA

## Fournisseur

Revisetech utilise l'API DeepSeek (`deepseek-chat`), hors de l'Union
européenne. La clé est lue dans `DEEPSEEK_API_KEY` et n'est jamais écrite
dans le dépôt. Les réglages `DEEPSEEK_BASE_URL` et `DEEPSEEK_MODEL`
permettent de changer de point d'accès ou de modèle sans toucher au code.

Un contrôle minimal est disponible depuis `backend/` :

```bash
./.venv/bin/python manage.py ai_check