import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# .strip() retire les espaces, tabulations et retours à la ligne
api_key = os.environ["DEEPSEEK_API_KEY"].strip()

client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com"
)

stream = client.chat.completions.create(
    model="deepseek-chat",
    messages=[{"role": "user", "content": "Explique la photosynthèse en 5 phrases."}],
    stream=True
)

for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
print()  # saut de ligne final