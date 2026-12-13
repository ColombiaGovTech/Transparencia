-- La entidad publica su oferta en el catálogo (ADR 0024, reemplaza el punto 3 del ADR 0016).
-- Solo agrega: columnas, valores de estado, políticas y un disparador. No toca filas: las 58
-- ofertas reales quedan con origen 'catalogo_referencia', sin organización dueña y sin escritura.

ALTER TABLE traza.oferta
    ADD COLUMN organizacion_id  uuid REFERENCES traza.organizacion (id),
    ADD COLUMN origen           text NOT NULL DEFAULT 'catalogo_referencia'
                                CHECK (origen IN ('entidad', 'catalogo_referencia')),
    ADD COLUMN contacto_canal   text CHECK (contacto_canal IN ('correo', 'telefono', 'whatsapp', 'web', 'presencial')),
    ADD COLUMN contacto_valor   text CHECK (contacto_valor IS NULL OR length(btrim(contacto_valor)) > 0),
    ADD COLUMN contacto_horario text,
    ADD COLUMN fecha_cierre     date,
    -- Contacto del catálogo de referencia (T8): lo publicado por el oferente, con evidencia y fecha.
    ADD COLUMN contacto_telefono  text,
    ADD COLUMN contacto_correo    text,
    ADD COLUMN contacto_alcance   text CHECK (contacto_alcance IN ('especifico', 'general_oferente')),
    ADD COLUMN contacto_url_info  text CHECK (contacto_url_info ~ '^https?://'),
    ADD COLUMN contacto_evidencia text CHECK (contacto_evidencia ~ '^https?://'),
    ADD COLUMN contacto_fecha     date;

-- Nunca un teléfono ni un correo sin la página donde se vio y la fecha de consulta.
ALTER TABLE traza.oferta
    ADD CONSTRAINT oferta_contacto_con_evidencia CHECK (
        (contacto_telefono IS NULL AND contacto_correo IS NULL)
        OR (contacto_evidencia IS NOT NULL AND contacto_fecha IS NOT NULL));

-- El borrador es nuevo: lo ve solo su organización hasta que lo publique.
ALTER TABLE traza.oferta
    DROP CONSTRAINT oferta_estado_check,
    ADD CONSTRAINT oferta_estado_check CHECK (estado IN ('borrador', 'publicada', 'cerrada'));

-- Una oferta de entidad tiene dueña y contacto; una del catálogo de referencia no tiene dueña.
ALTER TABLE traza.oferta
    ADD CONSTRAINT oferta_origen_coherente CHECK (
        (origen = 'entidad' AND organizacion_id IS NOT NULL AND contacto_canal IS NOT NULL AND contacto_valor IS NOT NULL)
        OR (origen = 'catalogo_referencia' AND organizacion_id IS NULL));

CREATE INDEX oferta_organizacion_idx ON traza.oferta (organizacion_id) WHERE organizacion_id IS NOT NULL;

-- Lectura: cualquiera ve lo que no es borrador; el borrador, solo su organización.
DROP POLICY oferta_ver ON traza.oferta;
CREATE POLICY oferta_ver ON traza.oferta FOR SELECT TO traza_aplicacion
    USING (estado <> 'borrador'
           OR (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad()));

-- Escritura: quien opera la entidad, sobre las ofertas de su organización. El catálogo de
-- referencia no tiene organización, así que nadie de la aplicación lo escribe.
GRANT INSERT, UPDATE ON traza.oferta TO traza_aplicacion;
CREATE POLICY oferta_insertar ON traza.oferta FOR INSERT TO traza_aplicacion
    WITH CHECK (origen = 'entidad' AND organizacion_id = traza.claim_organizacion()
                AND traza.opera_su_organizacion() AND anulado_en IS NULL
                AND estado IN ('borrador', 'publicada'));
CREATE POLICY oferta_actualizar ON traza.oferta FOR UPDATE TO traza_aplicacion
    USING (origen = 'entidad' AND organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion())
    WITH CHECK (origen = 'entidad' AND organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion()
                AND (anulado_por IS NULL OR anulado_por = traza.claim_usuario()));

-- El veedor (consulta) no escribe, aunque la política diga opera_su_organizacion(): restrictivas.
SELECT traza.consulta_solo_lee('traza.oferta');

-- Las 58 ofertas ya están cargadas en staging y production, y la semilla no sobrescribe
-- (ON CONFLICT DO NOTHING). Aquí se completa su contacto, igual al de ofertas.json, antes de
-- que el disparador de abajo impida cambiar el contenido. Donde la tabla está vacía (pruebas)
-- no actualiza nada y la semilla trae los mismos valores.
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

-- De una oferta solo cambian el estado (hacia adelante) y las marcas de anulación. Para
-- corregir el contenido se anula con motivo y se publica otra: lo que el público leyó queda.
CREATE OR REPLACE FUNCTION traza.oferta_solo_cambia_estado() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF OLD.anulado_en IS NOT NULL THEN
        RAISE EXCEPTION 'Una oferta anulada no cambia.' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF (to_jsonb(NEW) - 'estado' - 'anulado_en' - 'anulado_por' - 'anulado_motivo')
       IS DISTINCT FROM (to_jsonb(OLD) - 'estado' - 'anulado_en' - 'anulado_por' - 'anulado_motivo') THEN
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

CREATE TRIGGER trg_oferta_solo_cambia_estado BEFORE UPDATE ON traza.oferta
    FOR EACH ROW EXECUTE FUNCTION traza.oferta_solo_cambia_estado();
