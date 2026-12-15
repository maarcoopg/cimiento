"""Atajo de F0: equivale a `python -m collacion perfilar`.

La lógica vive en el paquete `src/collacion/` (perfil, contrato, descarga). La captura
de F0 (`--capturar`) se sustituye por `python -m collacion capturar --datos <repo_datos>`.

Uso:
    python scripts/perfilar_openrta.py [--local fichero.json] [--informe perfil.json]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from collacion.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["perfilar", *sys.argv[1:]]))
