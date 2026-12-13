"""Cifras públicas por zona con mínimo de personas y supresión (ADR 0008). SIMULADO: lo reemplaza el issue #20.

Función pura: recibe hechos ya reducidos (zona y persona, sin nombres ni documentos) y
devuelve el corte. El real lo calcula la base con una función SQL; esta simulación existe
para que el mapa y las tablas se construyan contra cifras con la forma y las reglas finales.

Reglas que aplica:
- k mide personas distintas, no registros: cinco negocios de una persona no cumplen.
- Una cifra con 1 a k-1 personas se publica como "menos de k". El cero se publica.
- Supresión secundaria: si el total de una ciudad queda deducible por diferencia (el total
  menos lo publicado da entre 1 y k-1), se suprime la siguiente zona más pequeña.
- Complemento: personas registradas menos personas atendidas es 0 o al menos k; si no,
  se suprime lo atendido.
- Embudo por ciudad (pasos I4 y C2): registradas, con apoyo, con entrega y atendidas, cada paso
  subconjunto del anterior. Registradas y atendidas son las mismas celdas de la ciudad, así que
  lo que una vista oculta la otra también lo oculta. Si entre dos pasos publicados la diferencia
  queda entre 1 y k-1, se suprime uno de los dos: el del medio si lo hay, y si no, el de abajo.
"""

from __future__ import annotations

import re
from typing import Any

K_MINIMO = 5
METRICAS = (
    "personas_registradas", "negocios_registrados", "personas_atendidas",
    "entregas_programadas", "entregas_reportadas", "entregas_confirmadas",
)
GRUPOS_DE_ENTREGA = {
    "programada": "entregas_programadas", "asignada": "entregas_programadas", "en_camino": "entregas_programadas",
    "reportada": "entregas_reportadas", "confirmada": "entregas_confirmadas",
}  # la observada no se publica: es una vista operativa de la entidad
# Pasos del embudo en orden; los dos del medio solo existen por ciudad, nunca por zona.
EMBUDO = ("personas_registradas", "personas_con_apoyo", "personas_con_entrega", "personas_atendidas")
SOLO_CIUDAD = ("personas_con_apoyo", "personas_con_entrega")
PRIMARIA, SECUNDARIA, COMPLEMENTO = "primaria", "secundaria", "complemento"

