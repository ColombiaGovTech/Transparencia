"""Vistas HTML ligeras sin JavaScript para "Mis apoyos" del comerciante (#19 y #25).

Cumple el perfil de gama baja (<= 100 KB, cero JavaScript, `Cache-Control: no-store`,
token CSRF y clave de idempotencia en cada formulario).
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from html import escape
from typing import Any

_CSS = (
    "*{box-sizing:border-box}"
    "body{font-family:system-ui,-apple-system,sans-serif;line-height:1.45;margin:0;"
    "background:#f6f7f8;color:#111;padding:12px}"
    "main{max-width:560px;margin:0 auto;background:#fff;border:1px solid #d7dce0;"
    "border-radius:8px;padding:16px}"
    "h1{font-size:1.35rem;margin:0 0 8px;color:#0e3a5f}"
    "h2{font-size:1.1rem;margin:16px 0 8px;color:#0e3a5f}"
    ".nota{font-size:.92rem;color:#334;margin:0 0 12px}"
    ".card{border:1px solid #d7dce0;border-radius:8px;padding:12px;margin:10px 0;background:#fff}"
    ".pendiente{border:2px solid #0e3a5f;background:#eef4fa}"
    ".aviso{background:#e7f6ec;border:1px solid #2e7d32;border-radius:6px;padding:10px;margin:10px 0}"
    ".err{color:#a40000;background:#fdecec;border-left:3px solid #a40000;padding:8px 10px;margin:10px 0}"
    ".btn{display:inline-block;width:100%;padding:11px 14px;border:0;border-radius:6px;"
    "background:#0e3a5f;color:#fff;font-size:1rem;font-weight:600;cursor:pointer;text-align:center;text-decoration:none}"
    ".btn-sec{background:#e5e9ee;color:#111;margin-top:8px}"
    "input[type=text],select{width:100%;padding:9px;border:1px solid #8a94a0;border-radius:6px;font-size:.95rem;margin:6px 0}"
    ".tag{display:inline-block;font-size:.82rem;font-weight:600;padding:2px 8px;border-radius:999px;background:#e5e9ee}"
)

_ETIQUETA_ESTADO = {
    "en_camino": "En camino (escaneo pendiente de aceptar)",
    "reportada": "Reportada por el entregador",
    "confirmada": "Confirmada por beneficiario",
    "observada": "En revisión (observada)",
}


def render_mis_apoyos(
    *,
    pendientes: Sequence[dict[str, Any]],
    apoyos: Sequence[dict[str, Any]],
    csrf_token: str | None = None,
    mensaje: str | None = None,
    error: str | None = None,
) -> str:
    """Renderiza "Mis apoyos" sin JavaScript con aceptaciones pendientes destacadas (#25, #19)."""
    campo_csrf = f'<input type="hidden" name="csrf" value="{escape(csrf_token)}">' if csrf_token else ""
    aviso_html = f'<div class="aviso" role="status">{escape(mensaje)}</div>' if mensaje else ""
    error_html = f'<div class="err" role="alert">{escape(error)}</div>' if error else ""

    bloques_pendientes: list[str] = []
    for p in pendientes:
        clave_idem = secrets.token_hex(16)
        bloques_pendientes.append(
            '<section class="card pendiente">'
            '<p><span class="tag">Pendiente de su aceptación</span></p>'
            f"<p><strong>{escape(str(p.get('apoyo') or ''))}</strong> — {escape(str(p.get('entidad') or ''))}</p>"
            f"<p class=\"nota\">Negocio: {escape(str(p.get('negocio') or ''))}. "
            "El entregador escaneó su QR. Si está presente y recibió el apoyo, pulse aceptar.</p>"
            f'<form method="post" action="/api/entregas/web/mis-apoyos/{escape(str(p["id"]))}/aceptar">'
            f"{campo_csrf}"
            f'<input type="hidden" name="clave_idempotencia" value="{escape(clave_idem)}">'
            '<button class="btn" type="submit">Aceptar recepción de entrega</button>'
            "</form>"
            "</section>"
        )

    seccion_pendientes = (
        "<h2>Confirmaciones pendientes</h2>" + "".join(bloques_pendientes)
        if bloques_pendientes
        else ""
    )

    bloques_apoyos: list[str] = []
    for a in apoyos:
        estado = str(a.get("estado") or "")
        etiq = _ETIQUETA_ESTADO.get(estado, estado)
        form_obs = ""
        if a.get("puede_reportar"):
            clave_obs = secrets.token_hex(16)
            form_obs = (
                f'<form method="post" action="/api/entregas/web/mis-apoyos/{escape(str(a["id"]))}/observar">'
                f"{campo_csrf}"
                f'<input type="hidden" name="clave_idempotencia" value="{escape(clave_obs)}">'
                '<select name="motivo">'
                '<option value="no_recibi">No recibí esta entrega</option>'
                '<option value="problema">Reportar un problema</option>'
                "</select>"
                '<input type="text" name="nota" maxlength="280" required placeholder="Describa brevemente lo ocurrido">'
                '<button class="btn btn-sec" type="submit">Enviar reporte</button>'
                "</form>"
            )
        bloques_apoyos.append(
            '<article class="card">'
            f'<p><span class="tag">{escape(etiq)}</span></p>'
            f"<p><strong>{escape(str(a.get('apoyo') or ''))}</strong> — {escape(str(a.get('entidad') or ''))}</p>"
            f'<p class="nota">Fecha de jornada: {escape(str(a.get("fecha") or "Sin fecha"))}</p>'
            f"{form_obs}"
            "</article>"
        )

    lista_html = "".join(bloques_apoyos) if bloques_apoyos else (
        '<p class="nota">Todavía no tiene entregas registradas en Mis apoyos.</p>'
    )

    return (
        "<!DOCTYPE html>"
        '<html lang="es">'
        "<head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Mis apoyos · TRAZA</title>"
        f"<style>{_CSS}</style>"
        "</head>"
        "<body><main>"
        "<h1>Mis apoyos</h1>"
        '<p class="nota">Consulte sus entregas y acepte una entrega cuando el entregador escanee su QR.</p>'
        '<p><a class="btn btn-sec" href="/api/entregas/web/mis-apoyos">Actualizar</a></p>'
        f"{aviso_html}{error_html}"
        f"{seccion_pendientes}"
        "<h2>Historial de apoyos</h2>"
        f"{lista_html}"
        "</main></body></html>"
    )
