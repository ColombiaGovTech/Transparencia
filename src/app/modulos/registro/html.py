"""Vistas HTML ligeras sin JavaScript para el registro del comerciante (issue [05] #13).

Cumple el perfil de gama baja del MVP:
- Cero JavaScript (sin etiquetas `<script>` ni atributos de eventos inline).
- CSS mínimo embebido; cada página pesa menos de 10 KB (muy por debajo del tope de 100 KB).
- Escapado estricto con `html.escape` conservando tildes, eñes, apóstrofes y guiones (CL-4).
"""

from __future__ import annotations

from collections.abc import Mapping
from html import escape

from ..identidad import contrato as identidad
from . import catalogos, imagen_qr
from .motor import DatosValidados, ResultadoConfirmacion

_CSS = (
    "*{box-sizing:border-box}"
    "body{font-family:system-ui,-apple-system,sans-serif;line-height:1.45;margin:0;"
    "background:#f6f7f8;color:#111;padding:12px}"
    "main{max-width:560px;margin:0 auto;background:#fff;border:1px solid #d7dce0;"
    "border-radius:8px;padding:16px}"
    "h1{font-size:1.35rem;margin:0 0 8px;color:#0e3a5f}"
    "h2{font-size:1.1rem;margin:16px 0 8px;color:#0e3a5f}"
    ".nota{font-size:.92rem;color:#334;margin:0 0 12px}"
    ".campo{margin-bottom:14px}"
    "label{display:block;font-weight:600;margin-bottom:4px}"
    "input[type=text],input[type=tel],input[type=password],select,textarea{"
    "width:100%;padding:10px;border:1px solid #8a94a0;border-radius:6px;font-size:1rem}"
    "fieldset{border:1px solid #d7dce0;border-radius:6px;padding:10px 12px;margin:0 0 14px}"
    "legend{font-weight:600;padding:0 4px}"
    ".opc{display:flex;align-items:flex-start;gap:8px;font-weight:400;margin:6px 0}"
    ".opc input{width:20px;height:20px;margin-top:2px;flex:0 0 auto}"
    ".err{color:#a40000;background:#fdecec;border-top:2px solid #a40000;padding:6px 8px;"
    "margin:6px 0 0;font-size:.92rem}"
    ".alerta{background:#fff4e5;border:1px solid #d9822b;border-radius:6px;padding:10px;margin:0 0 14px}"
    ".aviso{background:#eef4fa;border:1px solid #b8cfe5;border-radius:6px;padding:10px;margin:12px 0;font-size:.92rem}"
    ".btn{display:inline-block;width:100%;padding:12px 16px;border:0;border-radius:6px;"
    "background:#0e3a5f;color:#fff;font-size:1rem;font-weight:600;cursor:pointer;text-align:center}"
    ".btn-sec{background:#e5e9ee;color:#111;margin-top:8px}"
    "dl{margin:0}dt{font-weight:600;margin-top:8px;color:#234}dd{margin:2px 0 0}"
    ".qr{border:2px solid #0e3a5f;border-radius:8px;padding:14px;text-align:center;margin:14px 0;background:#fff}"
    ".qr svg{display:block;margin:8px auto;max-width:240px;width:100%;height:auto}"
    ".qr-code{font-family:monospace;font-size:1.05rem;word-break:break-all;background:#f1f4f7;"
    "padding:8px;border-radius:4px;margin-top:8px}"
)


def _pagina(titulo: str, cuerpo: str) -> str:
    return (
        "<!DOCTYPE html>"
        '<html lang="es">'
        "<head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(titulo)} · TRAZA</title>"
        f"<style>{_CSS}</style>"
        "</head>"
        f"<body><main>{cuerpo}</main></body>"
        "</html>"
    )


def _bloque_aviso() -> str:
    """El aviso de tratamiento completo, con su versión (se muestra antes de la primera pregunta y en el resumen)."""
    return (
        f'<div class="aviso"><strong>Aviso de tratamiento ({escape(catalogos.AVISO_TRATAMIENTO_VERSION)}):</strong> '
        f"{escape(catalogos.AVISO_TRATAMIENTO_TEXTO)}</div>"
    )


