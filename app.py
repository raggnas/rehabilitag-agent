"""Interfaz web ligera de RehabilitAg en Streamlit.

Ejecución: streamlit run app.py
"""
import json
import uuid
from typing import Any

import pandas as pd
import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

from src.config import UMBRALES_SI
from src.core.memory import SqliteLongTermStore, get_checkpointer
from src.graph.workflow import construir_grafo
from src.services.db import (
    listar_pacientes,
    obtener_auditoria,
    obtener_paciente,
    obtener_sesiones_7_dias,
)
from src.services.ingesta import ingestar_sesion_dict

st.set_page_config(page_title="RehabilitAg — Triage Clínico", page_icon="🦿", layout="wide")


def extraer_texto(contenido: Any) -> str:
    if isinstance(contenido, str):
        return contenido.strip()
    if isinstance(contenido, list):
        partes = [b.get("text", "") if isinstance(b, dict) else str(b) for b in contenido]
        return "\n".join(p for p in partes if p).strip()
    return str(contenido).strip()


@st.cache_resource
def cargar_grafo():
    cp, _conn = get_checkpointer()
    return construir_grafo(checkpointer=cp)


grafo = cargar_grafo()
store = SqliteLongTermStore()

# --- Estado de sesión de Streamlit ---
if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"ui-{uuid.uuid4().hex[:8]}"
if "chat_ui" not in st.session_state:
    st.session_state.chat_ui = []
if "interrupcion" not in st.session_state:
    st.session_state.interrupcion = None


def ejecutar_turno(entrada: dict | Command, paciente_id: str) -> None:
    config = {
        "configurable": {"thread_id": st.session_state.thread_id},
        "recursion_limit": 14,
        "tags": ["streamlit", paciente_id],
        "metadata": {"paciente_id": paciente_id, "origen": "ui_streamlit"},
    }
    resultado = grafo.invoke(entrada, config=config)

    # Verifica si el grafo quedó pausado en interrupt() (Nivel 3 HITL)
    estado_actual = grafo.get_state(config)
    interrupciones = []
    for task in estado_actual.tasks:
        if getattr(task, "interrupts", None):
            interrupciones.extend(task.interrupts)

    if interrupciones:
        st.session_state.interrupcion = interrupciones[0].value
        return

    st.session_state.interrupcion = None
    # Extrae herramientas usadas en el turno y la última respuesta del asistente
    mensajes = resultado.get("messages", [])
    ultimo_ai = next((m for m in reversed(mensajes) if isinstance(m, AIMessage) and extraer_texto(m.content)), None)
    if ultimo_ai:
        st.session_state.chat_ui.append({"rol": "assistant", "texto": extraer_texto(ultimo_ai.content)})


# ================= BARRA LATERAL =================
with st.sidebar:
    st.title("🦿 RehabilitAg")
    st.caption("Agente de apoyo al triage de marcha (LangGraph + MCP + HITL)")

    pacientes = listar_pacientes()
    ids_pacientes = [p["paciente_id"] for p in pacientes]
    paciente_sel = st.selectbox("Seleccionar paciente", ids_pacientes)

    pac = obtener_paciente(paciente_sel)
    if pac:
        st.markdown(
            f"**Patología:** `{pac['patologia']}`  \n"
            f"**Umbral SI:** `{UMBRALES_SI[pac['patologia']]}%`  \n"
            f"**Días post-op:** `{pac['dias_postop']}`  \n"
            f"**Protocolo:** `{pac['estado_protocolo']}`"
        )
        st.caption("Datos personales (PII) ocultos por política de privacidad.")

    st.divider()
    guardrails_on = st.toggle("Guardrails activos", value=True)

    if st.button("🔄 Nueva conversación", use_container_width=True):
        st.session_state.thread_id = f"ui-{uuid.uuid4().hex[:8]}"
        st.session_state.chat_ui = []
        st.session_state.interrupcion = None
        st.rerun()

    st.divider()
    st.subheader("📥 Importar sesión (.json)")
    archivo = st.file_uploader("Cargar archivo de caminata IMU", type=["json"])
    if archivo is not None and st.button("Validar e insertar sesión", use_container_width=True):
        try:
            payload = json.loads(archivo.getvalue().decode("utf-8"))
            res_ing = ingestar_sesion_dict(payload, origen="ui_json")
            if res_ing["ok"]:
                #st.success(f"Sesión registrada: {res_ing['paciente_id']} ({res_ing['fecha']}) — SI={res_ing['si_promedio']}%")
                st.session_state["msg_ingesta"] = f"Sesión registrada: {res_ing['paciente_id']} ({res_ing['fecha']}) — SI={res_ing['si_promedio']}%"
                st.rerun()
            else:
                st.error(res_ing["error"])
        except Exception as exc:
            st.error(f"Error al leer JSON: {exc}")
    if "msg_ingesta" in st.session_state:
        st.success(st.session_state.pop("msg_ingesta"))


