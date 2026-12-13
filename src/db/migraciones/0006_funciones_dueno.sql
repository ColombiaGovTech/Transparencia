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

        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'traza' AND tablename = 'auditoria'
              AND policyname = 'auditoria_lee_funciones'
        ) THEN
            EXECUTE 'CREATE POLICY auditoria_lee_funciones ON traza.auditoria '
                    'FOR SELECT TO traza_funciones USING (true)';
        END IF;

        EXECUTE 'ALTER FUNCTION traza.encadenar_auditoria() OWNER TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.verificar_cadena_auditoria() OWNER TO traza_funciones';
    END IF;
END
$$;