def _error_html(errores: Mapping[str, str], campo: str) -> str:
    msg = errores.get(campo)
    if not msg:
        return ""
    return f'<p class="err" role="alert">{escape(msg)}</p>'


def _lista_valores(valores: Mapping[str, object], campo: str) -> set[str]:
    bruto = valores.get(campo)
    if isinstance(bruto, (list, tuple, set, frozenset)):
        return {str(v) for v in bruto}
    if isinstance(bruto, str) and bruto:
        return {bruto}
    return set()


def _texto(valores: Mapping[str, object], campo: str) -> str:
    bruto = valores.get(campo)
    return "" if bruto is None else str(bruto)


def render_formulario(
    valores: Mapping[str, object],
    errores: Mapping[str, str],
    csrf_token: str,
    *,
    mensaje_general: str | None = None,
    pedir_clave_de_nuevo: bool = False,
) -> str:
    """Renderiza el formulario de registro sin JavaScript (CA-1, CA-3, CA-6, CL-4, CL-8)."""
    alerta = ""
    if mensaje_general:
        alerta = f'<div class="alerta" role="alert">{escape(mensaje_general)}</div>'
    elif errores:
        alerta = (
            '<div class="alerta" role="alert">'
            "Revise los campos marcados en rojo. Sus demás respuestas se conservaron."
            "</div>"
        )

    ciudad_actual = _texto(valores, "ciudad")
    opciones_ciudad = ['<option value="">Seleccione una ciudad</option>']
    for c in catalogos.CIUDADES:
        sel = " selected" if c == ciudad_actual else ""
        opciones_ciudad.append(f'<option value="{escape(c)}"{sel}>{escape(c)}</option>')

    barrio_actual = _texto(valores, "barrio")
    grupos_barrio = ['<option value="">Seleccione su barrio</option>']
    for c in catalogos.CIUDADES:
        grupos_barrio.append(f'<optgroup label="{escape(c)}">')
        for b in catalogos.BARRIOS_POR_CIUDAD[c]:
            sel = " selected" if b.codigo == barrio_actual else ""
            grupos_barrio.append(
                f'<option value="{escape(b.codigo)}"{sel}>{escape(c)} — {escape(b.nombre)}</option>'
            )
        grupos_barrio.append("</optgroup>")

    afectaciones_sel = _lista_valores(valores, "afectaciones")
    checks_afectaciones = []
    for cod, etiq in catalogos.AFECTACIONES:
        chk = " checked" if cod in afectaciones_sel else ""
        checks_afectaciones.append(
            f'<label class="opc"><input type="checkbox" name="afectaciones" '
            f'value="{escape(cod)}"{chk}><span>{escape(etiq)}</span></label>'
        )

    necesidades_sel = _lista_valores(valores, "necesidades")
    checks_necesidades = []
    for cod, etiq in catalogos.NECESIDADES:
        chk = " checked" if cod in necesidades_sel else ""
        checks_necesidades.append(
            f'<label class="opc"><input type="checkbox" name="necesidades" '
            f'value="{escape(cod)}"{chk}><span>{escape(etiq)}</span></label>'
        )

    tipo_doc_actual = _texto(valores, "tipo_documento")
    opciones_doc = ['<option value="">Sin documento (opcional)</option>']
    for cod, etiq in catalogos.TIPOS_DOCUMENTO:
        sel = " selected" if cod == tipo_doc_actual else ""
        opciones_doc.append(f'<option value="{escape(cod)}"{sel}>{escape(etiq)}</option>')

    nota_clave = (
        '<p class="nota">Por seguridad, escriba de nuevo su clave de 6 dígitos.</p>'
        if pedir_clave_de_nuevo
        else '<p class="nota">6 dígitos numéricos (no use seis iguales ni consecutivos).</p>'
    )

    cuerpo = (
        "<h1>Registro de comerciante afectado</h1>"
        '<p class="nota">Complete sus datos. Luego verá un resumen para confirmar antes de guardar. '
        "Entorno de prueba con datos ficticios.</p>"
        f"{_bloque_aviso()}"
        '<p class="nota">Este formulario no envía lo que usted escribe a ningún proveedor de voz ni de lenguaje. '
        "En el resumen final usted acepta este aviso o sale sin guardar nada.</p>"
        f"{alerta}"
        '<form method="post" action="/api/registro/web/resumen" novalidate>'
        f'<input type="hidden" name="csrf_token" value="{escape(csrf_token)}">'
        '<div class="campo">'
        '<label for="nombre">Nombre completo *</label>'
        f'<input id="nombre" name="nombre" type="text" maxlength="100" value="{escape(_texto(valores, "nombre"))}">'
        f'{_error_html(errores, "nombre")}'
        "</div>"
        '<div class="campo">'
        '<label for="nombre_negocio">Nombre del negocio *</label>'
        f'<input id="nombre_negocio" name="nombre_negocio" type="text" maxlength="100" '
        f'value="{escape(_texto(valores, "nombre_negocio"))}">'
        f'{_error_html(errores, "nombre_negocio")}'
        "</div>"
        '<div class="campo">'
        '<label for="ciudad">Ciudad *</label>'
        f'<select id="ciudad" name="ciudad">{"".join(opciones_ciudad)}</select>'
        f'{_error_html(errores, "ciudad")}'
        "</div>"
        '<div class="campo">'
        '<label for="barrio">Barrio *</label>'
        f'<select id="barrio" name="barrio">{"".join(grupos_barrio)}</select>'
        f'{_error_html(errores, "barrio")}'
        "</div>"
        '<div class="campo">'
        '<label for="direccion">Dirección escrita *</label>'
        f'<input id="direccion" name="direccion" type="text" maxlength="150" '
        f'value="{escape(_texto(valores, "direccion"))}">'
        f'{_error_html(errores, "direccion")}'
        "</div>"
        "<fieldset><legend>Afectaciones sufridas (elija al menos una) *</legend>"
        f'{"".join(checks_afectaciones)}'
        f'{_error_html(errores, "afectaciones")}'
        "</fieldset>"
        "<fieldset><legend>Necesidades principales (opcional)</legend>"
        f'{"".join(checks_necesidades)}'
        f'{_error_html(errores, "necesidades")}'
        "</fieldset>"
        '<div class="campo">'
        '<label for="detalle_libre">Detalle breve de afectaciones o necesidades (opcional)</label>'
        f'<textarea id="detalle_libre" name="detalle_libre" rows="3" maxlength="500">'
        f'{escape(_texto(valores, "detalle_libre"))}</textarea>'
        f'{_error_html(errores, "detalle_libre")}'
        "</div>"
        '<div class="campo">'
        '<label for="telefono">Teléfono celular (Colombia, 10 dígitos) *</label>'
        f'<input id="telefono" name="telefono" type="tel" value="{escape(_texto(valores, "telefono"))}">'
        f'{_error_html(errores, "telefono")}'
        "</div>"
        "<fieldset><legend>Documento de identidad (opcional)</legend>"
        '<div class="campo">'
        '<label for="tipo_documento">Tipo de documento</label>'
        f'<select id="tipo_documento" name="tipo_documento">{"".join(opciones_doc)}</select>'
        f'{_error_html(errores, "tipo_documento")}'
        "</div>"
        '<div class="campo">'
        '<label for="numero_documento">Número de documento</label>'
        f'<input id="numero_documento" name="numero_documento" type="text" '
        f'value="{escape(_texto(valores, "numero_documento"))}">'
        f'{_error_html(errores, "numero_documento")}'
        "</div>"
        "</fieldset>"
        "<fieldset><legend>Clave de acceso (6 dígitos) *</legend>"
        f"{nota_clave}"
        '<div class="campo">'
        '<label for="clave">Clave de 6 dígitos *</label>'
        '<input id="clave" name="clave" type="password" inputmode="numeric" maxlength="6" autocomplete="new-password">'
        "</div>"
        '<div class="campo">'
        '<label for="clave_confirmacion">Confirmar clave *</label>'
        '<input id="clave_confirmacion" name="clave_confirmacion" type="password" '
        'inputmode="numeric" maxlength="6" autocomplete="new-password">'
        f'{_error_html(errores, "clave")}'
        "</div>"
        "</fieldset>"
        '<button class="btn" type="submit">Revisar resumen</button>'
        "</form>"
    )
    return _pagina("Registro de comerciante", cuerpo)


