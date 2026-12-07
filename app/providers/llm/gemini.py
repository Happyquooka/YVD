import os
from typing import Optional
from langchain_google_genai import ChatGoogleGenerativeAI
from app.config import get_settings

def get_llm_client(temperature: float = 0.7) -> ChatGoogleGenerativeAI:
    settings = get_settings()
    api_key = settings.gemini_api_key or os.environ.get("GEMINI_API_KEY", "AIzaSyDummyKeyForTesting")
    model_name = settings.gemini_model or "gemini-2.5-flash"
    
    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=temperature,
        convert_system_message_to_human=True
    )
