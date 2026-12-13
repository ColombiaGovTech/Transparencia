-- Rol `consulta` de solo lectura dentro de una entidad (issue #12, CA-27).
--
-- Decisión de producto del 2026-12-12 (comentario en #12): una entidad tiene tres
-- roles. `admin` crea usuarios, entregadores y concesiones; `entidad` es el operador
-- (importa, resuelve coincidencias, crea jornadas y asigna entregadores); `consulta`
-- solo lee lo que su organización puede ver. El veedor entra con `consulta`.
--
-- Cómo se hace cumplir, sin reescribir las políticas de cada módulo:
--   * traza.es_de_entidad() ahora incluye `consulta`: todas las políticas de lectura
--     que ya la usan le dejan ver lo de su organización.
--   * Una política RESTRICTIVA en toda tabla de modo normal le niega INSERT y UPDATE.
--     Las restrictivas se suman con AND a las permisivas: aunque una política del
--     módulo diga es_de_entidad(), `consulta` no escribe. proteger_tabla() la pone en
--     cada tabla nueva, así que las tablas que vengan (coincidencias, puntajes)
--     nacen con ella.
--   * traza.opera_su_organizacion() es la condición para autorizar ACCIONES fuera de
--     una tabla (funciones del dueño): solo `entidad` y `admin`. Una función que
--     autorice con es_de_entidad() dejaría pasar a `consulta`.
-- La auditoría (solo inserción) no lleva la restrictiva: la lectura de datos
-- personales de un usuario de consulta también se registra (CA-14).

ALTER TABLE traza.usuario_organizacion
    DROP CONSTRAINT usuario_organizacion_rol_check,
    ADD CONSTRAINT usuario_organizacion_rol_check
        CHECK (rol IN ('entidad', 'entregador', 'comerciante', 'admin', 'consulta'));

-- Leen lo de su organización: operador, administrador y consulta.
CREATE OR REPLACE FUNCTION traza.es_de_entidad() RETURNS boolean
    LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$
    SELECT traza.claim_rol() IN ('entidad', 'admin', 'consulta') AND traza.claim_organizacion() IS NOT NULL
$$;

-- Operan el padrón de su organización: operador y administrador. Para autorizar acciones.
CREATE OR REPLACE FUNCTION traza.opera_su_organizacion() RETURNS boolean
    LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$
    SELECT traza.claim_rol() IN ('entidad', 'admin') AND traza.claim_organizacion() IS NOT NULL
$$;

-- traza:anti-borrado:inicio
-- proteger_tabla() se redefine igual que en 0002 y además pone la restrictiva de
-- solo lectura para `consulta` en las tablas de modo normal.

CREATE OR REPLACE FUNCTION traza.consulta_solo_lee(p_tabla regclass) RETURNS void
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_ref text;
    v_nombre text;
BEGIN
    SELECT format('%I.%I', n.nspname, c.relname), c.relname INTO v_ref, v_nombre
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.oid = p_tabla;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'traza' AND tablename = v_nombre
                   AND policyname = 'consulta_no_inserta') THEN
        EXECUTE format(
            'CREATE POLICY consulta_no_inserta ON %s AS RESTRICTIVE FOR INSERT TO traza_aplicacion '
            'WITH CHECK (traza.claim_rol() IS DISTINCT FROM ''consulta'')', v_ref);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'traza' AND tablename = v_nombre
                   AND policyname = 'consulta_no_actualiza') THEN
        EXECUTE format(
            'CREATE POLICY consulta_no_actualiza ON %s AS RESTRICTIVE FOR UPDATE TO traza_aplicacion '
            'USING (traza.claim_rol() IS DISTINCT FROM ''consulta'') '
            'WITH CHECK (traza.claim_rol() IS DISTINCT FROM ''consulta'')', v_ref);
    END IF;
END
$$;
REVOKE ALL ON FUNCTION traza.consulta_solo_lee(regclass) FROM PUBLIC;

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
        PERFORM traza.consulta_solo_lee(p_tabla);
    END IF;
END
$$;

-- traza:anti-borrado:fin

REVOKE ALL ON FUNCTION traza.proteger_tabla(regclass, text) FROM PUBLIC;

-- Las tablas de modo normal que ya existen (en una base nueva, solo las del núcleo:
-- las de los módulos se crean después y la reciben de proteger_tabla).
DO $$
DECLARE
    v_tabla regclass;
BEGIN
    FOR v_tabla IN
        SELECT c.oid::regclass
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'traza' AND c.relkind = 'r'
          AND has_table_privilege('traza_aplicacion', c.oid, 'UPDATE')
    LOOP
        PERFORM traza.consulta_solo_lee(v_tabla);
    END LOOP;
END
$$;