def render_resumen(
    datos: DatosValidados,
    borrador_id: str,
    csrf_token: str,
    *,
    error_aviso: str | None = None,
) -> str:
    """Renderiza la página de resumen con aviso de tratamiento y botones Confirmar / Corregir (CA-2, CA-5).

    Los datos no viajan en el HTML: el servidor los tiene en el borrador y aquí solo va su identificador.
    """
    afectaciones_txt = ", ".join(catalogos.AFECTACIONES_POR_CODIGO[a] for a in datos.afectaciones)
    necesidades_txt = (
        ", ".join(catalogos.NECESIDADES_POR_CODIGO[n] for n in datos.necesidades)
        if datos.necesidades
        else "No declarado"
    )
    detalle_txt = datos.detalle_libre if datos.detalle_libre is not None else "No declarado"
    doc_txt = (
        f"{datos.tipo_documento} {datos.numero_documento}"
        if datos.tipo_documento and datos.numero_documento
        else "No declarado"
    )
    err_html = f'<p class="err" role="alert">{escape(error_aviso)}</p>' if error_aviso else ""

    cuerpo = (
        "<h1>Revise su resumen antes de confirmar</h1>"
        '<p class="nota">Aún no hemos guardado nada. Verifique que sus datos sean correctos.</p>'
        "<dl>"
        f"<dt>Nombre completo</dt><dd>{escape(datos.nombre)}</dd>"
        f"<dt>Negocio</dt><dd>{escape(datos.nombre_negocio)}</dd>"
        f"<dt>Ciudad y barrio</dt><dd>{escape(datos.ciudad)} — {escape(datos.barrio_nombre)}</dd>"
        f"<dt>Dirección</dt><dd>{escape(datos.direccion)}</dd>"
        f"<dt>Afectaciones</dt><dd>{escape(afectaciones_txt)}</dd>"
        f"<dt>Necesidades</dt><dd>{escape(necesidades_txt)}</dd>"
        f"<dt>Detalle adicional</dt><dd>{escape(detalle_txt)}</dd>"
        f"<dt>Teléfono celular</dt><dd>{escape(datos.telefono_normalizado)}</dd>"
        f"<dt>Documento</dt><dd>{escape(doc_txt)}</dd>"
        "</dl>"
        f"{_bloque_aviso()}"
        '<form method="post" action="/api/registro/web/confirmar">'
        f'<input type="hidden" name="csrf_token" value="{escape(csrf_token)}">'
        f'<input type="hidden" name="borrador" value="{escape(borrador_id)}">'
        '<label class="opc"><input type="checkbox" name="acepta_tratamiento" value="1">'
        "<span>Acepto el aviso de tratamiento de mis datos personales.</span></label>"
        f"{err_html}"
        '<button class="btn" type="submit">Confirmar registro</button>'
        "</form>"
        '<form method="post" action="/api/registro/web/corregir">'
        f'<input type="hidden" name="csrf_token" value="{escape(csrf_token)}">'
        f'<input type="hidden" name="borrador" value="{escape(borrador_id)}">'
        '<button class="btn btn-sec" type="submit">Corregir datos</button>'
        "</form>"
    )
    return _pagina("Resumen de registro", cuerpo)


