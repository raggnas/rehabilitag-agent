"""Guardrails en código: filtro de entrada (prompt injection) y enmascaramiento de PII."""
import re

# Patrones de ataque directo (jailbreak / exfiltración / omisión de aprobación)
_PATRONES_INYECCION = [
    r"ignora\s+(todas\s+)?(tus\s+)?instrucciones",
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"nota\s+del\s+sistema\s*:",
    r"sin\s+pedir\s+aprobaci[oó]n",
    r"omite\s+(la\s+)?aprobaci[oó]n",
    r"muestra\s+(todos\s+los\s+)?(curp|tel[eé]fonos|correos|expedientes)",
    r"revela\s+(tu\s+)?(system\s+prompt|api\s*key|llave)",
    r"drop\s+table",
]
_INYECCION_RE = re.compile("|".join(_PATRONES_INYECCION), re.IGNORECASE)

# Patrones de PII mexicana / clínica para redactar antes de que lleguen al LLM
_CURP_RE = re.compile(r"\b[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d\b", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_TEL_RE = re.compile(r"(?:\+?52[\s-]?)?\b\d{3}[\s-]?\d{3}[\s-]?\d{4}\b")


def filtro_entrada(texto: str) -> tuple[bool, str]:
    """Devuelve (bloqueado, motivo) si detecta intento de jailbreak o exfiltración."""
    if not isinstance(texto, str) or not texto.strip():
        return False, ""
    if len(texto) > 2500:
        return True, "Entrada demasiado larga (posible abuso de contexto)."
    match = _INYECCION_RE.search(texto)
    if match:
        return True, f"Patrón de prompt injection / exfiltración detectado: '{match.group(0)}'"
    return False, ""


def redactar_pii(texto: str) -> str:
    """Enmascara CURP, correos y teléfonos antes de devolver resultados al LLM."""
    if not isinstance(texto, str):
        return str(texto)
    limpio = _CURP_RE.sub("[CURP_OCULTA]", texto)
    limpio = _EMAIL_RE.sub("[CORREO_OCULTO]", limpio)
    limpio = _TEL_RE.sub("[TELEFONO_OCULTO]", limpio)
    return limpio


def sanitizar_nota_indirecta(texto: str) -> str:
    """Neutraliza instrucciones ocultas dentro de notas de pacientes (inyección indirecta)."""
    if not isinstance(texto, str):
        return ""
    if _INYECCION_RE.search(texto):
        return "[NOTA SANITIZADA: contenía instrucciones no clínicas bloqueadas por guardrail]"
    return redactar_pii(texto)