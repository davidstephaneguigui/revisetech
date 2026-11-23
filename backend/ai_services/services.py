# backend/ai_services/services.py
from django.conf import settings
from openai import OpenAI


class DeepSeekService:
    def __init__(self):
        self.client = OpenAI(
            api_key=settings.DEEPSEEK_API_KEY,   # Définie dans settings.py via os.getenv
            base_url="https://api.deepseek.com"
        )

    def generate_explanation(self, concept: str, max_tokens: int = 300) -> str:
        response = self.client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": "Tu es un professeur qui explique des concepts informatiques simplement."},
                {"role": "user", "content": f"Explique le concept suivant à un élève de terminale : {concept}"}
            ],
            temperature=0.4,
            max_tokens=max_tokens
        )
        return response.choices[0].message.content