def render_perfil(resultado: ResultadoConfirmacion) -> str:
    """Renderiza el perfil registrado y el QR personal en la misma respuesta (CA-8)."""
    datos = resultado.datos
    zona_txt = resultado.zona_codigo or "Pendiente de asignación de zona"
    qr_raw = resultado.qr_codigo or ""
    if qr_raw.lstrip().startswith("<svg"):
        bloque_qr = f'<div class="qr">{qr_raw}</div>'
    else:
        svg_embebido = imagen_qr.svg_del_codigo(qr_raw) if qr_raw else None
        bloque_svg = f'<div class="qr-img" aria-label="Código QR personal">{svg_embebido}</div>' if svg_embebido else ""
        bloque_qr = (
            '<div class="qr">'
            "<p><strong>Su código QR personal (opaco y sin datos personales)</strong></p>"
            f"{bloque_svg}"
            f'<div class="qr-code" data-qr-codigo="{escape(qr_raw)}">{escape(qr_raw)}</div>'
            '<p class="nota">Muéstrelo al entregador al recibir su apoyo.</p>'
            "</div>"
        )
    if datos is not None:
        detalle = (
            "<dl>"
            f"<dt>Comerciante</dt><dd>{escape(datos.nombre)}</dd>"
            f"<dt>Negocio</dt><dd>{escape(datos.nombre_negocio)}</dd>"
            f"<dt>Ciudad y barrio</dt><dd>{escape(datos.ciudad)} — {escape(datos.barrio_nombre)}</dd>"
            f"<dt>Zona asignada</dt><dd>{escape(zona_txt)}</dd>"
            "</dl>"
        )
    else:
        # Un envío repetido recibe el mismo QR y la misma zona, sin el nombre ni el negocio: el servidor
        # no los conserva después de confirmar.
        detalle = f"<dl><dt>Zona asignada</dt><dd>{escape(zona_txt)}</dd></dl>"
    numero = (
        f'<div class="qr"><p><strong>Su número de solicitud</strong></p>'
        f'<p class="qr-code" data-numero-solicitud="{escape(resultado.numero_solicitud)}">'
        f'{escape(identidad.formatear_numero_solicitud(resultado.numero_solicitud))}</p>'
        '<p class="nota">Guárdelo. Con este número y su teléfono puede consultar el estado de su '
        'apoyo en "Seguir mi apoyo", sin crear una cuenta.</p></div>'
        if resultado.numero_solicitud
        else ""
    )
    cuerpo = (
        "<h1>Registro confirmado</h1>"
        f'<p class="nota">{escape(resultado.mensaje)} Guarde este código: es el que muestra al recibir su apoyo.</p>'
        f"{numero}"
        f"{bloque_qr}"
        f"{detalle}"
    )
    return _pagina("Perfil y QR", cuerpo)


