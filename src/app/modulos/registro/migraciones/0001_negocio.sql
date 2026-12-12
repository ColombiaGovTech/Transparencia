-- Negocio: establecimiento afectado; un beneficiario puede tener varios y cada uno
-- pertenece a una zona. Dueño: registro (issues 05 a 07).
CREATE TABLE traza.negocio (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    beneficiario_id uuid        NOT NULL REFERENCES traza.beneficiario (id),
    nombre          text        NOT NULL CHECK (length(btrim(nombre)) > 0),
    actividad       text,
    zona_codigo     text        REFERENCES traza.zona (codigo),
    ubicacion       geometry(Point, 4326),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT negocio_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX negocio_beneficiario_idx ON traza.negocio (beneficiario_id);
CREATE INDEX negocio_ubicacion_idx ON traza.negocio USING gist (ubicacion);
SELECT traza.proteger_tabla('traza.negocio');
CREATE POLICY negocio_ver ON traza.negocio FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY negocio_insertar ON traza.negocio FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY negocio_actualizar ON traza.negocio FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
