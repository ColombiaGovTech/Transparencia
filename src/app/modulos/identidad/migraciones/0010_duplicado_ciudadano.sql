-- Duplicados en el registro ciudadano (issue del chat de Telegram).
--
-- Un comerciante que se registra por su cuenta queda en la organización ciudadana. Cuando
-- empieza una conversación nueva, su sesión tiene otro usuario y no puede ver el registro
-- anterior: la búsqueda por documento solo ve lo que la sesión puede ver. El índice único
-- por organización ya impide el duplicado, pero la conversación recibía un error en vez de
-- una respuesta clara.
--
-- Esta función comprueba el documento contra TODO el registro ciudadano, sin depender de los
-- claims, y devuelve solo un booleano: no revela nombre, teléfono ni la fila existente. Es
-- SECURITY DEFINER y su dueño es traza_funciones (NOLOGIN, sin superusuario ni BYPASSRLS),
-- como las demás funciones con permisos propios.
CREATE OR REPLACE FUNCTION traza.beneficiario_ciudadano_por_documento(p_seudonimos bytea[])
RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM traza.beneficiario b
        WHERE b.anulado_en IS NULL
          AND b.seudonimo_documento = ANY (p_seudonimos)
          AND b.organizacion_id = traza.organizacion_ciudadana()
    )
$$;

REVOKE ALL ON FUNCTION traza.beneficiario_ciudadano_por_documento(bytea[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.beneficiario_ciudadano_por_documento(bytea[]) TO traza_aplicacion;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        -- La función lee beneficiario y organizacion_ciudadana(); el dueño ya tiene lo suyo,
        -- pero se repite el permiso por si esta migración corre en una base parcial.
        EXECUTE 'GRANT SELECT ON traza.beneficiario TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.beneficiario_ciudadano_por_documento(bytea[]) OWNER TO traza_funciones';
    END IF;
END
$$;
