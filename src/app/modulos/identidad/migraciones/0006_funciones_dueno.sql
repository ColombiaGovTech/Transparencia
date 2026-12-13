-- Las funciones SECURITY DEFINER de identidad pasan a ser propiedad de
-- traza_funciones (NOLOGIN, sin superusuario ni BYPASSRLS), como pide ADR 0002 y
-- la revisión del issue #38.
--
-- Las tablas internas siguen sin permisos para traza_aplicacion. traza_funciones
-- recibe solo lo que necesitan las funciones: leer y escribir cuentas, sesiones y
-- enlaces, y leer la membresía y la organización para resolver los claims. Las
-- políticas son para traza_funciones, no para la aplicación.
--
-- Si el rol compartido no existe (una base de pruebas creada a mano), la
-- migración no hace nada y las funciones conservan su dueño anterior.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        RETURN;
    END IF;

    EXECUTE 'GRANT USAGE, CREATE ON SCHEMA traza TO traza_funciones';
    EXECUTE 'GRANT SELECT, INSERT, UPDATE ON traza.cuenta_acceso TO traza_funciones';
    EXECUTE 'GRANT SELECT, INSERT, UPDATE ON traza.sesion_acceso TO traza_funciones';
    EXECUTE 'GRANT SELECT, INSERT, UPDATE ON traza.enlace_acceso TO traza_funciones';
    EXECUTE 'GRANT SELECT ON traza.usuario_organizacion TO traza_funciones';
    EXECUTE 'GRANT SELECT ON traza.organizacion TO traza_funciones';

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'traza' AND tablename = 'cuenta_acceso'
          AND policyname = 'cuenta_acceso_funciones'
    ) THEN
        EXECUTE 'CREATE POLICY cuenta_acceso_funciones ON traza.cuenta_acceso '
                'FOR ALL TO traza_funciones USING (true) WITH CHECK (true)';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'traza' AND tablename = 'sesion_acceso'
          AND policyname = 'sesion_acceso_funciones'
    ) THEN
        EXECUTE 'CREATE POLICY sesion_acceso_funciones ON traza.sesion_acceso '
                'FOR ALL TO traza_funciones USING (true) WITH CHECK (true)';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'traza' AND tablename = 'enlace_acceso'
          AND policyname = 'enlace_acceso_funciones'
    ) THEN
        EXECUTE 'CREATE POLICY enlace_acceso_funciones ON traza.enlace_acceso '
                'FOR ALL TO traza_funciones USING (true) WITH CHECK (true)';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'traza' AND tablename = 'usuario_organizacion'
          AND policyname = 'usuario_organizacion_funciones'
    ) THEN
        EXECUTE 'CREATE POLICY usuario_organizacion_funciones ON traza.usuario_organizacion '
                'FOR SELECT TO traza_funciones USING (true)';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'traza' AND tablename = 'organizacion'
          AND policyname = 'organizacion_funciones'
    ) THEN
        EXECUTE 'CREATE POLICY organizacion_funciones ON traza.organizacion '
                'FOR SELECT TO traza_funciones USING (true)';
    END IF;

    -- acceso_membresia es SECURITY INVOKER y la llaman las funciones del dueño.
    EXECUTE 'GRANT EXECUTE ON FUNCTION traza.acceso_membresia(uuid) TO traza_funciones';

    EXECUTE 'ALTER FUNCTION traza.acceso_buscar_cuenta(text, bytea[]) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_registrar_fallo(uuid, integer, interval) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_resolver_sesion(bytea) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_abrir_sesion(uuid, bytea, smallint, interval) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_cerrar_sesion(bytea, text) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_emitir_enlace(uuid, bytea, smallint, bytea, smallint, interval) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_consumir_enlace(bytea, bytea, smallint, interval) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_sesion_sin_clave(bytea) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.acceso_crear_clave(bytea, text) OWNER TO traza_funciones';
END
$$;
