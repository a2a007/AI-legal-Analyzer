import os
from dotenv import load_dotenv
import google.generativeai as genai

load_dotenv()

print("DEBUG: GEMINI_API_KEY =", os.environ.get("GEMINI_API_KEY"))
print("DEBUG: GOOGLE_API_KEY =", os.environ.get("GOOGLE_API_KEY"))

genai.configure(api_key=os.environ.get("GOOGLE_API_KEY"))

print("\n=== MODEL LIST OUTPUT ===\n")

models = genai.list_models()
for m in models:
    print(m)
