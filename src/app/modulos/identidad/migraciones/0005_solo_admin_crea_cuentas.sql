-- Solo el administrador crea y anula entregadores (issue #12, CA-27). Dueño: identidad.
--
-- Los usuarios de organización ya eran solo del administrador (núcleo 0003). Con el
-- rol `consulta` (núcleo 0004), es_de_entidad() incluye a quien solo lee, así que
-- toda autorización de una acción usa opera_su_organizacion() o el rol explícito.

ALTER POLICY entregador_insertar ON traza.entregador
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.claim_rol() = 'admin');
ALTER POLICY entregador_actualizar ON traza.entregador
    USING (organizacion_id = traza.claim_organizacion() AND traza.claim_rol() = 'admin')
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.claim_rol() = 'admin');

-- El enlace de acceso lo emite quien opera la organización (admin u operador), no `consulta`.
-- Igual a la versión de 0004 salvo esa condición.
CREATE OR REPLACE FUNCTION traza.acceso_emitir_enlace(
    p_usuario uuid, p_indice bytea, p_version_indice smallint,
    p_token bytea, p_version_llave smallint, p_duracion interval
)
RETURNS TABLE (enlace_id uuid, vence_en timestamptz)
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_org uuid := traza.claim_organizacion();
    v_autor uuid := traza.claim_usuario();
BEGIN
    IF p_duracion <= interval '0' OR p_duracion > interval '7 days' THEN
        RAISE EXCEPTION 'Vigencia del enlace fuera de rango.' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    IF NOT traza.opera_su_organizacion() OR v_autor IS NULL THEN
        RETURN;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('traza.enlace:' || p_usuario::text, 0));
    IF NOT EXISTS (SELECT 1 FROM traza.acceso_membresia(p_usuario) m
                   WHERE m.rol = 'comerciante' AND m.organizacion_id = v_org) THEN
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM traza.cuenta_acceso c
               WHERE c.usuario_id = p_usuario AND c.anulado_en IS NULL AND c.hash_clave IS NOT NULL) THEN
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM traza.cuenta_acceso c
               WHERE c.tipo = 'telefono' AND c.indice_ciego = p_indice AND c.anulado_en IS NULL
                 AND c.usuario_id <> p_usuario) THEN
        RETURN;
    END IF;
    UPDATE traza.enlace_acceso e
       SET anulado_en = now(), anulado_por = v_autor, anulado_motivo = 'reemplazado por un enlace nuevo'
     WHERE e.usuario_id = p_usuario AND e.usado_en IS NULL AND e.anulado_en IS NULL;
    RETURN QUERY
    INSERT INTO traza.enlace_acceso AS e (usuario_id, organizacion_id, indice_ciego, version_indice,
                                          token_hmac, version_llave, creado_por, vence_en)
    VALUES (p_usuario, v_org, p_indice, p_version_indice, p_token, p_version_llave, v_autor, now() + p_duracion)
    RETURNING e.id, e.vence_en;
END
$$;
REVOKE ALL ON FUNCTION traza.acceso_emitir_enlace(uuid, bytea, smallint, bytea, smallint, interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.acceso_emitir_enlace(uuid, bytea, smallint, bytea, smallint, interval) TO traza_aplicacion;
