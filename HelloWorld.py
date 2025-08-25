from openai import OpenAI
import os
from dotenv import load_dotenv


load_dotenv()  # will read .env

client = OpenAI()
resp = client.responses.create(
    model="gpt-5",  # ✅ use GPT-5
    input="Say hello world in one sentence."
)
print(resp.output_text)