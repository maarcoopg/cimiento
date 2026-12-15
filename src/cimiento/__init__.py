"""Cimiento: captura diaria con detección de cambios de OpenRTA (Sevilla)."""

from __future__ import annotations

import os
from pathlib import Path

__version__ = "0.3.0"


def raiz() -> Path:
    """Raíz del repositorio de código (donde viven `contracts/` y `config/`).

    Se puede forzar con la variable CIMIENTO_RAIZ (p. ej. en Docker); por defecto
    se asume la estructura `src/cimiento/` del repositorio (instalación editable).
    """
    env = os.environ.get("CIMIENTO_RAIZ")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[2]
