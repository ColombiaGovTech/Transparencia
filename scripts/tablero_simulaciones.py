"""Tablero de lo que sigue simulado en la API, agrupado por el issue que lo reemplaza.

Busca la marca de la convención del #50 (docs/desarrollo/contratos.md): el comentario
`# SIMULADO: lo reemplaza el issue #N` encima de una función, o la palabra SIMULADO en
la docstring de una función o de un módulo. Imprime una tabla en Markdown.

    python3 scripts/tablero_simulaciones.py            # desde la raíz del repositorio
    python3 scripts/tablero_simulaciones.py --json     # para comparar entre cortes

Solo lee archivos; no importa la aplicación ni necesita su entorno.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent / "src" / "app"
MARCA = re.compile(r"SIMULADO\b(.*)")


def issues_de(texto: str) -> list[str]:
    """Números de issue que siguen a la palabra SIMULADO, o ["sin issue"]."""
    marca = MARCA.search(texto)
    if marca is None:
        return []
    numeros = list(dict.fromkeys(re.findall(r"\d+", marca.group(1))))
    return [f"#{n}" for n in numeros] or ["sin issue"]


def comentarios_encima(lineas: list[str], linea_def: int) -> str:
    """Comentarios pegados encima de la línea (1-based) de una definición o de su primer decorador."""
    i = linea_def - 2
    textos = []
    while i >= 0 and lineas[i].strip().startswith("#"):
        textos.append(lineas[i])
        i -= 1
    return "\n".join(textos)


def marcas(archivo: Path) -> list[tuple[str, str, list[str]]]:
    """(módulo, función o '(módulo)', issues) de cada elemento marcado del archivo."""
    fuente = archivo.read_text(encoding="utf-8")
    lineas = fuente.split("\n")
    arbol = ast.parse(fuente)
    modulo = archivo.relative_to(RAIZ).with_suffix("").as_posix()
    encontrados = []
    doc_modulo = ast.get_docstring(arbol) or ""
    # La docstring del módulo solo cuenta si la primera línea dice que el módulo entero es simulado.
    if issues_de(doc_modulo.split("\n", 1)[0]):
        encontrados.append((modulo, "(módulo)", issues_de(doc_modulo.split("\n", 1)[0])))
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        primera = min([nodo.lineno, *(d.lineno for d in nodo.decorator_list)])
        texto = f"{ast.get_docstring(nodo) or ''}\n{comentarios_encima(lineas, primera)}"
        encontrados_issues = issues_de(texto)
        if encontrados_issues:
            encontrados.append((modulo, nodo.name, encontrados_issues))
    return encontrados


def tablero() -> dict[str, list[str]]:
    por_issue: dict[str, list[str]] = defaultdict(list)
    for archivo in sorted(RAIZ.rglob("*.py")):
        for modulo, funcion, issues in marcas(archivo):
            for issue in issues:
                por_issue[issue].append(f"{modulo}.{funcion}" if funcion != "(módulo)" else f"{modulo} (módulo)")
    return dict(sorted(por_issue.items(), key=lambda par: (par[0] == "sin issue", int(par[0][1:]) if par[0][1:].isdigit() else 0)))


def main() -> int:
    datos = tablero()
    if "--json" in sys.argv:
        print(json.dumps(datos, ensure_ascii=False, indent=2))
        return 0
    total = len({f for funciones in datos.values() for f in funciones})
    print(f"{total} elementos simulados en {len(datos)} issues\n")
    print("| Issue | Elementos | Dónde |")
    print("|---|---|---|")
    for issue, funciones in datos.items():
        print(f"| {issue} | {len(funciones)} | {', '.join(f'`{f}`' for f in funciones)} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
