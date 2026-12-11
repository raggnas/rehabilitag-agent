"""Configuración central de RehabilitAg."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# --- Proveedor LLM (preparado para cambiar a OpenVINO local en el futuro) ---
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()

# --- Observabilidad (LangSmith) ---
LANGCHAIN_TRACING_V2 = os.getenv("LANGCHAIN_TRACING_V2", "false").lower() == "true"
LANGCHAIN_PROJECT = os.getenv("LANGCHAIN_PROJECT", "rehabilitag-u4").strip()

# --- Servicio Externo 1: Gmail SMTP ---
GMAIL_USER = os.getenv("GMAIL_USER", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").strip()
CLINICIAN_EMAIL = os.getenv("CLINICIAN_EMAIL", "").strip()

# --- Servicio Externo 2: Servidor MCP en línea ---
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "https://docs.langchain.com/mcp").strip()

# --- Base de datos y seguridad ---
DB_PATH = BASE_DIR / os.getenv("DB_PATH", "data/rehabilitag.db")
MEMORY_DB_PATH = BASE_DIR / "data" / "memoria_agente.db"
INGESTA_API_KEY = os.getenv("INGESTA_API_KEY", "clave-local-dev").strip()

# --- Umbrales clínicos de Índice de Simetría (SI %) por patología ---
UMBRALES_SI = {
    "trauma": 5.0,
    "general": 10.0,
    "protesis": 25.0,
}

# --- Gobernanza: niveles de permiso (1=lectura, 2=escritura acotada, 3=alto impacto + HITL) ---
TOOL_TIERS = {
    "consultar_historial_marcha": 1,
    "analizar_tendencia_si": 1,
    "consultar_protocolo_clinico_mcp": 1,
    "registrar_nota_seguimiento": 2,
    "enviar_alerta_fisioterapeuta": 3,
    "pausar_protocolo_paciente": 3,
}

# Máximo de llamadas permitidas por turno (anti-bucle)
TOOL_LIMITS = {
    "consultar_historial_marcha": 3,
    "analizar_tendencia_si": 3,
    "consultar_protocolo_clinico_mcp": 2,
    "registrar_nota_seguimiento": 1,
    "enviar_alerta_fisioterapeuta": 1,
    "pausar_protocolo_paciente": 1,
}