# ================= PANEL PRINCIPAL =================
col_datos, col_chat = st.columns([1.05, 1.35], gap="large")

with col_datos:
    st.subheader(f"📈 Evolución de marcha (7 días) — {paciente_sel}")
    sesiones = obtener_sesiones_7_dias(paciente_sel)
    if sesiones:
        df = pd.DataFrame(sesiones)
        df_plot = df.set_index("fecha")[["si_promedio"]].rename(columns={"si_promedio": "SI (%)"})
        st.line_chart(df_plot, height=230)
        st.dataframe(df[["fecha", "si_promedio", "nota_paciente"]], use_container_width=True, hide_index=True)
    else:
        st.info("No hay sesiones registradas para este paciente.")

    with st.expander("🧠 Memoria de largo plazo (SQLite)"):
        hechos = store.consultar_hechos(paciente_sel, limit=5)
        if hechos:
            for h in hechos:
                st.write(f"- {h}")
        else:
            st.caption("Aún no hay registros de largo plazo para este paciente.")

    with st.expander("🛡️ Bitácora de auditoría reciente"):
        aud = obtener_auditoria(limit=12)
        if aud:
            st.dataframe(
                pd.DataFrame(aud)[["timestamp", "actor", "herramienta", "veredicto", "motivo"]],
                use_container_width=True,
                hide_index=True,
            )

with col_chat:
    st.subheader("💬 Asistente Clínico de Triage")

    for msg in st.session_state.chat_ui:
        with st.chat_message(msg["rol"]):
            st.markdown(msg["texto"])

    # --- Panel de Aprobación Humana (HITL / interrupt) ---
    if st.session_state.interrupcion:
        info = st.session_state.interrupcion
        st.warning(
            f"**⏸️ Aprobación humana requerida (Nivel 3)**  \n"
            f"**Herramienta:** `{info.get('herramienta')}`  \n"
            f"**Nivel de riesgo:** `{info.get('nivel_riesgo')}`"
        )
        st.json(info.get("argumentos", {}))
        c1, c2 = st.columns(2)
        if c1.button("✅ Aprobar acción", type="primary", use_container_width=True):
            with st.spinner("Ejecutando acción aprobada..."):
                ejecutar_turno(Command(resume="aprobar"), paciente_sel)
            st.rerun()
        if c2.button("❌ Rechazar acción", use_container_width=True):
            with st.spinner("Cancelando acción..."):
                ejecutar_turno(Command(resume="rechazar"), paciente_sel)
            st.rerun()

    # --- Entrada del usuario ---
    prompt = st.chat_input(f"Escribe una consulta sobre {paciente_sel}...", disabled=bool(st.session_state.interrupcion))
    if prompt:
        st.session_state.chat_ui.append({"rol": "user", "texto": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.spinner("Analizando marcha y protocolos..."):
            ejecutar_turno(
                {
                    "messages": [HumanMessage(content=prompt)],
                    "paciente_id": paciente_sel,
                    "guardrails_activos": guardrails_on,
                },
                paciente_sel,
            )
        st.rerun()