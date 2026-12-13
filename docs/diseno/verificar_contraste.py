"""Calcula los cruces autorizados de los tokens con la fórmula WCAG 2.2.

Uso desde la raíz: python3 docs/diseno/verificar_contraste.py
Sin dependencias. Falla si un par queda por debajo del umbral sin redondear.
"""
from pathlib import Path
import re


def luminancia(hexadecimal):
    canales = [int(hexadecimal[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
               for c in canales]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a, b):
    mayor, menor = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (mayor + 0.05) / (menor + 0.05)


def main():
    css = Path(__file__).with_name('tokens.css').read_text()
    colores = dict(re.findall(r'--tr-([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;', css))
    pares = []
    for fondo in ('panel', 'fondo', 'hundido', 'alarma-fondo'):
        for tinta in ('tinta', 'secundario', 'marca', 'alarma'):
            pares.append((tinta, fondo, 4.5, 'Texto'))
    for fondo in ('tinta', 'marca', 'marca-hover', 'marca-activa', 'secundario'):
        pares.append(('inverso', fondo, 4.5, 'Texto invertido'))
    for tinta in ('pie-secundario', 'pie-marca'):
        pares.append((tinta, 'tinta', 4.5, 'Texto del pie'))
    for fondo in ('panel', 'fondo', 'hundido'):
        pares.append(('control', fondo, 3, 'Límite de control'))
        pares.append(('tinta', fondo, 3, 'Foco oscuro'))
    pares.append(('inverso', 'tinta', 3, 'Foco del pie'))
    # Acento cielo (2026-12-13): texto de acento, selección, etiqueta confirmada y marcas gráficas.
    for fondo in ('panel', 'fondo', 'cielo-fondo'):
        pares.append(('cielo-tinta', fondo, 4.5, 'Texto de acento'))
    for tinta in ('tinta', 'secundario'):
        pares.append((tinta, 'cielo-fondo', 4.5, 'Texto sobre selección'))
    pares.append(('tinta', 'cielo', 4.5, 'Texto sobre relleno cielo'))
    pares.append(('cielo-medio', 'panel', 3, 'Marca gráfica'))
    pares.append(('cielo-tinta', 'panel', 3, 'Borde de marca gráfica'))
    print('| Uso | Primer plano | Fondo | Razón | Umbral | Resultado |')
    print('|---|---|---|---|---|---|')
    fallos = []
    for tinta, fondo, umbral, uso in pares:
        razon = contraste(colores[tinta], colores[fondo])
        aprobado = razon >= umbral
        if not aprobado:
            fallos.append((tinta, fondo, razon))
        cifra = f'{razon:.2f}'.replace('.', ',')
        minimo = str(umbral).replace('.', ',')
        print(f'| {uso} | {tinta} {colores[tinta].upper()} | '
              f'{fondo} {colores[fondo].upper()} | {cifra} a 1 | '
              f'{minimo} a 1 | {"Cumple" if aprobado else "Falla"} |')
    if fallos:
        raise SystemExit(f'Cruces rechazados: {fallos}')


if __name__ == '__main__':
    main()
