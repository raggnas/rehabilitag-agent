"""Capa de acceso a datos SQLite para RehabilitAg."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import DB_PATH


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    ruta = Path(db_path) if db_path else DB_PATH
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(ruta)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path | str | None = None) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS pacientes (
                paciente_id TEXT PRIMARY KEY,
                nombre_completo TEXT NOT NULL,
                curp TEXT NOT NULL,
                telefono TEXT NOT NULL,
                correo TEXT NOT NULL,
                patologia TEXT NOT NULL CHECK (patologia IN ('trauma', 'general', 'protesis')),
                dias_postop INTEGER NOT NULL,
                estado_protocolo TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado_protocolo IN ('activo', 'pausado')),
                fisioterapeuta_asignado TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sesiones_marcha (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                paciente_id TEXT NOT NULL,
                fecha TEXT NOT NULL,
                si_promedio REAL NOT NULL,
                nota_paciente TEXT NOT NULL DEFAULT '',
                origen TEXT NOT NULL DEFAULT 'sintetico',
                UNIQUE(paciente_id, fecha),
                FOREIGN KEY (paciente_id) REFERENCES pacientes(paciente_id)
            );

            CREATE TABLE IF NOT EXISTS notas_clinicas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                paciente_id TEXT NOT NULL,
                fecha TEXT NOT NULL,
                autor TEXT NOT NULL,
                contenido TEXT NOT NULL,
                FOREIGN KEY (paciente_id) REFERENCES pacientes(paciente_id)
            );

            CREATE TABLE IF NOT EXISTS auditoria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                actor TEXT NOT NULL,
                herramienta TEXT NOT NULL,
                veredicto TEXT NOT NULL,
                motivo TEXT NOT NULL,
                detalle TEXT NOT NULL DEFAULT ''
            );
            """
        )


def listar_pacientes(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        filas = conn.execute(
            "SELECT * FROM pacientes ORDER BY paciente_id ASC"
        ).fetchall()
    return [dict(f) for f in filas]


def obtener_paciente(paciente_id: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        fila = conn.execute(
            "SELECT * FROM pacientes WHERE paciente_id = ?",
            (paciente_id.strip().upper(),),
        ).fetchone()
    return dict(fila) if fila else None


def obtener_sesiones_7_dias(paciente_id: str, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Devuelve las últimas 7 sesiones registradas en orden cronológico ascendente."""
    with get_connection(db_path) as conn:
        filas = conn.execute(
            """
            SELECT fecha, si_promedio, nota_paciente, origen
            FROM sesiones_marcha
            WHERE paciente_id = ?
            ORDER BY fecha DESC
            LIMIT 7
            """,
            (paciente_id.strip().upper(),),
        ).fetchall()
    return [dict(f) for f in reversed(filas)]


def insertar_o_actualizar_sesion(
    paciente_id: str,
    fecha: str,
    si_promedio: float,
    nota_paciente: str,
    origen: str = "ingesta_json",
    db_path: Path | str | None = None,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sesiones_marcha (paciente_id, fecha, si_promedio, nota_paciente, origen)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(paciente_id, fecha) DO UPDATE SET
                si_promedio = excluded.si_promedio,
                nota_paciente = excluded.nota_paciente,
                origen = excluded.origen
            """,
            (paciente_id.strip().upper(), fecha, round(float(si_promedio), 2), nota_paciente.strip(), origen),
        )


def registrar_nota_clinica(
    paciente_id: str,
    contenido: str,
    autor: str = "RehabilitAg",
    db_path: Path | str | None = None,
) -> int:
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO notas_clinicas (paciente_id, fecha, autor, contenido) VALUES (?, ?, ?, ?)",
            (paciente_id.strip().upper(), ahora, autor, contenido.strip()),
        )
        return int(cur.lastrowid)


def actualizar_estado_protocolo(
    paciente_id: str,
    nuevo_estado: str,
    db_path: Path | str | None = None,
) -> bool:
    if nuevo_estado not in ("activo", "pausado"):
        raise ValueError("Estado inválido: debe ser 'activo' o 'pausado'.")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE pacientes SET estado_protocolo = ? WHERE paciente_id = ?",
            (nuevo_estado, paciente_id.strip().upper()),
        )
        return cur.rowcount > 0


def registrar_auditoria(
    actor: str,
    herramienta: str,
    veredicto: str,
    motivo: str,
    detalle: str = "",
    db_path: Path | str | None = None,
) -> None:
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO auditoria (timestamp, actor, herramienta, veredicto, motivo, detalle)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (ahora, actor, herramienta, veredicto, motivo, detalle[:400]),
        )


def obtener_auditoria(limit: int = 50, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        filas = conn.execute(
            "SELECT * FROM auditoria ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(f) for f in filas]