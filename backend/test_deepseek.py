import os

from openai import OpenAI

# La clé doit être dans une variable d'environnement, jamais en dur
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com"   # Point d'entrée DeepSeek
)

response = client.chat.completions.create(
    model="deepseek-chat",               # deepseek-chat (V3) ou deepseek-reasoner (R1)
    messages=[
        {"role": "system", "content": "Tu es un assistant technique concis."},
        {"role": "user", "content": "Explique en une phrase ce qu'est une vue Django."}
    ],
    temperature=0.3,
    max_tokens=200
)

print(response.choices[0].message.content)