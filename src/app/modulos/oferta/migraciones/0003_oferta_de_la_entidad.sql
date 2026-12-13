-- La entidad publica su oferta en el catálogo (ADR 0023, reemplaza el punto 3 del ADR 0016).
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

-- De una oferta solo cambian el estado (hacia adelante) y las marcas de anulación. Para
-- corregir el contenido se anula con motivo y se publica otra: lo que el público leyó queda.
CREATE OR REPLACE FUNCTION traza.oferta_solo_cambia_estado() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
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
