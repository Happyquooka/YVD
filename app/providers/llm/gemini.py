import os
from langchain_google_genai import ChatGoogleGenerativeAI
def get_llm(temperature=.35):
 key=os.getenv("GEMINI_API_KEY","").strip()
 if not key:raise RuntimeError("GEMINI_API_KEY is required; no mock fallback.")
 return ChatGoogleGenerativeAI(model=os.getenv("GEMINI_MODEL","gemini-2.5-flash"),google_api_key=key,temperature=temperature,max_retries=2,timeout=120)
