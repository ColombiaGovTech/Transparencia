-- Completa el contacto de las ofertas del catálogo de referencia que ya estaban cargadas (#175).
-- La 0003 lo intentó con un UPDATE, pero la tabla tiene RLS forzado y el rol que migra no se salta
-- las políticas: la política de UPDATE es para traza_aplicacion y solo sobre ofertas de entidad, así
-- que el UPDATE no tocó ninguna fila. La 0003 ya está aplicada y no se edita.
--
-- Aquí, sin desactivar RLS ni el disparador (prohibido en las migraciones):
--   1. El disparador deja que quien no es la aplicación (el rol que migra) complete las columnas de
--      contacto de una oferta del catálogo de referencia. La aplicación sigue sin poder tocarlas.
--   2. Dos políticas temporales para el rol que migra le dejan ver y actualizar esas filas, y se
--      quitan al final de esta misma migración.
-- Los valores son los de ofertas.json (contacto publicado por cada oferente, con su evidencia).

CREATE OR REPLACE FUNCTION traza.oferta_solo_cambia_estado() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_contacto CONSTANT text[] := ARRAY['contacto_telefono', 'contacto_correo', 'contacto_alcance',
                                        'contacto_url_info', 'contacto_evidencia', 'contacto_fecha'];
    v_libres text[] := ARRAY['estado', 'anulado_en', 'anulado_por', 'anulado_motivo'];
BEGIN
    -- Solo el rol que migra (nunca la aplicación) completa el contacto del catálogo de referencia.
    IF OLD.origen = 'catalogo_referencia' AND current_user <> 'traza_aplicacion' THEN
        v_libres := v_libres || v_contacto;
    END IF;
    IF (to_jsonb(NEW) - v_libres) IS DISTINCT FROM (to_jsonb(OLD) - v_libres) THEN
        RAISE EXCEPTION 'De una oferta solo cambian el estado y las marcas de anulación.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.estado IS DISTINCT FROM OLD.estado
       AND NOT ((OLD.estado = 'borrador' AND NEW.estado IN ('publicada', 'cerrada'))
                OR (OLD.estado = 'publicada' AND NEW.estado = 'cerrada')) THEN
        RAISE EXCEPTION 'El estado de una oferta solo avanza: de borrador a publicada y de ahí a cerrada.'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE POLICY oferta_migracion_ver ON traza.oferta FOR SELECT TO CURRENT_USER
    USING (origen = 'catalogo_referencia');
CREATE POLICY oferta_migracion_contacto ON traza.oferta FOR UPDATE TO CURRENT_USER
    USING (origen = 'catalogo_referencia') WITH CHECK (origen = 'catalogo_referencia');

UPDATE traza.oferta o SET
    contacto_telefono = v.telefono, contacto_correo = v.correo, contacto_alcance = v.alcance,
    contacto_url_info = v.url_info, contacto_evidencia = v.evidencia, contacto_fecha = v.fecha
FROM (VALUES
    ('OF-N01', '01 8000 18 0710 (gratuita) · (601) 742 0281 · (601) 486 3000', 'contactenos@bancoldex.com', 'general_oferente', 'https://www.bancoldex.com/lineas-de-credito', 'https://www.bancoldex.com/es/contactenos', '2026-12-13'::date),
    ('OF-N02', '01 8000 18 0710 (gratuita) · (601) 742 0281 · (601) 486 3000', 'contactenos@bancoldex.com', 'general_oferente', 'https://www.bancoldex.com/lineas-de-credito', 'https://www.bancoldex.com/es/contactenos', '2026-12-13'::date),
    ('OF-N03', '01 8000 18 0710 (gratuita) · (601) 742 0281 · (601) 486 3000', 'contactenos@bancoldex.com', 'general_oferente', 'https://www.bancoldex.com/lineas-de-credito', 'https://www.bancoldex.com/es/contactenos', '2026-12-13'::date),
    ('OF-N04', '01 8000 18 0710 (gratuita) · (601) 742 0281 · (601) 486 3000', 'contactenos@bancoldex.com', 'general_oferente', 'https://www.bancoldex.com/sites/default/files/2026-02/Li%CC%81nea%20de%20cre%CC%81dito%20A%20pulso.pdf', 'https://www.bancoldex.com/es/contactenos', '2026-12-13'::date),
    ('OF-N05', '(601) 381 4100', 'confecamaras@confecamaras.org.co', 'general_oferente', 'https://www.presidencia.gov.co/prensa/Paginas/Decreto-1418-establece-medidas-para-la-recuperacion-empresarial-en-las-zonas-afectadas-por-el-terremoto-260918.aspx', 'https://www.confecamaras.org.co/', '2026-12-13'::date),
    ('OF-N06', '01 8000 112 518 (gratuita) · (601) 518 5830', 'solucionesdocumental@mintrabajo.gov.co', 'general_oferente', 'https://www.presidencia.gov.co/prensa/Paginas/Gobierno-decreto-medidas-para-proteger-el-empleo-y-los-ingresos-de-personas-trabajadoras-damnificadas-260919.aspx', 'https://www.mintrabajo.gov.co/atencion-al-ciudadano/centro-de-orientacion-y-atencion-laboral', '2026-12-13'::date),
    ('OF-N07', '01 8000 112 518 (gratuita) · (601) 518 5830', 'solucionesdocumental@mintrabajo.gov.co', 'general_oferente', 'https://www.presidencia.gov.co/prensa/Paginas/Gobierno-decreto-medidas-para-proteger-el-empleo-y-los-ingresos-de-personas-trabajadoras-damnificadas-260919.aspx', 'https://www.mintrabajo.gov.co/atencion-al-ciudadano/centro-de-orientacion-y-atencion-laboral', '2026-12-13'::date),
    ('OF-N08', '01 8000 113 200 (gratuita) · (601) 552 9696', 'contactenos@gestiondelriesgo.gov.co', 'general_oferente', 'https://www.pereira.gov.co/publicaciones.php?id=11375', 'https://portal.gestiondelriesgo.gov.co/', '2026-12-13'::date),
    ('OF-N09', '01 8000 95 1100 (gratuita desde fijo)', 'WhatsApp 318 806 7329', 'general_oferente', 'https://prosperidadsocial.gov.co/atencion-al-ciudadano/', 'https://prosperidadsocial.gov.co/transparencia/mecanismos-de-contacto/', '2026-12-13'::date),
    ('OF-N10', '(601) 489 9000', NULL, 'general_oferente', 'https://www.dian.gov.co/atencionciudadano/contactenos/Paginas/asistenciatelefonica.aspx', 'https://www.dian.gov.co/atencionciudadano/contactenos/Paginas/asistenciatelefonica.aspx', '2026-12-13'::date),
    ('OF-N11', NULL, NULL, NULL, 'https://dapre.presidencia.gov.co/normativa/normativa/DECRETO%20No.%201423%20DEL%2017%20DE%20SEPTIEMBRE%20DE%202026.pdf', NULL, NULL::date),
    ('OF-N12', NULL, NULL, NULL, 'https://sidn.ramajudicial.gov.co/SIDN/NORMATIVA/TEXTOS_COMPLETOS/5_DECRETOS/DECRETOS%202026/Decreto%201416%20de%202026.pdf', NULL, NULL::date),
    ('OF-N13', '01 8000 112 518 (gratuita) · (601) 518 5830', 'solucionesdocumental@mintrabajo.gov.co', 'general_oferente', 'https://cancilleria.gov.co/normograma/compilacion/docs/circular_mintra_0096_2026.htm', 'https://www.mintrabajo.gov.co/atencion-al-ciudadano/centro-de-orientacion-y-atencion-laboral', '2026-12-13'::date),
    ('OF-N14', '01 8000 95 8283 (gratuita) · (601) 606 7676', NULL, 'general_oferente', 'https://convocatorias.innpulsacolombia.com/', 'https://www.mincit.gov.co/prensa/noticias/industria/a-pulso-nueva-linea-de-credito-economia-popular', '2026-12-13'::date),
    ('OF-N15', '01 8000 95 8283 (gratuita) · (601) 606 7676', NULL, 'general_oferente', 'https://convocatorias.innpulsacolombia.com/', 'https://www.mincit.gov.co/prensa/noticias/industria/a-pulso-nueva-linea-de-credito-economia-popular', '2026-12-13'::date),
    ('OF-N16', NULL, 'info@innpulsacolombia.com', NULL, 'https://convocatorias.innpulsacolombia.com/', 'https://www.innpulsacolombia.com/escribenos/', '2026-12-13'::date),
    ('OF-N17', '01 8000 91 0270 (gratuita) · (601) 343 0111 · 01 8000 91 0682 (empresarios)', 'servicioalciudadano@sena.edu.co', 'general_oferente', 'https://www.fondoemprender.com/', 'https://agenciapublicadeempleo.sena.edu.co/', '2026-12-13'::date),
    ('OF-N18', '01 8000 91 0270 (gratuita) · (601) 343 0111 · 01 8000 91 0682 (empresarios)', 'servicioalciudadano@sena.edu.co', 'general_oferente', 'https://agenciapublicadeempleo.sena.edu.co/', 'https://agenciapublicadeempleo.sena.edu.co/', '2026-12-13'::date),
    ('OF-N19', '01 8000 410 777 (gratuita) · (601) 487 0300', NULL, 'especifico', 'https://www.colpensiones.gov.co/beps/', 'https://www.colpensiones.gov.co/beps/', '2026-12-13'::date),
    ('OF-N20', '01 8000 9 12345 · (602) 554 0505 · (601) 343 0000', NULL, 'general_oferente', 'https://www.bancolombia.com/acerca-de/sala-prensa/noticias/productos-servicios/linea-soy-choco-pyme', 'https://www.bancolombia.com/empresas/productos-servicios/canales-servicio/sucursal-telefonica/linea-empresas', '2026-12-13'::date),
    ('OF-N21', NULL, NULL, 'general_oferente', 'https://www.fng.gov.co/', 'https://www.fng.gov.co/atencion-y-servicios/buzon-de-preguntas-y-sugerencias-pqrs', '2026-12-13'::date),
    ('OF-N22', '01 8000 114 319 (gratuita) · (606) 891 8610 · (602) 485 1411', NULL, 'general_oferente', 'https://www.supersociedades.gov.co/noticias-supersociedades/-/asset_publisher/atwl/content/el-milagro-de-las-regiones-llega-a-manizales-para-impulsar-la-recuperaci%C3%B3n-empresarial', 'https://www.supersociedades.gov.co/canal-telefonico', '2026-12-13'::date),
    ('OF-D01', '01 8000 972 033 (gratuita) · (602) 620 0000', 'contactenos@valledelcauca.gov.co', 'general_oferente', 'https://www.valledelcauca.gov.co/', 'https://www.valledelcauca.gov.co/publicaciones/91010/tres-meses-del-terremoto-asi-avanza-la-reconstruccion-recuperando-vidas-esperanza-y-un-departamento-que-no-se-rinde/', '2026-12-13'::date),
    ('OF-D02', '01 8000 972 033 (gratuita) · (602) 620 0000', 'contactenos@valledelcauca.gov.co', 'general_oferente', 'https://www.valledelcauca.gov.co/publicaciones/91010/tres-meses-del-terremoto-asi-avanza-la-reconstruccion-recuperando-vidas-esperanza-y-un-departamento-que-no-se-rinde/', 'https://www.valledelcauca.gov.co/publicaciones/91010/tres-meses-del-terremoto-asi-avanza-la-reconstruccion-recuperando-vidas-esperanza-y-un-departamento-que-no-se-rinde/', '2026-12-13'::date),
    ('OF-D03', '(602) 608 0035', 'ventanilla@infivalle.gov.co', 'general_oferente', 'https://www.infivalle.gov.co/', 'https://www.infivalle.gov.co/', '2026-12-13'::date),
    ('OF-D04', NULL, NULL, 'general_oferente', NULL, NULL, NULL::date),
    ('OF-D05', '01 8000 972 033 (gratuita) · (602) 620 0000', 'contactenos@valledelcauca.gov.co', 'general_oferente', 'https://www.valledelcauca.gov.co/', 'https://www.valledelcauca.gov.co/publicaciones/91010/tres-meses-del-terremoto-asi-avanza-la-reconstruccion-recuperando-vidas-esperanza-y-un-departamento-que-no-se-rinde/', '2026-12-13'::date),
    ('OF-D06', '01 8000 972 033 (gratuita) · (602) 620 0000', 'contactenos@valledelcauca.gov.co', 'general_oferente', 'https://www.valledelcauca.gov.co/', 'https://www.valledelcauca.gov.co/publicaciones/91010/tres-meses-del-terremoto-asi-avanza-la-reconstruccion-recuperando-vidas-esperanza-y-un-departamento-que-no-se-rinde/', '2026-12-13'::date),
    ('OF-M01', '(606) 324 8000 · (606) 324 8179', 'contactenos@pereira.gov.co', 'general_oferente', 'https://www.pereira.gov.co/publicaciones/11309/todos-por-el-renacimiento-de-la-gran-pereiraalcalde-gestiono-recursos-con-el-fondo-milagro/', 'https://www.pereira.gov.co/', '2026-12-13'::date),
    ('OF-M02', '(606) 324 8000 · (606) 324 8179', 'contactenos@pereira.gov.co', 'general_oferente', 'https://www.pereira.gov.co/publicaciones/11309/todos-por-el-renacimiento-de-la-gran-pereiraalcalde-gestiono-recursos-con-el-fondo-milagro/', 'https://www.pereira.gov.co/', '2026-12-13'::date),
    ('OF-M03', '(606) 324 8000 · (606) 324 8179', 'contactenos@pereira.gov.co', 'general_oferente', 'https://www.pereira.gov.co/publicaciones/11309/todos-por-el-renacimiento-de-la-gran-pereiraalcalde-gestiono-recursos-con-el-fondo-milagro/', 'https://www.pereira.gov.co/', '2026-12-13'::date),
    ('OF-M04', '(606) 324 8000 · (606) 324 8179', 'contactenos@pereira.gov.co', 'general_oferente', 'https://www.pereira.gov.co/publicaciones.php?id=11331', 'https://www.pereira.gov.co/', '2026-12-13'::date),
    ('OF-M05', '(606) 324 8000 · (606) 324 8179', 'contactenos@pereira.gov.co', 'general_oferente', 'https://www.pereira.gov.co/', 'https://www.pereira.gov.co/', '2026-12-13'::date),
    ('OF-M06', NULL, NULL, 'general_oferente', 'https://www.cali.gov.co/publicaciones/194912/cali-activa-una-ruta-de-reactivacion-economica-para-miles-de-negocios-afectados-por-el-sismo/', 'https://www.cali.gov.co/desarrolloeconomico/', '2026-12-13'::date),
    ('OF-M07', NULL, NULL, 'especifico', 'https://www.cali.gov.co/gobierno/publicaciones/194033/el-corazon-economico-de-cali-se-levanta-avanza-caracterizacion-de-afectaciones-tras-el-terremoto-entre-comerciantes-y-negociantes-del-centro/', 'https://www.cali.gov.co/gobierno/publicaciones/194033/el-corazon-economico-de-cali-se-levanta-avanza-caracterizacion-de-afectaciones-tras-el-terremoto-entre-comerciantes-y-negociantes-del-centro/', '2026-12-13'::date),
    ('OF-M08', '195 · (602) 885 6173 · 01 8000 222 195 (nacional)', NULL, 'general_oferente', 'https://www.cali.gov.co/publicaciones/194912/cali-activa-una-ruta-de-reactivacion-economica-para-miles-de-negocios-afectados-por-el-sismo/', 'https://www.cali.gov.co/desarrolloeconomico/', '2026-12-13'::date),
    ('OF-M09', '195 · (602) 885 6173 · 01 8000 222 195 (nacional)', NULL, 'general_oferente', 'https://www.cali.gov.co/publicaciones/194285/alcaldia-de-cali-avanza-en-la-reubicacion-de-110-comerciantes-de-san-andresito-del-sur/', 'https://www.cali.gov.co/desarrolloeconomico/', '2026-12-13'::date),
    ('OF-M10', '195 · (602) 885 6173 · 01 8000 222 195 (nacional)', NULL, 'general_oferente', 'https://www.cali.gov.co/publicaciones/194912/cali-activa-una-ruta-de-reactivacion-economica-para-miles-de-negocios-afectados-por-el-sismo/', 'https://www.cali.gov.co/desarrolloeconomico/', '2026-12-13'::date),
    ('OF-M11', '195 · (602) 885 6173 · 01 8000 222 195 (nacional)', NULL, 'general_oferente', 'https://normagrama.cali.gov.co/compilacion/docs/a_concali_0647_2026.htm', 'https://www.cali.gov.co/desarrolloeconomico/', '2026-12-13'::date),
    ('OF-M12', '01 8000 968 988 (gratuita) · (606) 892 8000', NULL, 'general_oferente', 'https://centrodeinformacion.manizales.gov.co/alcaldia-inicio-entrega-de-aportes-para-la-recuperacion-patrimonial-a-propietarios-de-vivienda-y-comerciantes/', 'https://www.manizales.gov.co/', '2026-12-13'::date),
    ('OF-M13', '01 8000 968 988 (gratuita) · (606) 892 8000', NULL, 'general_oferente', 'https://centrodeinformacion.manizales.gov.co/manizales-se-prepara-la-reconstruccion-de-los-sectores-afectados/', 'https://www.manizales.gov.co/', '2026-12-13'::date),
    ('OF-M14', '01 8000 968 988 (gratuita) · (606) 892 8000', NULL, 'general_oferente', 'https://www.manizales.gov.co/', 'https://www.manizales.gov.co/', '2026-12-13'::date),
    ('OF-M15', '01 8000 968 988 (gratuita) · (606) 892 8000', NULL, 'general_oferente', 'https://centrodeinformacion.manizales.gov.co/balance-del-puesto-de-mando-unificado-pmu-y-activacion-del-plan-de-reconstruccion/', 'https://www.manizales.gov.co/', '2026-12-13'::date),
    ('OF-M16', '01 8000 968 988 (gratuita) · (606) 892 8000', NULL, 'general_oferente', 'https://centrodeinformacion.manizales.gov.co/subsidio-de-arrendamiento-para-familias-afectadas-por-el-sismo/', 'https://centrodeinformacion.manizales.gov.co/subsidio-de-arrendamiento-para-familias-afectadas-por-el-sismo/', '2026-12-13'::date),
    ('OF-M17', '01 8000 968 988 (gratuita) · (606) 892 8000', NULL, 'general_oferente', 'https://www.manizales.gov.co/', 'https://www.manizales.gov.co/', '2026-12-13'::date),
    ('OF-M18', NULL, 'WhatsApp 318 349 9804', 'general_oferente', 'https://www.armenia.gov.co/alcaldia-aportara-1-000-millones-a-la-alianza-por-la-reactivacion-economica-de-armenia', 'https://www.camaraarmenia.org.co/', '2026-12-13'::date),
    ('OF-M19', '(606) 351 5333 (ext. 100)', 'archivo@dosquebradas.gov.co', 'general_oferente', 'https://www.dosquebradas.gov.co/web/dosquebradas/ciudad/sala-de-prensa/noticias/303-vigencia-2026/10327-alcaldia-de-dosquebradas-entrego-65-ayudas-humanitarias-a-trabajadores-que-perdieron-sus-empleos-tras-el-terremoto', 'https://www.dosquebradas.gov.co/web/dosquebradas/ciudad/sala-de-prensa/noticias/303-vigencia-2026/10312-dosquebradas-acerca-creditos-de-hasta-300-millones-a-empresarios-afectados-por-el-terremoto', '2026-12-13'::date),
    ('OF-M20', '(606) 351 5333 (ext. 100)', 'archivo@dosquebradas.gov.co', 'general_oferente', 'https://www.dosquebradas.gov.co/web/dosquebradas/ciudad/sala-de-prensa/noticias/303-vigencia-2026/10312-dosquebradas-acerca-creditos-de-hasta-300-millones-a-empresarios-afectados-por-el-terremoto', 'https://www.dosquebradas.gov.co/web/dosquebradas/ciudad/sala-de-prensa/noticias/303-vigencia-2026/10312-dosquebradas-acerca-creditos-de-hasta-300-millones-a-empresarios-afectados-por-el-terremoto', '2026-12-13'::date),
    ('OF-M21', '(604) 672 5731', 'contacto@quibdo-choco.gov.co', 'general_oferente', 'https://www.quibdo-choco.gov.co/', 'https://www.quibdo-choco.gov.co/', '2026-12-13'::date),
    ('OF-S01', NULL, NULL, 'general_oferente', 'https://www.fenalco.com.co/blog/noticias-10/fenalco-fortalece-su-apoyo-a-los-comerciantes-afectados-tras-el-sismo-del-10-de-agosto-9147', 'https://www.fenalco.com.co/blog/noticias-10/fenalco-fortalece-su-apoyo-a-los-comerciantes-afectados-tras-el-sismo-del-10-de-agosto-9147', '2026-12-13'::date),
    ('OF-S02', '01 8000 948 787 · (606) 313 5700', 'WhatsApp 317 244 9933', 'general_oferente', 'https://www.comfamiliar.com/', 'https://www.comfamiliar.com/', '2026-12-13'::date),
    ('OF-S03', '01 8000 968 410 (gratuita) · (602) 486 6565 · (602) 485 9999', 'WhatsApp 315 655 2124', 'general_oferente', 'https://www.comfandi.com.co/', 'https://www.comfandi.com.co/', '2026-12-13'::date),
    ('OF-S04', NULL, NULL, 'general_oferente', 'https://ccmpc.org.co/', 'https://ccmpc.org.co/', '2026-12-13'::date),
    ('OF-S05', '(602) 881 1118', NULL, 'general_oferente', 'https://propacifico.org/', 'https://propacifico.org/', '2026-12-13'::date),
    ('OF-P01', '01 8000 9 12345 · (602) 554 0505 · (601) 343 0000', 'WhatsApp 301 353 6788', 'general_oferente', 'https://www.bancolombia.com/personas/contactanos/bancolombia', 'https://www.bancolombia.com/personas/contactanos/bancolombia', '2026-12-13'::date),
    ('OF-P02', '01 8000 9 12345 · (602) 554 0505 · (601) 343 0000', NULL, 'general_oferente', 'https://www.bancolombia.com/empresas/contactanos/bancolombia', 'https://www.bancolombia.com/empresas/productos-servicios/canales-servicio/sucursal-telefonica/linea-empresas', '2026-12-13'::date),
    ('OF-P03', '01 8000 9 12345 · (602) 554 0505 · (601) 343 0000', NULL, 'general_oferente', 'https://www.bancolombia.com/empresas/contactanos/bancolombia', 'https://www.bancolombia.com/empresas/productos-servicios/canales-servicio/sucursal-telefonica/linea-empresas', '2026-12-13'::date)
) AS v (codigo, telefono, correo, alcance, url_info, evidencia, fecha)
WHERE o.codigo = v.codigo AND o.origen = 'catalogo_referencia';

DROP POLICY oferta_migracion_ver ON traza.oferta;
DROP POLICY oferta_migracion_contacto ON traza.oferta;
