-- Catálogo de ofertas públicas de apoyo y avisos de "posible elegible" confirmados (ADR 0016).
-- Dueño: oferta. El catálogo son datos públicos y no personales, con fuente y fecha por fila:
-- lo lee cualquiera, también sin sesión (oferta institucional pública), y nadie lo escribe desde
-- la aplicación (se carga con la semilla). Es la única tabla de lectura pública: no tiene
-- organización ni columnas personales, y una prueba lo verifica.
-- El aviso lo propone el cruce por reglas y lo confirma una persona de la entidad, a su nombre.
-- Nada se borra: proteger_tabla bloquea DELETE y TRUNCATE; lo que no vale se anula con motivo.
CREATE TABLE traza.oferta (
    codigo             text        PRIMARY KEY CHECK (length(btrim(codigo)) > 0),
    nombre             text        NOT NULL CHECK (length(btrim(nombre)) > 0),
    descripcion        text,
    oferente           text        NOT NULL CHECK (length(btrim(oferente)) > 0),
    nivel              text        NOT NULL CHECK (nivel IN ('nacional', 'departamental', 'municipal', 'sociedad_civil', 'privado')),
    foco               text        NOT NULL CHECK (foco IN ('credito', 'dinero', 'garantia', 'especie', 'punto_de_venta',
                                       'comercializacion', 'asistencia_tecnica', 'formacion', 'proteccion_social', 'otro')),
    monto_texto        text,
    formalidad_minima  text        NOT NULL CHECK (formalidad_minima IN ('sin_registro', 'rut', 'registro_mercantil', 'formal_con_empleados')),
    tamanos            text,
    sectores           text        NOT NULL CHECK (length(btrim(sectores)) > 0),
    poblaciones        text,
    necesidades        text,
    requisitos         text,
    requiere_rud       text        NOT NULL CHECK (requiere_rud IN ('si', 'no')),
    canal_acceso       text        NOT NULL CHECK (length(btrim(canal_acceso)) > 0),
    vinculo_sismo      text        NOT NULL CHECK (vinculo_sismo IN ('si', 'no')),
    estado             text        NOT NULL CHECK (estado IN ('publicada', 'cerrada')),
    verificacion       text        NOT NULL CHECK (verificacion IN ('verificada', 'por_verificar')),
    alcance            text        NOT NULL CHECK (length(btrim(alcance)) > 0),
    lugar              text        NOT NULL CHECK (length(btrim(lugar)) > 0),
    url_fuente         text        NOT NULL CHECK (url_fuente ~ '^https?://'),
    fecha_consulta     date        NOT NULL,
    fecha_corte_fuente text,
    creado_en          timestamptz NOT NULL DEFAULT now(),
    anulado_en         timestamptz,
    anulado_por        uuid,
    anulado_motivo     text,
    CONSTRAINT oferta_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
SELECT traza.proteger_tabla('traza.oferta');
CREATE POLICY oferta_ver ON traza.oferta FOR SELECT TO traza_aplicacion
    USING (true);
-- Sin política de INSERT ni UPDATE: con RLS forzado, la aplicación no escribe el catálogo.

CREATE TABLE traza.aviso_oferta (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    oferta_codigo   text        NOT NULL REFERENCES traza.oferta (codigo),
    negocio_id      uuid        NOT NULL REFERENCES traza.negocio (id),
    beneficiario_id uuid        NOT NULL REFERENCES traza.beneficiario (id),
    motivos         text        NOT NULL CHECK (length(btrim(motivos)) > 0),
    confirmado_por  uuid        NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT aviso_oferta_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE UNIQUE INDEX aviso_oferta_vigente_unico ON traza.aviso_oferta (organizacion_id, oferta_codigo, negocio_id)
    WHERE anulado_en IS NULL;
CREATE INDEX aviso_oferta_beneficiario_idx ON traza.aviso_oferta (beneficiario_id);
SELECT traza.proteger_tabla('traza.aviso_oferta');
CREATE POLICY aviso_oferta_ver ON traza.aviso_oferta FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY aviso_oferta_ver_propio ON traza.aviso_oferta FOR SELECT TO traza_aplicacion
    USING (traza.claim_rol() = 'comerciante' AND beneficiario_id IN (
        SELECT b.id FROM traza.beneficiario b WHERE b.usuario_id = traza.claim_usuario()));
CREATE POLICY aviso_oferta_insertar ON traza.aviso_oferta FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad()
                AND confirmado_por = traza.claim_usuario() AND anulado_en IS NULL);
CREATE POLICY aviso_oferta_actualizar ON traza.aviso_oferta FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
