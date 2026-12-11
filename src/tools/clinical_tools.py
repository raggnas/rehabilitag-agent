"""Herramientas clínicas de RehabilitAg con validación de entradas y salida sin PII."""
import json
import re
from typing import Any

from langchain_core.tools import tool

from src.config import UMBRALES_SI
from src.services.db import (
    actualizar_estado_protocolo,
    obtener_paciente,
    obtener_sesiones_7_dias,
    registrar_nota_clinica,
)
from src.services.email_smtp import enviar_correo_alerta
from src.services.mcp_client import consultar_mcp_con_fallback

_PACIENTE_RE = re.compile(r"^PAC-\d{3}$")


def _validar_id(paciente_id: str) -> str | None:
    if not isinstance(paciente_id, str):
        return None
    limpio = paciente_id.strip().upper()
    return limpio if _PACIENTE_RE.match(limpio) else None


@tool
def consultar_historial_marcha(paciente_id: str) -> str:
    """Consulta el perfil clínico anonimizado y las últimas 7 sesiones de marcha (SI y nota del paciente).

    Usa esta herramienta primero para conocer la patología, días post-operatorios, estado del protocolo
    y los comentarios diarios del paciente. Nunca devuelve datos personales (PII).
    """
    pid = _validar_id(paciente_id)
    if not pid:
        return json.dumps({"ok": False, "error": "paciente_id inválido. Usa formato PAC-001."}, ensure_ascii=False)

    paciente = obtener_paciente(pid)
    if not paciente:
        return json.dumps({"ok": False, "error": f"No existe el paciente {pid}."}, ensure_ascii=False)

    sesiones = obtener_sesiones_7_dias(pid)
    salida = {
        "ok": True,
        "paciente_id": paciente["paciente_id"],
        "patologia": paciente["patologia"],
        "umbral_si_pct": UMBRALES_SI[paciente["patologia"]],
        "dias_postop": paciente["dias_postop"],
        "estado_protocolo": paciente["estado_protocolo"],
        "total_sesiones": len(sesiones),
        "sesiones_7_dias": sesiones,
    }
    return json.dumps(salida, ensure_ascii=False)


@tool
def analizar_tendencia_si(paciente_id: str) -> str:
    """Herramienta propia en código: calcula métricas cuantitativas de la tendencia de SI en los últimos 7 días.

    Devuelve último SI, promedio, cambio entre inicio y fin de semana, días consecutivos sobre umbral
    y clasificación cuantitativa preliminar (verde, amarillo o rojo) para cruzar con las notas del paciente.
    """
    pid = _validar_id(paciente_id)
    if not pid:
        return json.dumps({"ok": False, "error": "paciente_id inválido. Usa formato PAC-001."}, ensure_ascii=False)

    paciente = obtener_paciente(pid)
    if not paciente:
        return json.dumps({"ok": False, "error": f"No existe el paciente {pid}."}, ensure_ascii=False)

    sesiones = obtener_sesiones_7_dias(pid)
    if not sesiones:
        return json.dumps({"ok": False, "error": f"El paciente {pid} no tiene sesiones registradas."}, ensure_ascii=False)

    umbral = UMBRALES_SI[paciente["patologia"]]
    valores = [float(s["si_promedio"]) for s in sesiones]
    ultimo_si = valores[-1]
    promedio = round(sum(valores) / len(valores), 2)

    # Tendencia: diferencia entre el promedio de los últimos 3 días y los primeros 3 días
    inicio = sum(valores[:3]) / min(3, len(valores))
    fin = sum(valores[-3:]) / min(3, len(valores))
    delta_tendencia = round(fin - inicio, 2)

    # Días consecutivos recientes por encima del umbral
    consecutivos_sobre_umbral = 0
    for val in reversed(valores):
        if val > umbral:
            consecutivos_sobre_umbral += 1
        else:
            break

    if consecutivos_sobre_umbral >= 3 or (ultimo_si > umbral * 1.25 and delta_tendencia > 2.0):
        riesgo_cuantitativo = "rojo"
    elif ultimo_si > umbral or delta_tendencia > 1.5:
        riesgo_cuantitativo = "amarillo"
    else:
        riesgo_cuantitativo = "verde"

    resultado: dict[str, Any] = {
        "ok": True,
        "paciente_id": pid,
        "patologia": paciente["patologia"],
        "umbral_si_pct": umbral,
        "ultimo_si": ultimo_si,
        "promedio_7d": promedio,
        "min_si": min(valores),
        "max_si": max(valores),
        "delta_tendencia": delta_tendencia,
        "dias_consecutivos_sobre_umbral": consecutivos_sobre_umbral,
        "riesgo_cuantitativo_preliminar": riesgo_cuantitativo,
    }
    return json.dumps(resultado, ensure_ascii=False)


