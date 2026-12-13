"""Exporta por zona el IPM promedio y el componente de golpe del sismo, y las cifras DANE de ciudad.

Entrada: las manzanas del panel de focalización (CIUDAD.geojson, solo agregados por manzana) y, si
se pasa, el CSV de cifras DANE de ciudad. Salida: frontend/src/zonas/capas-dane/.

Repite el cálculo de hex400-v1 (hexágonos de 400 m; cada manzana entra al hexágono que contiene su
centro) y comprueba cada zona contra frontend/src/zonas/prioridad/CIUDAD.geojson: si el
identificador, el puntaje, la prioridad, los negocios, la comuna o la afectación de alguna zona no
coinciden, no escribe nada. Así los dos valores nuevos salen de la misma zona que ya se publica.

Uso, desde frontend/:
  python3 -I src/zonas/exportar_capas_dane.py --manzanas RUTA/focalizacion/web/datos \
      [--ciudades-csv RUTA/dane_tres_ciudades_2026-12-13.csv]
"""
import argparse, collections, csv, json, math, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
PRIORIDAD = os.path.join(AQUI, "prioridad")
SALIDA = os.path.join(AQUI, "capas-dane")
CIUDADES = {"cali": ("Cali", "CAL"), "pereira": ("Pereira", "PER"), "manizales": ("Manizales", "MZL")}
R_M = 400.0
PESOS = (0.4, 0.3, 0.3)  # negocios, vulnerabilidad, golpe


def centroide(geom):
    r = geom["coordinates"][0][0]
    return sum(x for x, _ in r) / len(r), sum(y for _, y in r) / len(r)


def a_celda_de(lat0):
    mx = 111320 * math.cos(math.radians(lat0)); my = 110540

    def a_celda(x, y):
        px, py = x * mx / R_M, y * my / R_M
        cx, cz = math.sqrt(3) / 3 * px - py / 3, 2 / 3 * py
        cy = -cx - cz
        rx, ry, rz = round(cx), round(cy), round(cz)
        dx, dy, dz = abs(rx - cx), abs(ry - cy), abs(rz - cz)
        if dx > dy and dx > dz: rx = -ry - rz
        elif dy > dz: ry = -rx - rz
        else: rz = -rx - ry
        return int(rx), int(rz)
    return a_celda


def rango(vals):
    s = sorted(vals); n = len(s); pos = collections.defaultdict(list)
    for i, v in enumerate(s): pos[v].append(i)
    return {v: (sum(p) / len(p)) / (n - 1) if n > 1 else 0.5 for v, p in pos.items()}


def zonas_de(manzanas):
    """Devuelve {zona: {...}} en el orden de puntaje del método, con IPM promedio y golpe."""
    fs = manzanas["features"]
    lat0 = sum(centroide(f["geometry"])[1] for f in fs[:200]) / 200
    a_celda = a_celda_de(lat0)
    cel = collections.defaultdict(lambda: {"ue": 0, "dano": 0, "vx": 0.0, "vp": 0, "ix": 0.0, "ip": 0, "mmi": [], "com": collections.Counter(), "enc": 0})
    for f in fs:
        p = f["properties"]; x, y = centroide(f["geometry"]); c = cel[a_celda(x, y)]
        c["ue"] += p["ue"]; c["dano"] += p["dano"]
        if p.get("vuln") and p.get("pers"): c["vx"] += p["vuln"] * p["pers"]; c["vp"] += p["pers"]
        if p.get("ipm") is not None and p.get("pers"): c["ix"] += p["ipm"] * p["pers"]; c["ip"] += p["pers"]
        if p.get("mmi") is not None: c["mmi"].append(p["mmi"])
        if p.get("comuna"): c["com"][p["comuna"]] += p["ue"] or 1
        e = p.get("enc")
        if e: c["enc"] += max(e["cerrados"], 0) + max(e["dano_mod"], 0)
    celdas = {k: v for k, v in cel.items() if v["ue"] > 0}
    rE = rango([v["ue"] for v in celdas.values()])
    vs = {k: v["vx"] / v["vp"] for k, v in celdas.items() if v["vp"]}; rV = rango(list(vs.values()))
    golpe = {k: v["dano"] + v["enc"] for k, v in celdas.items() if v["dano"] + v["enc"] > 0}
    rG = rango(list(golpe.values())) if golpe else {}
    mm = {k: sum(v["mmi"]) / len(v["mmi"]) for k, v in celdas.items() if v["mmi"]}; lo, hi = min(mm.values()), max(mm.values())
    filas = []
    for k, v in celdas.items():
        gd = 0.5 + 0.5 * rG[golpe[k]] if k in golpe else 0.0
        gm = (mm[k] - lo) / (hi - lo) if k in mm and hi > lo else 0.0
        G = 0.7 * gd + 0.3 * gm
        punt = PESOS[0] * rE[v["ue"]] + PESOS[1] * rV.get(vs.get(k), 0.5) + PESOS[2] * G
        filas.append((k, v, punt, G, k in golpe))
    filas.sort(key=lambda t: -t[2])
    return filas