_CLAVES_PROHIBIDAS = (
    "documento", "telefono", "nombre", "seudonimo", "contacto", "coordinates", "ubicacion", "usuario_id", "beneficiario_id",
)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def calcular(
    zonas: dict[str, str],
    negocios: list[tuple[str, str]],
    atendidas: set[tuple[str, str]],
    entregas: list[tuple[str, str, str]],
    k: int = K_MINIMO,
    con_apoyo: set[tuple[str, str]] | None = None,
    con_entrega: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """`zonas`: código a ciudad. `negocios`: (zona, persona) por negocio. `atendidas`: (zona, persona) de quien
    tiene negocio en la zona y una entrega confirmada. `entregas`: (zona, grupo, persona) por entrega.
    `con_apoyo` y `con_entrega`: (zona, persona) de quien tiene negocio en la zona y alguna entrega
    programada, reportada o confirmada, o alguna reportada o confirmada; solo se publican por ciudad.

    Devuelve {"k", "zonas": [...], "ciudades": [...]} con cada cifra como celda
    {"valor": entero o None, "etiqueta": texto, "suprimida": None o el motivo}.
    """
    if k < K_MINIMO:
        raise ValueError(f"k no puede ser menor que {K_MINIMO} (ADR 0008).")
    por_ciudad: dict[str, list[str]] = {}
    for codigo, ciudad in sorted(zonas.items()):
        por_ciudad.setdefault(ciudad, []).append(codigo)

    personas: dict[tuple[str, str], set[str]] = {}  # (ámbito, métrica) -> personas
    cuentas: dict[tuple[str, str], int] = {}        # (ámbito, métrica) -> cifra

    def sumar(ambito: str, metrica: str, persona: str, cuenta: int = 1) -> None:
        personas.setdefault((ambito, metrica), set()).add(persona)
        cuentas[(ambito, metrica)] = cuentas.get((ambito, metrica), 0) + cuenta

    for zona, persona in negocios:
        if zona in zonas:
            for ambito in (zona, f"ciudad:{zonas[zona]}"):
                sumar(ambito, "negocios_registrados", persona)
    registradas = {(z, p) for z, p in negocios if z in zonas}
    for zona, persona in registradas:
        personas.setdefault((zona, "personas_registradas"), set()).add(persona)
        personas.setdefault((f"ciudad:{zonas[zona]}", "personas_registradas"), set()).add(persona)
    for zona, persona in atendidas:
        if (zona, persona) in registradas:
            personas.setdefault((zona, "personas_atendidas"), set()).add(persona)
            personas.setdefault((f"ciudad:{zonas[zona]}", "personas_atendidas"), set()).add(persona)
    for metrica, pares in (("personas_con_apoyo", con_apoyo or set()), ("personas_con_entrega", con_entrega or set())):
        for zona, persona in pares:
            if (zona, persona) in registradas:
                personas.setdefault((f"ciudad:{zonas[zona]}", metrica), set()).add(persona)
    for zona, grupo, persona in entregas:
        if zona in zonas and grupo in METRICAS:
            for ambito in (zona, f"ciudad:{zonas[zona]}"):
                sumar(ambito, grupo, persona)

    celdas: dict[tuple[str, str], dict[str, Any]] = {}
    ambitos = [*zonas, *(f"ciudad:{c}" for c in por_ciudad)]
    for ambito in ambitos:
        for metrica in METRICAS + (SOLO_CIUDAD if ambito.startswith("ciudad:") else ()):
            quienes = personas.get((ambito, metrica), set())
            n = len(quienes) if metrica.startswith("personas_") else cuentas.get((ambito, metrica), 0)
            celdas[(ambito, metrica)] = {"n": n, "p": len(quienes), "suprimida": PRIMARIA if 0 < len(quienes) < k else None}

    def publicada(c: dict[str, Any]) -> bool:
        return c["suprimida"] is None

    for _ in range(len(ambitos) * len(METRICAS) + 1):  # cada vuelta suprime algo o termina
        cambio = False
        for ambito in ambitos:
            reg, att = celdas[(ambito, "personas_registradas")], celdas[(ambito, "personas_atendidas")]
            if publicada(reg) and publicada(att) and 1 <= reg["n"] - att["n"] < k:
                att["suprimida"], cambio = COMPLEMENTO, True
        for ciudad in por_ciudad:
            # Se oculta primero un paso del medio, que solo vive en el embudo, para no quitarle a
            # la tira de la ciudad una cifra que se puede publicar.
            anterior = None
            for metrica in EMBUDO:
                paso = celdas[(f"ciudad:{ciudad}", metrica)]
                if not publicada(paso):
                    continue
                if anterior is not None and 1 <= anterior[1]["n"] - paso["n"] < k:
                    oculta = anterior[1] if anterior[0] in SOLO_CIUDAD and metrica not in SOLO_CIUDAD else paso
                    oculta["suprimida"], cambio = COMPLEMENTO, True
                    break  # se vuelve a recorrer en la siguiente vuelta
                anterior = (metrica, paso)
        for ciudad, codigos in por_ciudad.items():
            for metrica in METRICAS:
                total = celdas[(f"ciudad:{ciudad}", metrica)]
                if not publicada(total):
                    continue
                residuo = total["n"] - sum(celdas[(z, metrica)]["n"] for z in codigos if publicada(celdas[(z, metrica)]))
                if 1 <= residuo < k:
                    candidatas = sorted((celdas[(z, metrica)]["n"], z) for z in codigos
                                        if publicada(celdas[(z, metrica)]) and celdas[(z, metrica)]["n"] > 0)
                    destino = celdas[(candidatas[0][1], metrica)] if candidatas else total
                    destino["suprimida"], cambio = SECUNDARIA, True
        if not cambio:
            break

    def celda(c: dict[str, Any]) -> dict[str, Any]:
        if publicada(c):
            return {"valor": c["n"], "etiqueta": str(c["n"]), "suprimida": None}
        return {"valor": None, "etiqueta": f"menos de {k}" if c["suprimida"] == PRIMARIA else "reservado", "suprimida": c["suprimida"]}

    return {
        "k": k,
        "zonas": [
            {"zona_codigo": z, "ciudad": zonas[z], "cifras": {m: celda(celdas[(z, m)]) for m in METRICAS}}
            for z in sorted(zonas)
        ],
        "ciudades": [
            {"ciudad": c, "cifras": {m: celda(celdas[(f"ciudad:{c}", m)]) for m in METRICAS + SOLO_CIUDAD}}
            for c in sorted(por_ciudad)
        ],
    }


def verificar(corte: dict[str, Any]) -> list[str]:
    """Intenta reidentificar por diferencia, solo con lo que el corte publica. Vacía si no puede.

    Es la prueba del ADR 0008 antes de cada publicación: ninguna cifra de 1 a k-1, ninguna
    diferencia entre cifras relacionadas de 1 a k-1 y nada que no sea una cifra agregada.
    """
    k = corte["k"]
    problemas: list[str] = []
    valor = lambda c: c["valor"]  # noqa: E731
    zonas_por_ciudad: dict[str, list[dict[str, Any]]] = {}
    for z in corte["zonas"]:
        zonas_por_ciudad.setdefault(z["ciudad"], []).append(z)
        for m, c in z["cifras"].items():
            if valor(c) is not None and 1 <= valor(c) < k:
                problemas.append(f"{z['zona_codigo']} publica {m}={valor(c)}, entre 1 y {k - 1}")
    for ciudad in corte["ciudades"]:
        zs = zonas_por_ciudad.get(ciudad["ciudad"], [])
        for m, total in ciudad["cifras"].items():
            if valor(total) is None:
                continue
            if 1 <= valor(total) < k:
                problemas.append(f"{ciudad['ciudad']} publica {m}={valor(total)}, entre 1 y {k - 1}")
            if m in SOLO_CIUDAD:
                continue
            residuo = valor(total) - sum(valor(z["cifras"][m]) or 0 for z in zs)
            if 1 <= residuo < k:
                problemas.append(f"{ciudad['ciudad']}: el total de {m} menos las zonas publicadas deja {residuo}")
        reg, att = ciudad["cifras"]["personas_registradas"], ciudad["cifras"]["personas_atendidas"]
        if valor(reg) is not None and valor(att) is not None and 1 <= valor(reg) - valor(att) < k:
            problemas.append(f"{ciudad['ciudad']}: registradas menos atendidas deja {valor(reg) - valor(att)}")
        publicados = [(m, valor(ciudad["cifras"][m])) for m in EMBUDO if m in ciudad["cifras"] and valor(ciudad["cifras"][m]) is not None]
        for i, (m_alto, alto) in enumerate(publicados):
            for m_bajo, bajo in publicados[i + 1:]:
                if 1 <= alto - bajo < k:
                    problemas.append(f"{ciudad['ciudad']}: {m_alto} menos {m_bajo} deja {alto - bajo}")
    for z in corte["zonas"]:
        reg, att = z["cifras"]["personas_registradas"], z["cifras"]["personas_atendidas"]
        if valor(reg) is not None and valor(att) is not None and 1 <= valor(reg) - valor(att) < k:
            problemas.append(f"{z['zona_codigo']}: registradas menos atendidas deja {valor(reg) - valor(att)}")
    import json

    texto = json.dumps(corte, ensure_ascii=False).lower()
    problemas += [f"el corte trae '{clave}'" for clave in _CLAVES_PROHIBIDAS if f'"{clave}' in texto]
    if _UUID.search(texto):
        problemas.append("el corte trae un identificador")
    return problemas
