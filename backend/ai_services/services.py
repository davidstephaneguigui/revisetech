# backend/ai_services/services.py
import json

from django.conf import settings
from openai import OpenAI, OpenAIError

MAX_WRITTEN_ANSWER_LENGTH = 2000
WRITTEN_GRADING_COOLDOWN_SECONDS = 30
DEEPSEEK_TIMEOUT_SECONDS = 10.0

class WrittenAnswerError(Exception):
    """Le modèle n'a pas rendu un score exploitable."""


GRADING_INSTRUCTIONS = (
    "Tu corriges la réponse écrite d'un élève. Tu disposes de la réponse "
    "attendue et du vocabulaire attendu. Note la réponse de 0 à 1 : 1 si elle "
    "exprime l'essentiel de la réponse attendue avec le vocabulaire demandé, "
    "0 si elle est vide, hors sujet ou contredit la réponse attendue. Une "
    "formulation différente mais juste vaut la note pleine ; l'orthographe ne "
    "compte pas. Réponds uniquement par un objet JSON "
    '{"score": nombre, "feedback": texte}, sans balise Markdown. Le feedback '
    "fait une phrase, en français, adressée à l'élève."
)


def written_answer_prompt(question, answer):
    """Le message envoyé au modèle pour une question écrite."""
    return (
        f"Question : {question.text}\n"
        f"Réponse attendue : {question.expected_answer}\n"
        f"Vocabulaire attendu : {question.keywords}\n"
        f"Réponse de l'élève : {answer}"
    )


def parse_score(raw):
    """Lit le score et le commentaire rendus par le modèle."""
    try:
        data = json.loads(raw)
        score = float(data["score"])
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise WrittenAnswerError(
            "Le modèle n'a pas rendu un score lisible."
        ) from error
    feedback = str(data.get("feedback", "")).strip()
    return min(max(score, 0.0), 1.0), feedback


class DeepSeekService:
    def __init__(self):
        api_key = getattr(settings, "DEEPSEEK_API_KEY", "")
        if not api_key:
            raise WrittenAnswerError("Le service d'IA n'est pas configuré.")
        self.client = OpenAI(
            api_key=api_key,
            base_url="https://api.deepseek.com",
            timeout=DEEPSEEK_TIMEOUT_SECONDS,
            max_retries=0,
        )

    def complete(self, system, user, max_tokens=300):
        response = self.client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.2,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content

    def generate_explanation(self, concept: str, max_tokens: int = 300) -> str:
        return self.complete(
            "Tu es un professeur qui explique des concepts informatiques simplement.",
            f"Explique le concept suivant à un élève de terminale : {concept}",
            max_tokens=max_tokens,
        )


def score_written_answer(question, answer, service=None):
    """Note une réponse écrite de 0 à 1 avec le modèle."""
    if not getattr(settings, "AI_WRITTEN_GRADING_ENABLED", False):
        raise WrittenAnswerError(
            "La correction écrite par le modèle est désactivée."
        )
    
    if len(str(answer)) > MAX_WRITTEN_ANSWER_LENGTH:
        raise WrittenAnswerError("La réponse écrite est trop longue.")
    service = service or DeepSeekService()
    try:
        raw = service.complete(
            GRADING_INSTRUCTIONS,
            written_answer_prompt(question, answer),
            max_tokens=200,
        )
    except OpenAIError as error:
        raise WrittenAnswerError("La correction écrite n'a pas répondu.") from error
    return parse_score(raw)    