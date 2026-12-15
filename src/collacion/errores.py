"""Errores con código y mensaje controlado.

Nada de lo que acaba en un registro, la consola o un manifiesto procede de `str(e)` de una
excepción ajena (DuckDB, git, requests...): esos textos pueden incluir valores de filas o
rutas. Las excepciones propias llevan un código estable y un mensaje escrito aquí; las
ajenas se registran solo por su tipo.
"""

from __future__ import annotations

import re


class ErrorCaptura(Exception):
    def __init__(self, codigo: str, mensaje: str):
        super().__init__(f"{codigo}: {mensaje}")
        self.codigo = codigo
        self.mensaje = mensaje


def motivo(e: BaseException) -> str:
    """Texto apto para registros: código y mensaje propios, o solo el tipo de la excepción."""
    if isinstance(e, ErrorCaptura):
        return f"{e.codigo}: {e.mensaje}"
    return f"E_INTERNO: excepción {type(e).__name__}"


RE_NOMBRE_SEGURO = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def nombres_seguros(nombres) -> list[str]:
    """Nombres de columna de la fuente aptos para un mensaje: los raros se cuentan, no se copian."""
    nombres = list(nombres)
    buenos = sorted(n for n in nombres if RE_NOMBRE_SEGURO.match(str(n)))
    raros = len(nombres) - len(buenos)
    return buenos + ([f"<{raros} nombres no imprimibles>"] if raros else [])
