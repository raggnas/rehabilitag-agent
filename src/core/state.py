"""Definición del Estado (State) explícito de LangGraph para RehabilitAg."""
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    paciente_id: str
    nivel_riesgo: str                     # verde | amarillo | rojo | desconocido
    llamadas_tool: dict[str, int]         # contador anti-bucle por herramienta en el turno
    accion_pendiente: dict[str, Any] | None
    aprobacion_humana: str                # ninguna | pendiente | aprobada | rechazada
    bloqueado_por_guardrail: bool
    guardrails_activos: bool              # permite evaluar antes vs. después en LangSmith
    resumen_memoria: str