def exportar_ciudad(clave, carpeta):
    nombre, pre = CIUDADES[clave]
    with open(os.path.join(carpeta, f"{clave}.geojson"), encoding="utf-8") as a:
        filas = zonas_de(json.load(a))
    with open(os.path.join(PRIORIDAD, f"{clave}.geojson"), encoding="utf-8") as a:
        publicada = {f["properties"]["zona"]: f["properties"] for f in json.load(a)["features"]}
    if len(filas) != len(publicada):
        sys.exit(f"{nombre}: {len(filas)} zonas calculadas y {len(publicada)} publicadas")
    zonas = {}
    for i, (k, v, punt, G, con_dano) in enumerate(filas):
        zid = f"{pre}-H-{i + 1:04d}"
        p = publicada.get(zid)
        comuna = v["com"].most_common(1)[0][0] if v["com"] else None
        n = len(filas)
        prio = 1 if i < 0.2 * n else 2 if i < 0.5 * n else 3
        negocios = v["ue"] if v["ue"] >= 5 else None
        afectacion = "alta" if con_dano and G >= 0.75 else "media" if con_dano else "baja" if clave == "pereira" else "sin dato"
        if (p is None or round(punt, 3) != p["puntaje"] or prio != p["prioridad"]
                or negocios != p["negocios_estimados"] or comuna != p["comuna"] or afectacion != p["afectacion"]):
            sys.exit(f"{nombre} {zid}: no coincide con la capa publicada ({p})")
        zonas[zid] = {"ipm": round(v["ix"] / v["ip"], 1) if v["ip"] else None, "golpe": round(G, 3)}
    return nombre, zonas


def exportar_ciudades(ruta_csv):
    with open(ruta_csv, encoding="utf-8", newline="") as a:
        filas = list(csv.DictReader(a))
    salida = [{**f, "codigo_dane": f["codigo_dane"], "valor_pct": float(f["valor_pct"])} for f in filas]
    with open(os.path.join(SALIDA, "ciudades-dane.json"), "w", encoding="utf-8") as a:
        json.dump(salida, a, ensure_ascii=False, indent=1)
        a.write("\n")
    return len(salida)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--manzanas", required=True, help="carpeta con cali.geojson, pereira.geojson y manizales.geojson por manzana")
    ap.add_argument("--ciudades-csv", help="CSV de cifras DANE de ciudad (opcional)")
    a = ap.parse_args()
    with open(os.path.join(PRIORIDAD, "ficha.json"), encoding="utf-8") as f:
        ficha = json.load(f)
    os.makedirs(SALIDA, exist_ok=True)
    for clave in CIUDADES:
        nombre, zonas = exportar_ciudad(clave, a.manzanas)
        cuerpo = {"metodo_version": ficha["metodo_version"], "corte": ficha["corte"], "ciudad": nombre, "zonas": zonas}
        with open(os.path.join(SALIDA, f"{clave}.json"), "w", encoding="utf-8") as f:
            json.dump(cuerpo, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
        sin_ipm = sum(1 for z in zonas.values() if z["ipm"] is None)
        print(f"{nombre}: {len(zonas)} zonas coinciden con la capa publicada; {sin_ipm} sin IPM")
    if a.ciudades_csv:
        print("cifras de ciudad:", exportar_ciudades(a.ciudades_csv), "filas")


if __name__ == "__main__":
    main()
