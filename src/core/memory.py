"""Memoria dual persistente en SQLite:
- Corto plazo: SqliteSaver (checkpointer oficial de LangGraph por thread_id).
- Largo plazo: tabla SQLite por namespace (paciente_id) actualizada automáticamente al final de cada turno.
"""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from src.config import MEMORY_DB_PATH


def get_checkpointer(db_path: Path | str | None = None) -> tuple[SqliteSaver, sqlite3.Connection]:
    """Crea un SqliteSaver persistente en disco seguro para múltiples hilos (Streamlit)."""
    ruta = Path(db_path) if db_path else MEMORY_DB_PATH
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(ruta), check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    checkpointer.setup()
    return checkpointer, conn


class SqliteLongTermStore:
    """Almacén persistente de memoria de largo plazo por paciente_id."""

    def __init__(self, db_path: Path | str | None = None):
        self.ruta = Path(db_path) if db_path else MEMORY_DB_PATH
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._init_table()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.ruta), check_same_thread=False)

    def _init_table(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memoria_largo_plazo (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    namespace TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    resumen TEXT NOT NULL
                )
                """
            )

    def guardar_hecho(self, namespace: str, resumen: str) -> None:
        if not namespace or not resumen.strip():
            return
        ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memoria_largo_plazo (namespace, timestamp, resumen) VALUES (?, ?, ?)",
                (namespace.strip().upper(), ahora, resumen.strip()[:400]),
            )

    def consultar_hechos(self, namespace: str, limit: int = 5) -> list[str]:
        if not namespace:
            return []
        with self._connect() as conn:
            filas = conn.execute(
                """
                SELECT timestamp, resumen FROM memoria_largo_plazo
                WHERE namespace = ?
                ORDER BY id DESC LIMIT ?
                """,
                (namespace.strip().upper(), limit),
            ).fetchall()
        return [f"[{ts}] {txt}" for ts, txt in reversed(filas)]