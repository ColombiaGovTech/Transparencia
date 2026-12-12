-- Programa, jornada y entrega. Dueño: entregas (issues 12 y 13).
-- El historial de cambios de estado (evento_entrega) y la posición del entregador
-- los agrega el issue 12 en su propia migración.
CREATE TABLE traza.programa (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    nombre          text        NOT NULL CHECK (length(btrim(nombre)) > 0),
    tipo_apoyo      text        NOT NULL,
    periodo_inicio  date        NOT NULL,
    periodo_fin     date        NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT programa_periodo_valido CHECK (periodo_fin >= periodo_inicio),
    CONSTRAINT programa_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
SELECT traza.proteger_tabla('traza.programa');
CREATE POLICY programa_ver ON traza.programa FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY programa_insertar ON traza.programa FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY programa_actualizar ON traza.programa FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());

CREATE TABLE traza.jornada (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    programa_id     uuid        NOT NULL REFERENCES traza.programa (id),
    zona_codigo     text        NOT NULL REFERENCES traza.zona (codigo),
    nombre          text        NOT NULL CHECK (length(btrim(nombre)) > 0),
    fecha           date        NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT jornada_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
SELECT traza.proteger_tabla('traza.jornada');
CREATE POLICY jornada_ver ON traza.jornada FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY jornada_insertar ON traza.jornada FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY jornada_actualizar ON traza.jornada FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());

-- Estados: ver docs/flujos/estados-de-la-entrega.md. Ningún estado salta a
-- "confirmada" sin un escaneo de QR válido; esa regla la impone el issue 13.
CREATE TABLE traza.entrega (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    jornada_id      uuid        NOT NULL REFERENCES traza.jornada (id),
    beneficiario_id uuid        NOT NULL REFERENCES traza.beneficiario (id),
    entregador_id   uuid        REFERENCES traza.entregador (id),
    estado          text        NOT NULL CHECK (estado IN (
                        'programada', 'asignada', 'en_camino', 'reportada', 'confirmada', 'observada')),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT entrega_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX entrega_jornada_idx ON traza.entrega (jornada_id);
CREATE INDEX entrega_entregador_idx ON traza.entrega (entregador_id);
SELECT traza.proteger_tabla('traza.entrega');
-- La entidad ve las de su organización; el entregador, solo las que le asignaron.
CREATE POLICY entrega_ver ON traza.entrega FOR SELECT TO traza_aplicacion
    USING ((organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
           OR (traza.claim_rol() = 'entregador' AND entregador_id IN (
                SELECT e.id FROM traza.entregador e WHERE e.usuario_id = traza.claim_usuario())));
CREATE POLICY entrega_insertar ON traza.entrega FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY entrega_actualizar ON traza.entrega FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
