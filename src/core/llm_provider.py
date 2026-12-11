"""Fábrica de modelos LLM para RehabilitAg.

Desacopla el proveedor del grafo: soporta Groq y Gemini API hoy, y deja preparada
la ruta para un modelo local con OpenVINO (optimum-intel) sin tocar el flujo.
"""
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from src.config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
    LLM_PROVIDER,
)


def get_llm(temperature: float = 0.2):
    """Devuelve la instancia del LLM configurada en .env."""
    if LLM_PROVIDER == "groq":
        if not GROQ_API_KEY:
            raise ValueError("Falta GROQ_API_KEY en el archivo .env.")
        return ChatGroq(
            model=GROQ_MODEL,
            api_key=GROQ_API_KEY,
            temperature=temperature,
            model_kwargs={"parallel_tool_calls": False},
        )

    if LLM_PROVIDER == "gemini":
        if not GEMINI_API_KEY:
            raise ValueError("Falta GEMINI_API_KEY en el archivo .env.")
        return ChatGoogleGenerativeAI(
            model=GEMINI_MODEL,
            google_api_key=GEMINI_API_KEY,
            temperature=temperature,
        )

    if LLM_PROVIDER == "openvino":
        raise NotImplementedError(
            "Backend OpenVINO reservado para despliegue local futuro "
            "(requiere langchain-huggingface + optimum-intel)."
        )

    raise ValueError(f"LLM_PROVIDER no soportado: {LLM_PROVIDER}")