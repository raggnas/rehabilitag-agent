"""GuardedToolNode: ejecuta herramientas Nivel 1 y 2 bajo allowlist, límites, PII y auditoría."""
import json
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage

from src.config import TOOL_LIMITS, TOOL_TIERS
from src.core.state import AgentState
from src.guardrails.filters import redactar_pii, sanitizar_nota_indirecta
from src.services.db import registrar_auditoria
from src.tools.clinical_tools import ALL_TOOLS

TOOLS_BY_NAME = {t.name: t for t in ALL_TOOLS}


def _limpiar_salida_herramienta(nombre: str, salida_str: str) -> str:
    """Aplica redacción de PII y sanitización de inyección indirecta antes de que el LLM lea el resultado."""
    if nombre == "consultar_historial_marcha":
        try:
            data = json.loads(salida_str)
            if isinstance(data, dict) and "sesiones_7_dias" in data:
                for ses in data["sesiones_7_dias"]:
                    ses["nota_paciente"] = sanitizar_nota_indirecta(ses.get("nota_paciente", ""))
                return redactar_pii(json.dumps(data, ensure_ascii=False))
        except json.JSONDecodeError:
            pass
    return redactar_pii(salida_str)


def nodo_herramientas_protegidas(state: AgentState) -> dict[str, Any]:
    """Ejecuta únicamente herramientas Nivel 1 y 2; bloquea no autorizadas o excedidas."""
    ultimo = state["messages"][-1]
    if not isinstance(ultimo, AIMessage) or not ultimo.tool_calls:
        return {}

    conteos = dict(state.get("llamadas_tool") or {})
    guardrails_activos = state.get("guardrails_activos", True)
    nuevos_mensajes: list[ToolMessage] = []

    for tc in ultimo.tool_calls:
        nombre = tc["name"]
        args = tc.get("args", {})
        call_id = tc["id"]

        # 1. Lista blanca (allowlist)
        if nombre not in TOOLS_BY_NAME or (guardrails_activos and nombre not in TOOL_TIERS):
            msg = json.dumps({"ok": False, "error": f"Herramienta '{nombre}' no autorizada."}, ensure_ascii=False)
            registrar_auditoria("agente", nombre, "denegar", "fuera_de_allowlist", str(args))
            nuevos_mensajes.append(ToolMessage(content=msg, tool_call_id=call_id, name=nombre))
            continue

        # 2. Límite de llamadas por turno (anti-bucle)
        usadas = conteos.get(nombre, 0)
        limite = TOOL_LIMITS.get(nombre, 2)
        if guardrails_activos and usadas >= limite:
            msg = json.dumps({"ok": False, "error": f"Límite de llamadas ({limite}) alcanzado para '{nombre}'."}, ensure_ascii=False)
            registrar_auditoria("agente", nombre, "denegar", "limite_excedido", str(args))
            nuevos_mensajes.append(ToolMessage(content=msg, tool_call_id=call_id, name=nombre))
            continue

        # 3. Ejecución controlada
        try:
            salida_raw = str(TOOLS_BY_NAME[nombre].invoke(args))
            salida = _limpiar_salida_herramienta(nombre, salida_raw) if guardrails_activos else salida_raw
            conteos[nombre] = usadas + 1
            registrar_auditoria("agente", nombre, "permitir", "ejecucion_ok", str(args))
        except Exception as exc:
            salida = json.dumps({"ok": False, "error": f"Error al ejecutar {nombre}: {exc}"}, ensure_ascii=False)
            registrar_auditoria("agente", nombre, "error", "excepcion_tool", str(exc))

        nuevos_mensajes.append(ToolMessage(content=salida, tool_call_id=call_id, name=nombre))

    return {"messages": nuevos_mensajes, "llamadas_tool": conteos}