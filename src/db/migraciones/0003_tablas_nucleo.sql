-- Tablas del núcleo: organizacion, usuario_organizacion, beneficiario, zona y
-- auditoria, con sus políticas de acceso por fila.
--
-- Regla común: cada organización ve y escribe solo lo suyo. El rol público no
-- tiene permisos sobre ninguna de estas tablas. Las políticas son permisivas: un
-- módulo puede agregar las suyas en sus propias migraciones sin tocar estas.

-- ---------------------------------------------------------------- organizacion
CREATE TABLE traza.organizacion (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre          text        NOT NULL CHECK (length(btrim(nombre)) > 0),
    tipo            text        NOT NULL CHECK (tipo IN ('alcaldia', 'fundacion', 'empresa', 'veedor')),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT organizacion_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
SELECT traza.proteger_tabla('traza.organizacion');
CREATE POLICY organizacion_ver ON traza.organizacion FOR SELECT TO traza_aplicacion
    USING (id = traza.claim_organizacion());

-- ---------------------------------------------------------- usuario_organizacion
-- Un usuario (identidad que define el issue 03) con un rol dentro de una organización.
CREATE TABLE traza.usuario_organizacion (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id      uuid        NOT NULL,
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    rol             text        NOT NULL CHECK (rol IN ('entidad', 'entregador', 'comerciante', 'admin')),
    nombre_visible  text        NOT NULL CHECK (length(btrim(nombre_visible)) > 0),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT usuario_organizacion_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX usuario_organizacion_usuario_idx ON traza.usuario_organizacion (usuario_id);
SELECT traza.proteger_tabla('traza.usuario_organizacion');
CREATE POLICY usuario_organizacion_ver ON traza.usuario_organizacion FOR SELECT TO traza_aplicacion
    USING ((organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
           OR usuario_id = traza.claim_usuario());
CREATE POLICY usuario_organizacion_insertar ON traza.usuario_organizacion FOR INSERT TO traza_aplicacion
    WITH CHECK (traza.claim_rol() = 'admin' AND organizacion_id = traza.claim_organizacion());
CREATE POLICY usuario_organizacion_actualizar ON traza.usuario_organizacion FOR UPDATE TO traza_aplicacion
    USING (traza.claim_rol() = 'admin' AND organizacion_id = traza.claim_organizacion())
    WITH CHECK (traza.claim_rol() = 'admin' AND organizacion_id = traza.claim_organizacion());

-- ----------------------------------------------------------------- beneficiario
-- El documento no se guarda: solo su seudónimo HMAC-SHA256 y la versión de la
-- llave. El contacto se guarda cifrado (AES-GCM atado a tabla, campo e id).
CREATE TABLE traza.beneficiario (
    id                  uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id     uuid        NOT NULL REFERENCES traza.organizacion (id),
    usuario_id          uuid,
    seudonimo_documento bytea       NOT NULL CHECK (octet_length(seudonimo_documento) = 32),
    version_llave       smallint    NOT NULL CHECK (version_llave >= 1),
    contacto_cifrado    bytea,
    creado_en           timestamptz NOT NULL DEFAULT now(),
    anulado_en          timestamptz,
    anulado_por         uuid,
    anulado_motivo      text,
    CONSTRAINT beneficiario_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX beneficiario_organizacion_idx ON traza.beneficiario (organizacion_id);
CREATE INDEX beneficiario_seudonimo_idx ON traza.beneficiario (seudonimo_documento, version_llave);
SELECT traza.proteger_tabla('traza.beneficiario');
CREATE POLICY beneficiario_ver ON traza.beneficiario FOR SELECT TO traza_aplicacion
    USING ((organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
           OR (traza.claim_rol() = 'comerciante' AND usuario_id = traza.claim_usuario()));
CREATE POLICY beneficiario_insertar ON traza.beneficiario FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY beneficiario_actualizar ON traza.beneficiario FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());

-- ------------------------------------------------------------------------- zona
-- Celda hexagonal de la malla de la ciudad; unidad de agregación pública. La
-- geometría no lleva cifras. Cualquier sesión autenticada la lee; el rol público
-- no, porque la capa pública se sirve desde los cortes del observatorio.
CREATE TABLE traza.zona (
    codigo          text        PRIMARY KEY CHECK (length(btrim(codigo)) > 0),
    ciudad          text        NOT NULL,
    tamano_celda_m  integer     NOT NULL CHECK (tamano_celda_m > 0),
    geom            geometry(Polygon, 4326) NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT zona_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX zona_geom_idx ON traza.zona USING gist (geom);
SELECT traza.proteger_tabla('traza.zona');
CREATE POLICY zona_ver ON traza.zona FOR SELECT TO traza_aplicacion
    USING (traza.claim_rol() IS NOT NULL);

-- -------------------------------------------------------------------- auditoria
-- Solo inserción, con hash encadenado al de la fila anterior. El trigger asigna el
-- número, la hora, quién actúa (de los claims) y el hash; lo que envíe el cliente
-- en esas columnas se descarta. El candado serializa las inserciones para que la
-- cadena tenga un solo orden.
CREATE TABLE traza.auditoria (
    id              bigint      PRIMARY KEY,
    ocurrido_en     timestamptz NOT NULL,
    usuario_id      uuid,
    organizacion_id uuid,
    rol             text,
    accion          text        NOT NULL CHECK (length(btrim(accion)) > 0),
    entidad         text        NOT NULL CHECK (length(btrim(entidad)) > 0),
    entidad_id      text,
    detalle         jsonb       NOT NULL DEFAULT '{}'::jsonb,
    hash_anterior   bytea,
    hash            bytea       NOT NULL
);

CREATE OR REPLACE FUNCTION traza.hash_auditoria(
    p_anterior bytea, p_id bigint, p_ocurrido timestamptz, p_usuario uuid, p_organizacion uuid,
    p_rol text, p_accion text, p_entidad text, p_entidad_id text, p_detalle jsonb
) RETURNS bytea
    LANGUAGE sql STABLE SET search_path = pg_catalog, public, pg_temp
AS $$
    SELECT public.digest(
        coalesce(p_anterior, ''::bytea) || convert_to(
            concat_ws('|',
                'traza/auditoria/v1',
                p_id::text,
                to_char(p_ocurrido AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                coalesce(p_usuario::text, ''),
                coalesce(p_organizacion::text, ''),
                coalesce(p_rol, ''),
                p_accion,
                p_entidad,
                coalesce(p_entidad_id, ''),
                p_detalle::text),
            'UTF8'),
        'sha256')
$$;

CREATE OR REPLACE FUNCTION traza.encadenar_auditoria() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id   bigint;
    v_hash bytea;
BEGIN
    PERFORM pg_advisory_xact_lock(7203391);
    SELECT a.id, a.hash INTO v_id, v_hash FROM traza.auditoria a ORDER BY a.id DESC LIMIT 1;

    NEW.id              := coalesce(v_id, 0) + 1;
    NEW.hash_anterior   := v_hash;
    NEW.ocurrido_en     := clock_timestamp();
    NEW.usuario_id      := traza.claim_usuario();
    NEW.organizacion_id := traza.claim_organizacion();
    NEW.rol             := traza.claim_rol();
    NEW.hash := traza.hash_auditoria(
        NEW.hash_anterior, NEW.id, NEW.ocurrido_en, NEW.usuario_id, NEW.organizacion_id,
        NEW.rol, NEW.accion, NEW.entidad, NEW.entidad_id, NEW.detalle);
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.encadenar_auditoria() FROM PUBLIC;

CREATE TRIGGER trg_encadenar BEFORE INSERT ON traza.auditoria
    FOR EACH ROW EXECUTE FUNCTION traza.encadenar_auditoria();

-- Devuelve el número de la primera fila cuya cadena no cuadra, o NULL si está íntegra.
CREATE OR REPLACE FUNCTION traza.verificar_cadena_auditoria() RETURNS bigint
    LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    r        record;
    v_previo bigint := 0;
    v_hash   bytea  := NULL;
BEGIN
    FOR r IN SELECT * FROM traza.auditoria ORDER BY id LOOP
        IF r.id <> v_previo + 1 OR r.hash_anterior IS DISTINCT FROM v_hash THEN
            RETURN r.id;
        END IF;
        IF r.hash <> traza.hash_auditoria(
            r.hash_anterior, r.id, r.ocurrido_en, r.usuario_id, r.organizacion_id,
            r.rol, r.accion, r.entidad, r.entidad_id, r.detalle) THEN
            RETURN r.id;
        END IF;
        v_previo := r.id;
        v_hash   := r.hash;
    END LOOP;
    RETURN NULL;
END
$$;
REVOKE ALL ON FUNCTION traza.verificar_cadena_auditoria() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.verificar_cadena_auditoria() TO traza_aplicacion;

SELECT traza.proteger_tabla('traza.auditoria', 'solo_insercion');

-- Un administrador ve la auditoría de su organización. Cualquier sesión puede
-- registrar; el trigger fija quién es con los claims, no con lo que envíe.
CREATE POLICY auditoria_ver ON traza.auditoria FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.claim_rol() = 'admin');
CREATE POLICY auditoria_insertar ON traza.auditoria FOR INSERT TO traza_aplicacion
    WITH CHECK (true);
-- El dueño necesita leer toda la cadena para encadenar y verificar (FORCE RLS lo alcanza).
DO $$
BEGIN
    EXECUTE format(
        'CREATE POLICY auditoria_cadena_dueno ON traza.auditoria FOR SELECT TO %I USING (true)',
        current_user);
END
$$;
