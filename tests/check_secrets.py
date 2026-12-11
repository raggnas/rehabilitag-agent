"""Auditoría rápida de seguridad: verifica que no existan llaves expuestas en el repo."""
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
IGNORAR = {".git", ".venv", "__pycache__", ".env", "rehabilitag.db", "memoria_agente.db"}
PATRONES = [
    ("Gemini API Key", re.compile(r"AIza[0-9A-Za-z\-_]{20,}")),
    ("LangSmith Key", re.compile(r"lsv2_[0-9A-Za-z\-_]{20,}")),
    ("Groq API Key", re.compile(r"gsk_[0-9A-Za-z]{20,}")),
    ("OpenAI Key", re.compile(r"sk-[0-9A-Za-z]{20,}")),
]

hallazgos = []
for ruta in BASE_DIR.rglob("*"):
    if any(parte in IGNORAR for parte in ruta.parts) or not ruta.is_file():
        continue
    if ruta.suffix in {".png", ".jpg", ".db", ".sqlite", ".pyc"}:
        continue
    try:
        texto = ruta.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for nombre, patron in PATRONES:
        if patron.search(texto):
            hallazgos.append((str(ruta.relative_to(BASE_DIR)), nombre))

if hallazgos:
    print("ALERTA — Se encontraron posibles secretos:")
    for archivo, tipo in hallazgos:
        print(f"  - {archivo}: {tipo}")
else:
    print("OK — Cero llaves expuestas en el repositorio.")