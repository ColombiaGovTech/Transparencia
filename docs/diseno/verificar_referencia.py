"""Revisa y captura la referencia local con Playwright instalado en el entorno.

Uso desde la raíz: python3 docs/diseno/verificar_referencia.py
La página probada mantiene JavaScript desactivado. La instrumentación de pruebas
lee el DOM y estilos mediante Playwright; no añade scripts a la referencia.
"""
from pathlib import Path
import json
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent


def main():
    resultados = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(java_script_enabled=False)
        page.goto((ROOT / 'referencia.html').as_uri())
        page.evaluate('document.fonts.ready')
        assert page.locator('script').count() == 0
        assert page.locator('html').get_attribute('lang') == 'es-CO'
        for ancho in (320, 375, 1440):
            page.set_viewport_size({'width': ancho, 'height': 1000})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            for control in page.locator('a:visible, button:visible:not(:disabled), '
                                        'input:visible:not(:disabled), select:visible, '
                                        'summary:visible').all():
                if control.get_attribute('class') == 'skip':
                    continue
                caja = control.bounding_box()
                assert caja['width'] >= 44 and caja['height'] >= 44, (
                    ancho, control.text_content(), caja)
            if ancho in (375, 1440):
                page.screenshot(path=str(ROOT / 'capturas' / f'referencia-{ancho}.png'),
                                full_page=True)
            resultados.append({'ancho': ancho, 'sin_desborde': True,
                                'objetivos_44_px': True})
        # Teclado nativo: apertura y cierre de un acordeón sin scripts.
        acordeon = page.locator('.detail summary')
        acordeon.focus()
        page.keyboard.press('Enter')
        assert page.locator('.detail').get_attribute('open') is not None
        page.keyboard.press('Enter')
        assert page.locator('.detail').get_attribute('open') is None
        # Enlace del resumen de errores al campo afectado.
        page.locator('.error-summary a').click()
        assert page.evaluate('document.activeElement.id') == 'negocio'
        assert page.locator('#negocio').get_attribute('aria-describedby') == 'negocio-ayuda negocio-error'
        # Envío nativo GET a la muestra, sin una API ni guardado.
        page.locator('#negocio').fill('Tienda ficticia')
        page.locator('button[type=submit]').first.click()
        assert 'negocio=Tienda' in page.url
        page.evaluate('document.fonts.ready')
        page.emulate_media(reduced_motion='reduce')
        assert page.locator('.spinner').evaluate('(e) => getComputedStyle(e).animationName') == 'none'
        digitos = page.evaluate('''() => {
          const caja = document.createElement('span');
          caja.style.cssText = 'font-family:"Ancizar Sans";font-size:32px;font-variant-numeric:tabular-nums lining-nums;position:absolute';
          document.body.append(caja);
          const anchos = Array.from('0123456789', d => { caja.innerHTML = '<span class="tr-digito">' + d + '</span>'; return caja.firstElementChild.getBoundingClientRect().width; });
          caja.remove(); return anchos;
        }''')
        assert max(digitos) - min(digitos) < 0.05, digitos
        fuente = page.evaluate('document.fonts.check(\'400 18px "Ancizar Sans"\') && document.fonts.check(\'600 18px "Ancizar Sans"\')')
        assert fuente
        browser.close()
    peso = sum((ROOT / f).stat().st_size for f in (
        'referencia.html', 'tokens.css', 'fuentes/ancizar-latin.woff2',
        'fuentes/ancizar-latin-cursiva.woff2'))
    assert peso <= 100 * 1024
    print(json.dumps({'pantallas': resultados, 'teclado_acordeon': True,
                      'error_enlazado': True, 'envio_html': True,
                      'movimiento_reducido': True, 'digitos_tabulares': digitos,
                      'fuente_cargada': fuente, 'bytes_sin_compresion': peso},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