_ESTADOS_ENTREGA = {
    "programada": "Programada",
    "asignada": "Asignada",
    "en_camino": "En camino",
    "reportada": "Reportada",
    "confirmada": "Confirmada",
    "observada": "Observada",
}


def render_seguimiento_form(
    *, numero: str = "", telefono: str = "", error: str | None = None
) -> str:
    """Formulario sin JavaScript para consultar una solicitud con número y teléfono (#108)."""
    alerta = f'<div class="err" role="alert">{escape(error)}</div>' if error else ""
    cuerpo = (
        "<h1>Seguir mi apoyo</h1>"
        '<p class="nota">Consulte el estado de su solicitud con el número que recibió al '
        "registrarse y su teléfono. No necesita crear una cuenta.</p>"
        f"{alerta}"
        '<form method="post" action="/api/registro/web/seguimiento">'
        '<div class="campo">'
        '<label for="numero_solicitud">Número de solicitud</label>'
        f'<input id="numero_solicitud" name="numero_solicitud" type="text" '
        f'value="{escape(numero)}" placeholder="SOL-XXXXX-XXXXX" autocomplete="off" required>'
        "</div>"
        '<div class="campo">'
        '<label for="telefono">Teléfono celular</label>'
        f'<input id="telefono" name="telefono" type="tel" inputmode="numeric" '
        f'value="{escape(telefono)}" autocomplete="tel" required>'
        "</div>"
        '<button class="btn" type="submit">Consultar</button>'
        "</form>"
        '<p class="nota">Si no recuerda su número, búsquelo en la página o el mensaje que vio '
        "al confirmar su registro.</p>"
    )
    return _pagina("Seguir mi apoyo", cuerpo)


