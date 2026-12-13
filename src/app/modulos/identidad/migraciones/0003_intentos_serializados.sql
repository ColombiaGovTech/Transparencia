-- Intentos de inicio de sesión serializados por cuenta (issue #12, revisión del PR #34).
--
-- acceso_buscar_cuenta leía la cuenta sin bloquearla: con 40 intentos simultáneos
-- sobre la misma cuenta se contaron 8 fallos antes del bloqueo, no 5, porque varios
-- leían "sin bloqueo" antes de que los otros registraran su fallo. Ahora la fila
-- queda bloqueada (FOR UPDATE) hasta que termina la transacción del intento: cada
-- intento ve el contador y el bloqueo que dejó el anterior. La API limita además
-- cuántas verificaciones corren a la vez (seguridad.acceso.verificaciones_simultaneas),
-- así que esperar este bloqueo no agota las conexiones.
CREATE OR REPLACE FUNCTION traza.acceso_buscar_cuenta(p_tipo text, p_indices bytea[])
RETURNS TABLE (cuenta_id uuid, usuario_id uuid, hash_clave text, bloqueada_hasta timestamptz)
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    RETURN QUERY
    SELECT c.id, c.usuario_id, c.hash_clave, c.bloqueada_hasta
    FROM traza.cuenta_acceso c
    WHERE c.tipo = p_tipo AND c.indice_ciego = ANY (p_indices) AND c.anulado_en IS NULL
    ORDER BY c.creado_en
    LIMIT 1
    FOR UPDATE;
END
$$;
REVOKE ALL ON FUNCTION traza.acceso_buscar_cuenta(text, bytea[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.acceso_buscar_cuenta(text, bytea[]) TO traza_aplicacion;
