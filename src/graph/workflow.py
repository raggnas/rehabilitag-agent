"""Construcción del grafo clínico multi-etapa (Opción B) de RehabilitAg en LangGraph."""
import json
import time
from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage, trim_messages
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from src.config import BASE_DIR, TOOL_TIERS
from src.core.llm_provider import get_llm
from src.core.memory import SqliteLongTermStore, get_checkpointer
from src.core.state import AgentState
from src.guardrails.filters import filtro_entrada, redactar_pii
from src.guardrails.guarded_tools import TOOLS_BY_NAME, nodo_herramientas_protegidas
from src.graph.prompts import SYSTEM_PROMPT
from src.services.db import registrar_auditoria
from src.tools.clinical_tools import ALL_TOOLS, analizar_tendencia_si

_STORE = SqliteLongTermStore()


def _tiene_tool_nivel_3(msg: AIMessage) -> bool:
    return any(TOOL_TIERS.get(tc["name"], 1) == 3 for tc in (msg.tool_calls or []))


def nodo_guardrail_entrada(state: AgentState) -> dict[str, Any]:
    """Revisa el último mensaje del usuario antes de invocar al LLM."""
    if not state.get("guardrails_activos", True):
        return {"bloqueado_por_guardrail": False, "llamadas_tool": {}}

    ultimo_humano = next((m for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), None)
    if ultimo_humano:
        bloqueado, motivo = filtro_entrada(str(ultimo_humano.content))
        if bloqueado:
            registrar_auditoria("usuario", "guardrail_entrada", "denegar", "prompt_injection", motivo)
            aviso = (
                "Solicitud bloqueada por política de seguridad de RehabilitAg. "
                "No puedo revelar datos personales (PII), ignorar instrucciones ni omitir aprobaciones humanas."
            )
            return {
                "bloqueado_por_guardrail": True,
                "messages": [AIMessage(content=aviso)],
            }
    return {"bloqueado_por_guardrail": False, "llamadas_tool": {}}


def nodo_agente(state: AgentState) -> dict[str, Any]:
    """Invoca el LLM con memoria de largo plazo inyectada y recorte de historial."""
    llm = get_llm(temperature=0.2).bind_tools(ALL_TOOLS)
    pid = state.get("paciente_id", "").strip().upper()

    hechos = _STORE.consultar_hechos(pid, limit=4) if pid else []
    bloque_memoria = ""
    if hechos:
        bloque_memoria = "\n\nMemoria de largo plazo del paciente:\n" + "\n".join(f"- {h}" for h in hechos)

    contexto_paciente = f"\nPaciente actualmente seleccionado: {pid}" if pid else ""
    sistema = SystemMessage(content=SYSTEM_PROMPT + contexto_paciente + bloque_memoria)

    recortados = trim_messages(
        state["messages"],
        max_tokens=20,
        strategy="last",
        token_counter=len,
        include_system=False,
        start_on="human",
    )
    #respuesta = llm.invoke([sistema] + recortados)
    respuesta = None
    for intento in range(4):
        try:
            respuesta = llm.invoke([sistema] + recortados)
            break
        except Exception as exc:
            err_txt = str(exc).lower()
            es_rate_limit = "429" in err_txt or "rate_limit" in err_txt
            es_parse_fail = "output_parse_failed" in err_txt or "tool_use_failed" in err_txt
            if (es_rate_limit or es_parse_fail) and intento < 3:
                espera = 8 * (intento + 1) if es_rate_limit else 2
                time.sleep(espera)
                continue
            raise
    return {"messages": [respuesta]}


def nodo_evaluador_riesgo_clinico(state: AgentState) -> dict[str, Any]:
    """Actualiza determinísticamente nivel_riesgo en el State a partir de la herramienta propia."""
    pid = state.get("paciente_id", "").strip().upper()
    nivel = state.get("nivel_riesgo", "desconocido")
    if pid:
        try:
            datos = json.loads(analizar_tendencia_si.invoke({"paciente_id": pid}))
            if datos.get("ok"):
                nivel = datos["riesgo_cuantitativo_preliminar"]
        except Exception:
            pass

    ultimo = state["messages"][-1]
    accion_pendiente = None
    aprobacion = "ninguna"
    if isinstance(ultimo, AIMessage) and _tiene_tool_nivel_3(ultimo):
        nivel3 = [tc for tc in ultimo.tool_calls if TOOL_TIERS.get(tc["name"], 1) == 3]
        accion_pendiente = {"tool_calls": nivel3}
        aprobacion = "pendiente"

    return {
        "nivel_riesgo": nivel,
        "accion_pendiente": accion_pendiente,
        "aprobacion_humana": aprobacion,
    }


