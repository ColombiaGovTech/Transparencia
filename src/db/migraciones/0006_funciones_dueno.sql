-- Las funciones SECURITY DEFINER de auditoría pasan a ser propiedad de
-- traza_funciones (NOLOGIN, sin superusuario ni BYPASSRLS), como pide ADR 0002.
-- El rol de migraciones conserva la propiedad de las tablas; solo cambia el
-- dueño de las funciones que corren con privilegios elevados.
--
-- En CI y desarrollo local el rol compartido se crea antes de migrar
-- (deploy/postgres/roles.sql). Si no existe, la migración no hace nada para no
-- romper una base de pruebas creada a mano.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        EXECUTE 'GRANT USAGE, CREATE ON SCHEMA traza TO traza_funciones';
        EXECUTE 'GRANT SELECT ON traza.auditoria TO traza_funciones';

        -- Funciones del registro ciudadano (núcleo 0005): leen organización,
        -- beneficiario y tomas; acceso_tomar_membresia mueve la membresía.
        EXECUTE 'GRANT SELECT ON traza.organizacion TO traza_funciones';
        EXECUTE 'GRANT SELECT ON traza.beneficiario TO traza_funciones';
        EXECUTE 'GRANT SELECT ON traza.toma_registro TO traza_funciones';
        EXECUTE 'GRANT SELECT, INSERT, UPDATE ON traza.usuario_organizacion TO traza_funciones';

        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'traza' AND tablename = 'auditoria'
              AND policyname = 'auditoria_lee_funciones'
        ) THEN
            EXECUTE 'CREATE POLICY auditoria_lee_funciones ON traza.auditoria '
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
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'traza' AND tablename = 'beneficiario'
              AND policyname = 'beneficiario_funciones'
        ) THEN
            EXECUTE 'CREATE POLICY beneficiario_funciones ON traza.beneficiario '
                    'FOR SELECT TO traza_funciones USING (true)';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'traza' AND tablename = 'toma_registro'
              AND policyname = 'toma_registro_funciones'
        ) THEN
            EXECUTE 'CREATE POLICY toma_registro_funciones ON traza.toma_registro '
                    'FOR SELECT TO traza_funciones USING (true)';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'traza' AND tablename = 'usuario_organizacion'
              AND policyname = 'usuario_organizacion_funciones'
        ) THEN
            EXECUTE 'CREATE POLICY usuario_organizacion_funciones ON traza.usuario_organizacion '
                    'FOR ALL TO traza_funciones USING (true) WITH CHECK (true)';
        END IF;

        EXECUTE 'ALTER FUNCTION traza.encadenar_auditoria() OWNER TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.verificar_cadena_auditoria() OWNER TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.es_registro_ciudadano(uuid) OWNER TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.organizacion_ciudadana() OWNER TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.es_beneficiario_ciudadano(uuid) OWNER TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.acceso_tomar_membresia(uuid) OWNER TO traza_funciones';
    END IF;
END
$$;
