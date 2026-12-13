-- Cuentas de acceso y sesiones (issue #12). Dueño: identidad.
--
-- Las dos tablas son internas: la aplicación no tiene ningún permiso sobre ellas
-- (proteger_tabla modo 'interna'). Las opera solo por las funciones de abajo, que
-- corren con los privilegios del dueño y hacen una sola cosa cada una. Así una
-- consulta de la aplicación nunca ve hashes de claves ni tokens de sesión.
--
-- Nada de esto guarda datos en claro:
--   * el teléfono o el correo es un índice ciego HMAC (llave `indice_ciego`);
--   * la clave es scrypt con sal y pimienta (llave `sesion`), verificada en la API;
--   * la sesión guarda el HMAC del token de la cookie (llave `sesion`), no el token.
-- Las llaves viven en la configuración, nunca en la base.

-- ---------------------------------------------------------------- cuenta_acceso
CREATE TABLE traza.cuenta_acceso (
    id                uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id        uuid        NOT NULL,
    tipo              text        NOT NULL CHECK (tipo IN ('telefono', 'correo')),
    indice_ciego      bytea       NOT NULL CHECK (octet_length(indice_ciego) = 32),
    version_indice    smallint    NOT NULL CHECK (version_indice >= 1),
    hash_clave        text        NOT NULL CHECK (hash_clave LIKE 'scrypt$v1$%'),
    intentos_fallidos integer     NOT NULL DEFAULT 0 CHECK (intentos_fallidos >= 0),
    bloqueada_hasta   timestamptz,
    creado_en         timestamptz NOT NULL DEFAULT now(),
    anulado_en        timestamptz,
    anulado_por       uuid,
    anulado_motivo    text,
    CONSTRAINT cuenta_acceso_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
-- Una cuenta vigente por usuario y por identificador; las anuladas quedan como rastro.
CREATE UNIQUE INDEX cuenta_acceso_usuario_vigente ON traza.cuenta_acceso (usuario_id)
    WHERE anulado_en IS NULL;
CREATE UNIQUE INDEX cuenta_acceso_indice_vigente ON traza.cuenta_acceso (tipo, indice_ciego)
    WHERE anulado_en IS NULL;
SELECT traza.proteger_tabla('traza.cuenta_acceso', 'interna');
-- Una cuenta anulada queda congelada, como cualquier registro anulado.
CREATE TRIGGER trg_anulados_inmutables BEFORE UPDATE ON traza.cuenta_acceso
    FOR EACH ROW EXECUTE FUNCTION traza.congelar_anulados();

-- ---------------------------------------------------------------- sesion_acceso
CREATE TABLE traza.sesion_acceso (
    id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    cuenta_id      uuid        NOT NULL REFERENCES traza.cuenta_acceso (id),
    token_hmac     bytea       NOT NULL UNIQUE CHECK (octet_length(token_hmac) = 32),
    version_llave  smallint    NOT NULL CHECK (version_llave >= 1),
    creado_en      timestamptz NOT NULL DEFAULT now(),
    vence_en       timestamptz NOT NULL,
    cerrada_en     timestamptz,
    cerrada_motivo text,
    CONSTRAINT sesion_acceso_vence_despues CHECK (vence_en > creado_en),
    CONSTRAINT sesion_acceso_cierre_completo CHECK ((cerrada_en IS NULL) = (cerrada_motivo IS NULL))
);
CREATE INDEX sesion_acceso_cuenta_idx ON traza.sesion_acceso (cuenta_id);
SELECT traza.proteger_tabla('traza.sesion_acceso', 'interna');

-- Una sesión cerrada no se reabre ni se edita.
CREATE OR REPLACE FUNCTION traza.congelar_sesiones_cerradas() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF OLD.cerrada_en IS NOT NULL THEN
        RAISE EXCEPTION 'La sesión está cerrada y no se modifica.' USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.congelar_sesiones_cerradas() FROM PUBLIC;
CREATE TRIGGER trg_sesiones_cerradas_inmutables BEFORE UPDATE ON traza.sesion_acceso
    FOR EACH ROW EXECUTE FUNCTION traza.congelar_sesiones_cerradas();

-- El dueño (quien migra) opera estas tablas desde las funciones de abajo. Como RLS
-- está forzado también lo alcanza: necesita sus políticas, igual que la auditoría.
-- Además lee la membresía y la organización para fijar los claims de la sesión.
DO $$
BEGIN
    EXECUTE format('CREATE POLICY cuenta_acceso_dueno ON traza.cuenta_acceso FOR ALL TO %I '
                   'USING (true) WITH CHECK (true)', current_user);
    EXECUTE format('CREATE POLICY sesion_acceso_dueno ON traza.sesion_acceso FOR ALL TO %I '
                   'USING (true) WITH CHECK (true)', current_user);
    EXECUTE format('CREATE POLICY usuario_organizacion_dueno_acceso ON traza.usuario_organizacion '
                   'FOR SELECT TO %I USING (true)', current_user);
    EXECUTE format('CREATE POLICY organizacion_dueno_acceso ON traza.organizacion '
                   'FOR SELECT TO %I USING (true)', current_user);
END
$$;

-- ------------------------------------------------------------------- funciones
-- Membresía que da los claims: exactamente una activa, en una organización vigente.
-- Si un usuario tuviera dos, no se adivina cuál: no hay sesión.
CREATE OR REPLACE FUNCTION traza.acceso_membresia(p_usuario uuid)
RETURNS TABLE (organizacion_id uuid, rol text, nombre_visible text)
    LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$
    SELECT m.organizacion_id, m.rol, m.nombre_visible
    FROM traza.usuario_organizacion m
    JOIN traza.organizacion o ON o.id = m.organizacion_id AND o.anulado_en IS NULL
    WHERE m.usuario_id = p_usuario AND m.anulado_en IS NULL
      AND (SELECT count(*) FROM traza.usuario_organizacion x
           WHERE x.usuario_id = p_usuario AND x.anulado_en IS NULL) = 1
$$;
REVOKE ALL ON FUNCTION traza.acceso_membresia(uuid) FROM PUBLIC;

CREATE OR REPLACE FUNCTION traza.acceso_buscar_cuenta(p_tipo text, p_indices bytea[])
RETURNS TABLE (cuenta_id uuid, usuario_id uuid, hash_clave text, bloqueada_hasta timestamptz)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT c.id, c.usuario_id, c.hash_clave, c.bloqueada_hasta
    FROM traza.cuenta_acceso c
    WHERE c.tipo = p_tipo AND c.indice_ciego = ANY (p_indices) AND c.anulado_en IS NULL
    ORDER BY c.creado_en
    LIMIT 1
$$;

-- Cinco fallos seguidos (o los que diga la configuración) bloquean la cuenta; el
-- contador vuelve a cero y el bloqueo dura lo indicado. Mientras dura, la API no
-- llama esta función: los intentos se rechazan sin alargar el bloqueo.
CREATE OR REPLACE FUNCTION traza.acceso_registrar_fallo(p_cuenta uuid, p_maximo integer, p_bloqueo interval)
RETURNS timestamptz
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_hasta timestamptz;
BEGIN
    IF p_maximo < 1 OR p_bloqueo <= interval '0' OR p_bloqueo > interval '1 day' THEN
        RAISE EXCEPTION 'Parámetros de bloqueo fuera de rango.' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    UPDATE traza.cuenta_acceso c
       SET intentos_fallidos = CASE WHEN c.intentos_fallidos + 1 >= p_maximo THEN 0 ELSE c.intentos_fallidos + 1 END,
           bloqueada_hasta   = CASE WHEN c.intentos_fallidos + 1 >= p_maximo THEN now() + p_bloqueo ELSE c.bloqueada_hasta END
     WHERE c.id = p_cuenta AND c.anulado_en IS NULL
    RETURNING CASE WHEN c.intentos_fallidos = 0 THEN c.bloqueada_hasta END INTO v_hasta;
    RETURN v_hasta;
END
$$;

-- Claims vigentes de una sesión por el HMAC de su token. Se recalculan en cada
-- petición: una cuenta, membresía u organización anulada pierde acceso de inmediato.
CREATE OR REPLACE FUNCTION traza.acceso_resolver_sesion(p_token bytea)
RETURNS TABLE (sesion_id uuid, cuenta_id uuid, usuario_id uuid, organizacion_id uuid, rol text,
               nombre_visible text, vence_en timestamptz)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT s.id, c.id, c.usuario_id, m.organizacion_id, m.rol, m.nombre_visible, s.vence_en
    FROM traza.sesion_acceso s
    JOIN traza.cuenta_acceso c ON c.id = s.cuenta_id AND c.anulado_en IS NULL
    CROSS JOIN LATERAL traza.acceso_membresia(c.usuario_id) m
    WHERE s.token_hmac = p_token AND s.cerrada_en IS NULL AND s.vence_en > now()
$$;

CREATE OR REPLACE FUNCTION traza.acceso_abrir_sesion(
    p_cuenta uuid, p_token bytea, p_version smallint, p_duracion interval
)
RETURNS TABLE (sesion_id uuid, cuenta_id uuid, usuario_id uuid, organizacion_id uuid, rol text,
               nombre_visible text, vence_en timestamptz)
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_usuario uuid;
BEGIN
    IF p_duracion <= interval '0' OR p_duracion > interval '30 days' THEN
        RAISE EXCEPTION 'Duración de sesión fuera de rango.' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    -- La cuenta debe seguir vigente y sin bloqueo; el éxito reinicia el contador.
    UPDATE traza.cuenta_acceso c SET intentos_fallidos = 0
     WHERE c.id = p_cuenta AND c.anulado_en IS NULL
       AND (c.bloqueada_hasta IS NULL OR c.bloqueada_hasta <= now())
    RETURNING c.usuario_id INTO v_usuario;
    IF v_usuario IS NULL OR NOT EXISTS (SELECT 1 FROM traza.acceso_membresia(v_usuario)) THEN
        RETURN;
    END IF;
    INSERT INTO traza.sesion_acceso (cuenta_id, token_hmac, version_llave, vence_en)
    VALUES (p_cuenta, p_token, p_version, now() + p_duracion);
    RETURN QUERY SELECT * FROM traza.acceso_resolver_sesion(p_token);
END
$$;

CREATE OR REPLACE FUNCTION traza.acceso_cerrar_sesion(p_token bytea, p_motivo text)
RETURNS uuid
    LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    UPDATE traza.sesion_acceso s SET cerrada_en = now(), cerrada_motivo = p_motivo
     WHERE s.token_hmac = p_token AND s.cerrada_en IS NULL
    RETURNING s.id
$$;

REVOKE ALL ON FUNCTION traza.acceso_buscar_cuenta(text, bytea[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.acceso_registrar_fallo(uuid, integer, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.acceso_resolver_sesion(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.acceso_abrir_sesion(uuid, bytea, smallint, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.acceso_cerrar_sesion(bytea, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.acceso_buscar_cuenta(text, bytea[]) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.acceso_registrar_fallo(uuid, integer, interval) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.acceso_resolver_sesion(bytea) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.acceso_abrir_sesion(uuid, bytea, smallint, interval) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.acceso_cerrar_sesion(bytea, text) TO traza_aplicacion;
