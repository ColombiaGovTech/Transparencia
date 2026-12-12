-- Registro de ayuda: apoyo histórico o nuevo, con su fuente y su nivel de certeza.
-- No es una entrega verificada por TRAZA. Dueño: ingesta (issue 09).
-- Solo la ciudad, el tipo de apoyo y el archivo de origen son obligatorios. El
-- documento y el teléfono nunca van en claro: seudónimo y cifrado, como en beneficiario.
CREATE TABLE traza.registro_ayuda (
    id                  uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id     uuid        NOT NULL REFERENCES traza.organizacion (id),
    beneficiario_id     uuid        REFERENCES traza.beneficiario (id),
    negocio_id          uuid        REFERENCES traza.negocio (id),
    seudonimo_documento bytea       CHECK (seudonimo_documento IS NULL OR octet_length(seudonimo_documento) = 32),
    version_llave       smallint    CHECK (version_llave IS NULL OR version_llave >= 1),
    contacto_cifrado    bytea,
    ciudad              text        NOT NULL,
    direccion           text,
    tipo_apoyo          text        NOT NULL,
    descripcion         text,
    monto_cop           bigint      CHECK (monto_cop IS NULL OR monto_cop >= 0),
    fecha               date,
    estado_entrega      text,
    archivo_origen      text        NOT NULL,
    certeza             double precision CHECK (certeza IS NULL OR (certeza >= 0 AND certeza <= 1)),
    creado_en           timestamptz NOT NULL DEFAULT now(),
    anulado_en          timestamptz,
    anulado_por         uuid,
    anulado_motivo      text,
    CONSTRAINT registro_ayuda_documento_con_version CHECK (
        (seudonimo_documento IS NULL) = (version_llave IS NULL)),
    CONSTRAINT registro_ayuda_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX registro_ayuda_beneficiario_idx ON traza.registro_ayuda (beneficiario_id);
SELECT traza.proteger_tabla('traza.registro_ayuda');
CREATE POLICY registro_ayuda_ver ON traza.registro_ayuda FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY registro_ayuda_insertar ON traza.registro_ayuda FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY registro_ayuda_actualizar ON traza.registro_ayuda FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