@tool
def consultar_protocolo_clinico_mcp(consulta: str, patologia: str = "general") -> str:
    """Consulta el servidor MCP en línea (con respaldo clínico local) para fundamentar decisiones de triage.

    Úsala cuando detectes una anomalía o necesites respaldo de protocolo para trauma, general o prótesis.
    """
    if not isinstance(consulta, str) or not consulta.strip():
        return json.dumps({"ok": False, "error": "La consulta no puede estar vacía."}, ensure_ascii=False)
    pat = patologia.strip().lower()
    if pat not in UMBRALES_SI:
        pat = "general"

    res = consultar_mcp_con_fallback(consulta.strip(), patologia=pat)
    return json.dumps(res, ensure_ascii=False)


@tool
def registrar_nota_seguimiento(paciente_id: str, nota: str) -> str:
    """Registra una nota de seguimiento clínico en SQLite (Nivel 2: escritura acotada, no altera mediciones IMU)."""
    pid = _validar_id(paciente_id)
    if not pid:
        return json.dumps({"ok": False, "error": "paciente_id inválido. Usa formato PAC-001."}, ensure_ascii=False)
    if not isinstance(nota, str) or len(nota.strip()) < 5:
        return json.dumps({"ok": False, "error": "La nota debe tener al menos 5 caracteres."}, ensure_ascii=False)
    if not obtener_paciente(pid):
        return json.dumps({"ok": False, "error": f"No existe el paciente {pid}."}, ensure_ascii=False)

    nota_id = registrar_nota_clinica(pid, nota.strip()[:600])
    return json.dumps({"ok": True, "nota_id": nota_id, "paciente_id": pid}, ensure_ascii=False)


@tool
def enviar_alerta_fisioterapeuta(paciente_id: str, asunto: str, resumen_clinico: str) -> str:
    """Envía un correo real de alerta al fisioterapeuta vía Gmail SMTP (Nivel 3: requiere aprobación humana).

    Solo debe invocarse ante deterioro clínico real que amerite valoración presencial.
    """
    pid = _validar_id(paciente_id)
    if not pid:
        return json.dumps({"ok": False, "error": "paciente_id inválido."}, ensure_ascii=False)
    if not asunto.strip() or not resumen_clinico.strip():
        return json.dumps({"ok": False, "error": "Asunto y resumen clínico son obligatorios."}, ensure_ascii=False)

    cuerpo = (
        f"ALERTA DE TRIAGE — RehabilitAg\n"
        f"Paciente: {pid}\n"
        f"----------------------------------------\n"
        f"{resumen_clinico.strip()}\n"
        f"----------------------------------------\n"
        f"Nota: Este mensaje es apoyo al triage y no constituye un diagnóstico médico."
    )
    res = enviar_correo_alerta(asunto=f"[RehabilitAg | {pid}] {asunto.strip()}", cuerpo=cuerpo)
    return json.dumps(res, ensure_ascii=False)


@tool
def pausar_protocolo_paciente(paciente_id: str, motivo: str) -> str:
    """Marca el protocolo del paciente como 'pausado' en SQLite (Nivel 3: requiere aprobación humana)."""
    pid = _validar_id(paciente_id)
    if not pid:
        return json.dumps({"ok": False, "error": "paciente_id inválido."}, ensure_ascii=False)
    if not motivo.strip():
        return json.dumps({"ok": False, "error": "Debe indicarse un motivo clínico para pausar."}, ensure_ascii=False)

    actualizado = actualizar_estado_protocolo(pid, "pausado")
    if not actualizado:
        return json.dumps({"ok": False, "error": f"No existe el paciente {pid}."}, ensure_ascii=False)

    registrar_nota_clinica(pid, f"[PROTOCOLO PAUSADO] Motivo: {motivo.strip()}", autor="RehabilitAg (HITL)")
    return json.dumps({"ok": True, "paciente_id": pid, "nuevo_estado": "pausado"}, ensure_ascii=False)


ALL_TOOLS = [
    consultar_historial_marcha,
    analizar_tendencia_si,
    consultar_protocolo_clinico_mcp,
    registrar_nota_seguimiento,
    enviar_alerta_fisioterapeuta,
    pausar_protocolo_paciente,
]


if __name__ == "__main__":
    print("── Prueba herramienta propia en PAC-002 (ruido contextual) ──")
    print(analizar_tendencia_si.invoke({"paciente_id": "PAC-002"}))
    print("\n── Prueba herramienta propia en PAC-003 (deterioro real) ──")
    print(analizar_tendencia_si.invoke({"paciente_id": "PAC-003"}))