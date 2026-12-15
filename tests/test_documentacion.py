"""Los enlaces relativos de la documentación llevan a ficheros y apartados que existen."""

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CARPETAS = ("docs", "datos-plantilla", "publico-plantilla")
DOCUMENTOS = [RAIZ / "README.md", RAIZ / "web" / "README.md"]
DOCUMENTOS += [p for c in CARPETAS for p in sorted((RAIZ / c).glob("*.md"))]


def anclas(texto: str) -> set[str]:
    """Las que genera GitHub: minúsculas, sin puntuación y con guiones por espacios."""
    sin_codigo = re.sub(r"^```.*?^```", "", texto, flags=re.M | re.S)
    titulos = re.findall(r"^#+ +(.+?) *$", sin_codigo, flags=re.M)
    return {re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titulos}


@pytest.mark.skipif(not (RAIZ / "docs").is_dir(), reason="sin la carpeta docs (imagen de Docker)")
@pytest.mark.parametrize("documento", DOCUMENTOS, ids=lambda p: p.relative_to(RAIZ).as_posix())
def test_enlaces_relativos(documento):
    texto = documento.read_text(encoding="utf-8")
    rotos = []
    for destino in re.findall(r"\]\(([^)\s]+)\)", texto):
        if re.match(r"[a-z]+:", destino):
            continue
        ruta, _, ancla = destino.partition("#")
        fichero = (documento.parent / ruta).resolve() if ruta else documento
        if not fichero.exists() or (ancla and ancla not in anclas(fichero.read_text(encoding="utf-8"))):
            rotos.append(destino)
    assert not rotos