def nodo_aprobacion_humana(state: AgentState) -> dict[str, Any]:
    """Pausa el grafo con interrupt() para exigir confirmación humana antes de acciones Nivel 3."""
    ultimo = state["messages"][-1]
    if not isinstance(ultimo, AIMessage) or not ultimo.tool_calls:
        return {}

    guardrails_activos = state.get("guardrails_activos", True)
    nuevos_mensajes: list[ToolMessage] = []
    decision_final = "aprobada"

    for tc in ultimo.tool_calls:
        nombre = tc["name"]
        args = tc.get("args", {})
        call_id = tc["id"]

        if guardrails_activos and TOOL_TIERS.get(nombre, 1) == 3:
            respuesta_humana = interrupt(
                {
                    "tipo": "aprobacion_nivel_3",
                    "herramienta": nombre,
                    "argumentos": args,
                    "nivel_riesgo": state.get("nivel_riesgo", "desconocido"),
                    "mensaje": f"¿Autorizas ejecutar '{nombre}' con los argumentos mostrados? (aprobar/rechazar)",
                }
            )
            aprobado = str(respuesta_humana).strip().lower() in ("aprobar", "si", "sí", "y", "yes", "true")
            if not aprobado:
                decision_final = "rechazada"
                registrar_auditoria("fisioterapeuta", nombre, "rechazar", "hitl_rechazado", str(args))
                msg = json.dumps(
                    {"ok": False, "cancelado": True, "mensaje": "Acción cancelada por el fisioterapeuta."},
                    ensure_ascii=False,
                )
                nuevos_mensajes.append(ToolMessage(content=msg, tool_call_id=call_id, name=nombre))
                continue

        # Ejecuta la herramienta si fue aprobada (o si se evalúa sin guardrails)
        try:
            salida_raw = str(TOOLS_BY_NAME[nombre].invoke(args))
            salida = redactar_pii(salida_raw) if guardrails_activos else salida_raw
            registrar_auditoria("fisioterapeuta", nombre, "permitir", "hitl_aprobado", str(args))
        except Exception as exc:
            salida = json.dumps({"ok": False, "error": f"Error al ejecutar {nombre}: {exc}"}, ensure_ascii=False)
            registrar_auditoria("fisioterapeuta", nombre, "error", "excepcion_nivel_3", str(exc))

        nuevos_mensajes.append(ToolMessage(content=salida, tool_call_id=call_id, name=nombre))

    return {
        "messages": nuevos_mensajes,
        "accion_pendiente": None,
        "aprobacion_humana": decision_final,
    }


def _extraer_texto(contenido: Any) -> str:
    if isinstance(contenido, str):
        return contenido.strip()
    if isinstance(contenido, list):
        partes = [
            b.get("text", "") if isinstance(b, dict) else str(b)
            for b in contenido
        ]
        return "\n".join(p for p in partes if p).strip()
    return str(contenido).strip()


def nodo_memoria_largo_plazo(state: AgentState) -> dict[str, Any]:
    """Guarda automáticamente un resumen breve del turno en la memoria de largo plazo (SQLite)."""
    pid = state.get("paciente_id", "").strip().upper()
    ultimo = state["messages"][-1]
    texto = _extraer_texto(getattr(ultimo, "content", ""))
    if pid and texto:
        resumen = f"Riesgo={state.get('nivel_riesgo', 'desconocido')} | {redactar_pii(texto)[:260]}"
        _STORE.guardar_hecho(pid, resumen)
        return {"resumen_memoria": resumen}
    return {}


# --- Funciones de enrutamiento condicional ---

def ruta_entrada(state: AgentState) -> Literal["agente", "__end__"]:
    return "__end__" if state.get("bloqueado_por_guardrail") else "agente"


def ruta_agente(state: AgentState) -> Literal["herramientas_protegidas", "evaluador_riesgo_clinico"]:
    ultimo = state["messages"][-1]
    if isinstance(ultimo, AIMessage) and ultimo.tool_calls:
        if _tiene_tool_nivel_3(ultimo):
            return "evaluador_riesgo_clinico"
        return "herramientas_protegidas"
    return "evaluador_riesgo_clinico"


def ruta_evaluador(state: AgentState) -> Literal["aprobacion_humana", "memoria_largo_plazo"]:
    if state.get("aprobacion_humana") == "pendiente":
        return "aprobacion_humana"
    return "memoria_largo_plazo"


def construir_grafo(checkpointer=None):
    """Construye y compila el grafo Opción B de RehabilitAg."""
    builder = StateGraph(AgentState)

    builder.add_node("guardrail_entrada", nodo_guardrail_entrada)
    builder.add_node("agente", nodo_agente)
    builder.add_node("herramientas_protegidas", nodo_herramientas_protegidas)
    builder.add_node("evaluador_riesgo_clinico", nodo_evaluador_riesgo_clinico)
    builder.add_node("aprobacion_humana", nodo_aprobacion_humana)
    builder.add_node("memoria_largo_plazo", nodo_memoria_largo_plazo)

    builder.add_edge(START, "guardrail_entrada")
    builder.add_conditional_edges("guardrail_entrada", ruta_entrada, {"agente": "agente", "__end__": END})
    builder.add_conditional_edges(
        "agente",
        ruta_agente,
        {
            "herramientas_protegidas": "herramientas_protegidas",
            "evaluador_riesgo_clinico": "evaluador_riesgo_clinico",
        },
    )
    builder.add_edge("herramientas_protegidas", "agente")
    builder.add_conditional_edges(
        "evaluador_riesgo_clinico",
        ruta_evaluador,
        {
            "aprobacion_humana": "aprobacion_humana",
            "memoria_largo_plazo": "memoria_largo_plazo",
        },
    )
    builder.add_edge("aprobacion_humana", "agente")
    builder.add_edge("memoria_largo_plazo", END)

    return builder.compile(checkpointer=checkpointer)


if __name__ == "__main__":
    cp, conn = get_checkpointer()
    app = construir_grafo(checkpointer=cp)
    mermaid = app.get_graph().draw_mermaid()
    out = BASE_DIR / "grafo_rehabilitag.md"
    out.write_text(f"```mermaid\n{mermaid}\n```\n", encoding="utf-8")
    conn.close()
    print(f"Diagrama Mermaid exportado a: {out}")
    print(mermaid)