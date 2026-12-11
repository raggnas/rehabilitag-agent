"""Canal determinístico de ingesta de sesiones de marcha (JSON / futuro endpoint REST).

Opera fuera del LLM: valida esquema, rangos físicos del Índice de Simetría (SI)
y existencia del paciente antes de actualizar la ventana de 7 días en SQLite.
"""
import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from src.services.db import (
    insertar_o_actualizar_sesion,
    obtener_paciente,
    registrar_auditoria,
)

_PACIENTE_RE = re.compile(r"^PAC-\d{3}$")


class SesionMarchaInput(BaseModel):
    paciente_id: str = Field(..., description="Identificador del paciente, ej. PAC-001")
    fecha: date = Field(..., description="Fecha de la caminata en formato YYYY-MM-DD")
    si_promedio: float = Field(..., ge=0.0, le=100.0, description="Índice de Simetría (%) entre 0 y 100")
    nota_paciente: str = Field(default="", max_length=500, description="Comentario breve del paciente")

    @field_validator("paciente_id")
    @classmethod
    def validar_paciente_id(cls, v: str) -> str:
        limpio = v.strip().upper()
        if not _PACIENTE_RE.match(limpio):
            raise ValueError("paciente_id debe tener formato PAC-001")
        return limpio

    @field_validator("si_promedio")
    @classmethod
    def validar_si_finito(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v):
            raise ValueError("si_promedio debe ser un número finito")
        return round(v, 2)

    @field_validator("nota_paciente")
    @classmethod
    def sanitizar_nota(cls, v: str) -> str:
        # Elimina caracteres de control no imprimibles conservando texto legible
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", v).strip()


def ingestar_sesion_dict(
    payload: dict[str, Any],
    origen: str = "ingesta_json",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Valida un diccionario de sesión y lo inserta en SQLite registrando auditoría."""
    try:
        sesion = SesionMarchaInput.model_validate(payload)
    except ValidationError as exc:
        errores = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        detalle = "; ".join(errores)
        registrar_auditoria("ingesta_externa", "ingestar_sesion", "denegar", "validacion_pydantic", detalle, db_path)
        return {"ok": False, "error": f"Datos inválidos: {detalle}"}

    paciente = obtener_paciente(sesion.paciente_id, db_path)
    if not paciente:
        msg = f"El paciente {sesion.paciente_id} no existe en el registro."
        registrar_auditoria("ingesta_externa", "ingestar_sesion", "denegar", "paciente_inexistente", msg, db_path)
        return {"ok": False, "error": msg}

    insertar_o_actualizar_sesion(
        paciente_id=sesion.paciente_id,
        fecha=sesion.fecha.isoformat(),
        si_promedio=sesion.si_promedio,
        nota_paciente=sesion.nota_paciente,
        origen=origen,
        db_path=db_path,
    )
    registrar_auditoria(
        "ingesta_externa",
        "ingestar_sesion",
        "permitir",
        "sesion_registrada",
        f"{sesion.paciente_id} | {sesion.fecha.isoformat()} | SI={sesion.si_promedio}%",
        db_path,
    )
    return {
        "ok": True,
        "paciente_id": sesion.paciente_id,
        "fecha": sesion.fecha.isoformat(),
        "si_promedio": sesion.si_promedio,
    }


def ingestar_archivo_json(
    ruta_json: Path | str,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Lee un archivo JSON de caminata y lo procesa con el validador."""
    ruta = Path(ruta_json)
    if not ruta.exists():
        return {"ok": False, "error": f"No se encontró el archivo {ruta}"}
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        registrar_auditoria("ingesta_externa", "ingestar_json", "denegar", "json_corrupto", str(exc), db_path)
        return {"ok": False, "error": f"JSON malformado: {exc.msg}"}

    if not isinstance(contenido, dict):
        return {"ok": False, "error": "El JSON debe contener un objeto con los campos de la sesión."}

    return ingestar_sesion_dict(contenido, origen="ingesta_json", db_path=db_path)


if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent.parent / "data" / "ejemplos_json"
    print("── Prueba 1: JSON válido ──")
    print(ingestar_archivo_json(base / "sesion_valida.json"))
    print("\n── Prueba 2: JSON malformado (fuera de rango y formato inválido) ──")
    print(ingestar_archivo_json(base / "sesion_malformada.json"))