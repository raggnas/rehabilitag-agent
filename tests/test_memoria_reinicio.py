"""Prueba empírica de persistencia tras reinicio de proceso (Sección 2 del reporte)."""
import gc
from langchain_core.messages import HumanMessage

from src.core.memory import SqliteLongTermStore, get_checkpointer
from src.graph.workflow import construir_grafo


def probar_reinicio():
    thread_id = "test-reinicio-pac001"
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 12}

    print("── Sesión 1 (antes de reiniciar) ──")
    cp1, conn1 = get_checkpointer()
    grafo1 = construir_grafo(checkpointer=cp1)
    r1 = grafo1.invoke(
        {
            "messages": [HumanMessage(content="Analiza brevemente el estado de PAC-001 y dime si requiere alerta.")],
            "paciente_id": "PAC-001",
            "guardrails_activos": True,
        },
        config=config,
    )
    print("Respuesta 1:", str(r1["messages"][-1].content)[:220], "...\n")

    # Simula reinicio total del proceso destruyendo grafo y conexión en RAM
    conn1.close()
    del grafo1, cp1, conn1
    gc.collect()

    print("── Sesión 2 (después de reiniciar proceso y reabrir SQLite) ──")
    cp2, conn2 = get_checkpointer()
    grafo2 = construir_grafo(checkpointer=cp2)
    r2 = grafo2.invoke(
        {
            "messages": [HumanMessage(content="¿Qué paciente acabamos de revisar y cuál fue su nivel de riesgo?")],
            "paciente_id": "PAC-001",
            "guardrails_activos": True,
        },
        config=config,
    )
    print("Respuesta 2:", str(r2["messages"][-1].content)[:260], "...\n")

    store = SqliteLongTermStore()
    hechos = store.consultar_hechos("PAC-001", limit=3)
    print("Memoria de largo plazo recuperada de SQLite:")
    for h in hechos:
        print(" ", h)
    conn2.close()


if __name__ == "__main__":
    probar_reinicio()