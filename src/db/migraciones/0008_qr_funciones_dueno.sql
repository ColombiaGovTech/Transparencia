-- Las dos funciones con privilegios del QR (núcleo 0006) pasan a ser propiedad de
-- traza_funciones, como las demás (ADR 0002; núcleo 0007, issue #38). El 0007 cambia de
-- dueño una lista fija de funciones escrita antes de que existiera el QR.
--
-- traza_funciones recibe solo lo que esas funciones necesitan:
--   resolver_qr                 lee identificador_qr y toma_registro.
--   anular_qr_del_beneficiario  lee y anula identificador_qr, y deja la anulación en la
--                               auditoría.
-- toma_registro ya la lee desde el 0007. Si el rol no existe (una base de pruebas creada a
-- mano), la migración no hace nada y las funciones conservan su dueño.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        RETURN;
    END IF;

    EXECUTE 'GRANT SELECT, UPDATE ON traza.identificador_qr TO traza_funciones';
    EXECUTE 'GRANT INSERT ON traza.auditoria TO traza_funciones';

    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'traza'
                   AND tablename = 'identificador_qr' AND policyname = 'identificador_qr_funciones_ver') THEN
        EXECUTE 'CREATE POLICY identificador_qr_funciones_ver ON traza.identificador_qr '
                'FOR SELECT TO traza_funciones USING (true)';
    END IF;
    -- Solo para anular: la fila sigue siendo la misma (el disparador solo-anula lo exige).
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'traza'
                   AND tablename = 'identificador_qr' AND policyname = 'identificador_qr_funciones_anular') THEN
        EXECUTE 'CREATE POLICY identificador_qr_funciones_anular ON traza.identificador_qr '
                'FOR UPDATE TO traza_funciones USING (anulado_en IS NULL) WITH CHECK (anulado_en IS NOT NULL)';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'traza'
                   AND tablename = 'auditoria' AND policyname = 'auditoria_funciones_insertar') THEN
        EXECUTE 'CREATE POLICY auditoria_funciones_insertar ON traza.auditoria '
                'FOR INSERT TO traza_funciones WITH CHECK (true)';
    END IF;

    EXECUTE 'ALTER FUNCTION traza.resolver_qr(bytea[]) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.anular_qr_del_beneficiario() OWNER TO traza_funciones';
END
$$;
