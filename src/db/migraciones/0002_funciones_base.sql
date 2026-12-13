-- Funciones comunes: claims de la sesión, barreras contra el borrado y
-- traza.proteger_tabla(), que deja cada tabla con RLS forzado, sin borrado y con
-- los permisos mínimos para la aplicación.

-- Claims: tres valores locales a la transacción que fija nucleo/db.py.
CREATE OR REPLACE FUNCTION traza.claim_usuario() RETURNS uuid
    LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$ SELECT nullif(current_setting('traza.usuario_id', true), '')::uuid $$;

CREATE OR REPLACE FUNCTION traza.claim_organizacion() RETURNS uuid
    LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$ SELECT nullif(current_setting('traza.organizacion_id', true), '')::uuid $$;

CREATE OR REPLACE FUNCTION traza.claim_rol() RETURNS text
    LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$ SELECT nullif(current_setting('traza.rol', true), '') $$;

-- Operan el padrón de su organización: entidad y administrador.
CREATE OR REPLACE FUNCTION traza.es_de_entidad() RETURNS boolean
    LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$
    SELECT traza.claim_rol() IN ('entidad', 'admin') AND traza.claim_organizacion() IS NOT NULL
$$;

CREATE OR REPLACE FUNCTION traza.bloquear_actualizacion() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    RAISE EXCEPTION 'La tabla %.% solo admite inserciones.', TG_TABLE_SCHEMA, TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END
$$;

-- Un registro anulado queda congelado: la anulación no se revierte ni se edita.
CREATE OR REPLACE FUNCTION traza.congelar_anulados() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF OLD.anulado_en IS NOT NULL THEN
        RAISE EXCEPTION 'El registro está anulado y no se modifica (%.%).', TG_TABLE_SCHEMA, TG_TABLE_NAME
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

-- traza:anti-borrado:inicio
-- Esta región es la única donde una migración puede nombrar el borrado: define las
-- barreras que lo impiden. La prueba de migraciones la reconoce por estos marcadores.

CREATE OR REPLACE FUNCTION traza.bloquear_borrado() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    RAISE EXCEPTION 'Nada se borra en TRAZA: anule el registro con fecha, autor y motivo (%.%, %).',
        TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END
$$;

-- Deja una tabla protegida. Modos:
--   normal          SELECT, INSERT y UPDATE para la aplicación; anulados congelados.
--   solo_insercion  SELECT e INSERT; un UPDATE se rechaza con un trigger.
--   interna         ningún permiso para la aplicación (tablas de control).
-- Siempre: RLS habilitado y forzado, sin permisos para PUBLIC ni para el rol
-- público, y triggers que bloquean DELETE y TRUNCATE incluso al dueño.
CREATE OR REPLACE FUNCTION traza.proteger_tabla(p_tabla regclass, p_modo text DEFAULT 'normal')
RETURNS void
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_ref text;
BEGIN
    IF p_modo NOT IN ('normal', 'solo_insercion', 'interna') THEN
        RAISE EXCEPTION 'Modo de protección desconocido: %', p_modo;
    END IF;

    SELECT format('%I.%I', n.nspname, c.relname) INTO v_ref
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.oid = p_tabla;

    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', v_ref);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', v_ref);
    EXECUTE format('REVOKE ALL ON TABLE %s FROM PUBLIC, traza_aplicacion, traza_publico', v_ref);

    EXECUTE format(
        'CREATE OR REPLACE TRIGGER trg_no_delete BEFORE DELETE ON %s '
        'FOR EACH ROW EXECUTE FUNCTION traza.bloquear_borrado()', v_ref);
    EXECUTE format(
        'CREATE OR REPLACE TRIGGER trg_no_truncate BEFORE TRUNCATE ON %s '
        'FOR EACH STATEMENT EXECUTE FUNCTION traza.bloquear_borrado()', v_ref);

    IF p_modo = 'solo_insercion' THEN
        EXECUTE format(
            'CREATE OR REPLACE TRIGGER trg_no_update BEFORE UPDATE ON %s '
            'FOR EACH ROW EXECUTE FUNCTION traza.bloquear_actualizacion()', v_ref);
        EXECUTE format('GRANT SELECT, INSERT ON TABLE %s TO traza_aplicacion', v_ref);
    ELSIF p_modo = 'normal' THEN
        EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE %s TO traza_aplicacion', v_ref);
        IF EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = p_tabla AND attname = 'anulado_en' AND NOT attisdropped
        ) THEN
            EXECUTE format(
                'CREATE OR REPLACE TRIGGER trg_anulados_inmutables BEFORE UPDATE ON %s '
                'FOR EACH ROW EXECUTE FUNCTION traza.congelar_anulados()', v_ref);
        END IF;
    END IF;
END
$$;

-- traza:anti-borrado:fin

REVOKE ALL ON FUNCTION traza.proteger_tabla(regclass, text) FROM PUBLIC;

-- La tabla de control del migrador queda protegida como las demás. El dueño (quien
-- migra) conserva acceso por una política propia, porque FORCE RLS lo alcanza.
SELECT traza.proteger_tabla('traza.migracion_aplicada', 'interna');

DO $$
BEGIN
    EXECUTE format(
        'CREATE POLICY migracion_dueno ON traza.migracion_aplicada FOR ALL TO %I '
        'USING (true) WITH CHECK (true)', current_user);
END
$$;