def render_seguimiento_resultado(resultado: dict[str, object]) -> str:
    """Estado de las entregas de una solicitud ya verificada. Nunca incluye datos de otra persona."""
    numero = escape(str(resultado.get("numero_solicitud") or ""))
    apoyos = resultado.get("apoyos") or []
    if apoyos:
        filas = "".join(
            "<tr>"
            f"<td>{escape(str(a.get('apoyo') or 'Sin dato'))}</td>"
            f"<td>{escape(str(a.get('entidad') or 'Sin dato'))}</td>"
            f"<td>{escape(str(a.get('fecha') or 'Sin fecha'))}</td>"
            f"<td>{escape(_ESTADOS_ENTREGA.get(str(a.get('estado')), str(a.get('estado') or 'Sin dato')))}</td>"
            "</tr>"
            for a in apoyos
        )
        tabla = (
            "<table><thead><tr><th>Apoyo</th><th>Entidad</th><th>Fecha</th><th>Estado</th></tr></thead>"
            f"<tbody>{filas}</tbody></table>"
        )
    else:
        tabla = (
            '<div class="alerta" role="status">'
            "Todavía no tiene entregas registradas. Cuando una entidad programe o entregue su apoyo, "
            "aparecerá aquí."
            "</div>"
        )
    cuerpo = (
        "<h1>Seguir mi apoyo</h1>"
        f'<p class="nota">Solicitud <strong>{numero}</strong></p>'
        f"{tabla}"
        '<p><a href="/api/registro/web/seguimiento">Consultar otra solicitud</a></p>'
    )
    return _pagina("Estado de su solicitud", cuerpo)


def render_documento_existente(mensaje: str) -> str:
    """Respuesta fija ante documento duplicado sin revelar ningún dato existente (CA-15)."""
    cuerpo = (
        "<h1>Documento ya registrado</h1>"
        f'<div class="alerta" role="alert">{escape(mensaje)}</div>'
        '<p><a href="/api/registro/web">Volver al formulario</a></p>'
    )
    return _pagina("Documento ya registrado", cuerpo)


def render_rechazo(mensaje: str) -> str:
    """Página sin formulario para quien tiene sesión: este canal es solo del registro por cuenta propia."""
    cuerpo = (
        "<h1>Formulario no disponible con su sesión</h1>"
        f'<div class="alerta" role="alert">{escape(mensaje)}</div>'
    )
    return _pagina("Formulario no disponible", cuerpo)


def render_mi_qr(
    *,
    estado: str,
    codigo: str | None,
    svg: str | None,
    csrf_token: str | None = None,
    mensaje: str | None = None,
    error: str | None = None,
) -> str:
    """Página ligera sin JavaScript para consultar y revocar el QR propio (CA-1, CA-11, CA-12, CL-4)."""
    aviso = f'<div class="aviso" role="status">{escape(mensaje)}</div>' if mensaje else ""
    alerta = f'<div class="err" role="alert">{escape(error)}</div>' if error else ""
    if estado == "vigente" and codigo:
        bloque_svg = f'<div class="qr-img" aria-label="Código QR personal">{svg}</div>' if svg else ""
        bloque = (
            '<div class="qr">'
            "<p><strong>Su código QR personal (opaco y sin datos personales)</strong></p>"
            f"{bloque_svg}"
            f'<div class="qr-code" data-qr-codigo="{escape(codigo)}">{escape(codigo)}</div>'
            '<p class="nota">Muéstrelo al entregador al recibir su apoyo. No contiene datos personales.</p>'
            "</div>"
        )
        form_revocar = (
            "<h2>Revocar y generar un QR nuevo</h2>"
            '<p class="nota">Si perdió o sospecha copia de su QR, revóquelo indicando el motivo. '
            "El anterior dejará de servir y recibirá uno nuevo de inmediato.</p>"
            '<form method="post" action="/api/registro/web/mi-qr/revocar">'
            + (f'<input type="hidden" name="csrf" value="{escape(csrf_token)}">' if csrf_token else "")
            + '<div class="campo">'
            '<label for="motivo">Motivo de revocación *</label>'
            '<input id="motivo" name="motivo" type="text" maxlength="300" required '
            'placeholder="Ej. Perdí mi celular">'
            "</div>"
            '<button class="btn btn-sec" type="submit">Revocar QR y emitir uno nuevo</button>'
            "</form>"
        )
    elif estado == "revocado":
        bloque = (
            '<div class="alerta" role="alert">'
            "Su QR fue revocado o su registro fue anulado y no hay un código vigente disponible."
            "</div>"
        )
        form_revocar = ""
    else:
        bloque = (
            '<div class="alerta" role="alert">'
            "No hay un registro de comerciante asociado a su sesión."
            "</div>"
        )
        form_revocar = ""
    cuerpo = (
        "<h1>Mi código QR</h1>"
        f"{aviso}"
        f"{alerta}"
        f"{bloque}"
        f"{form_revocar}"
    )
    return _pagina("Mi código QR", cuerpo)
