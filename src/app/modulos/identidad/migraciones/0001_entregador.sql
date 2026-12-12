-- Entregador: persona con cuenta propia que distribuye. Dueño: identidad (issue 03).
CREATE TABLE traza.entregador (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    usuario_id      uuid        NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT entregador_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX entregador_usuario_idx ON traza.entregador (usuario_id);
SELECT traza.proteger_tabla('traza.entregador');
CREATE POLICY entregador_ver ON traza.entregador FOR SELECT TO traza_aplicacion
    USING ((organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
           OR usuario_id = traza.claim_usuario());
CREATE POLICY entregador_insertar ON traza.entregador FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY entregador_actualizar ON traza.entregador FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
