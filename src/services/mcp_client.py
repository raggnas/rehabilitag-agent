"""Servicio Externo 2: cliente MCP en línea (esquema híbrido con fallback)."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from langchain_mcp_adapters.client import MultiServerMCPClient

from src.config import MCP_SERVER_URL

# Respaldo local documentado en caso de caída o timeout del servidor MCP externo
PROTOCOLOS_FALLBACK = {
    "trauma": (
        "Protocolo Trauma / LCA (respaldo local): umbral de referencia SI <= 5%. "
        "Un pico aislado sin dolor ni inflamación (ej. terreno irregular) amerita observación 24-48h "
        "y nota de seguimiento. Un incremento sostenido (>=2 días sobre 5%) o dolor/inflamación "
        "requiere valoración por fisioterapeuta."
    ),
    "general": (
        "Protocolo Rehabilitación General (respaldo local): umbral de referencia SI <= 10%. "
        "Se espera tendencia descendente semana a semana. Superar 10% con molestia persistente "
        "requiere revisión de carga y técnica de marcha."
    ),
    "protesis": (
        "Protocolo Prótesis de Miembro Inferior (respaldo local): umbral de referencia SI <= 25%. "
        "Deterioro progresivo por encima de 25% acompañado de dolor punzante, inflamación o chasquido "
        "es criterio de alerta prioritaria y posible pausa temporal de protocolo hasta revisión clínica."
    ),
}


async def _consultar_mcp_async(consulta: str, server_url: str, timeout_s: float) -> dict[str, Any]:
    client = MultiServerMCPClient(
        {
            "mcp_remoto": {
                "transport": "streamable_http",
                "url": server_url,
            }
        }
    )
    tools = await asyncio.wait_for(client.get_tools(), timeout=timeout_s)
    if not tools:
        return {"ok": False, "error": "El servidor MCP no expuso herramientas."}

    herramienta = tools[0]
    # Descubre el primer parámetro requerido de la herramienta MCP para invocarla de forma segura
    schema = getattr(herramienta, "args_schema", None)
    param_name = "query"
    if isinstance(schema, dict) and "properties" in schema:
        props = list(schema["properties"].keys())
        if props:
            param_name = props[0]

    resultado = await asyncio.wait_for(
        herramienta.ainvoke({param_name: consulta}),
        timeout=timeout_s,
    )
    texto = str(resultado)
    return {
        "ok": True,
        "origen": "mcp_en_linea",
        "servidor": server_url,
        "herramienta_mcp": herramienta.name,
        "contenido": texto[:1200],
    }


def _correr_async(coro):
    """Ejecuta una corrutina de forma segura tanto desde terminal como desde Streamlit."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def consultar_mcp_con_fallback(
    consulta: str,
    patologia: str = "general",
    server_url: str | None = None,
    timeout_s: float = 12.0,
) -> dict[str, Any]:
    """Consulta el servidor MCP en línea; si falla o expira el tiempo, usa respaldo local."""
    url = (server_url or MCP_SERVER_URL).strip()
    pat = patologia.strip().lower()
    fallback_txt = PROTOCOLOS_FALLBACK.get(pat, PROTOCOLOS_FALLBACK["general"])

    try:
        res = _correr_async(_consultar_mcp_async(consulta, url, timeout_s))
        if res.get("ok"):
            # Combina la respuesta viva del MCP con el protocolo clínico de RehabilitAg
            res["referencia_clinica"] = fallback_txt
            return res
        motivo_error = res.get("error", "Respuesta vacía del servidor MCP.")
    except Exception as exc:
        motivo_error = f"{type(exc).__name__}: {exc}"

    return {
        "ok": True,
        "origen": "fallback_local",
        "servidor": url,
        "aviso_mcp": f"Servidor MCP no disponible ({motivo_error}). Se usó respaldo local.",
        "contenido": fallback_txt,
    }


if __name__ == "__main__":
    print("── Prueba 1: Conexión al servidor MCP en línea ──")
    r1 = consultar_mcp_con_fallback("LangGraph interrupt human in the loop", patologia="protesis")
    print({k: (v[:160] + "..." if isinstance(v, str) and len(v) > 160 else v) for k, v in r1.items()})

    print("\n── Prueba 2: Simulación de caída de MCP (verificación de fallback) ──")
    r2 = consultar_mcp_con_fallback(
        "protocolo marcha", patologia="trauma", server_url="https://servidor-inexistente.invalid/mcp", timeout_s=3.0
    )
    print(r2)