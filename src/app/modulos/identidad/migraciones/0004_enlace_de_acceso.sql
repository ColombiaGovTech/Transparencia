-- Enlace de acceso de un solo uso para el comerciante que se registra por WhatsApp
-- (issue #12, CA-25 y CL-9). Dueño: identidad.
--
-- El canal conversacional, con la sesión de la organización, pide un enlace para un
-- comerciante que ya tiene su membresía. El enlace vale 24 horas (configurable) y
-- una sola vez. Se consume con POST, nunca con GET: la vista previa de WhatsApp
-- abre los enlaces que recibe y no debe gastarlo. Al consumirlo se crea la cuenta
-- del comerciante SIN clave y se abre su sesión; luego la persona crea su clave de
-- seis dígitos desde esa sesión.
--
-- Como las cuentas y las sesiones, el enlace es interno: la aplicación no tiene
-- permisos sobre la tabla y la opera solo con las funciones de abajo. La base guarda
-- el HMAC del enlace (llave `sesion`), nunca el enlace.

-- -------------------------------------------------- cuenta sin clave (todavía)
-- Una cuenta creada por un enlace no tiene clave hasta que la persona la crea. Sin
-- clave no se puede iniciar sesión con teléfono y clave. Una clave puesta no vuelve
-- a quedar vacía.
ALTER TABLE traza.cuenta_acceso ALTER COLUMN hash_clave DROP NOT NULL;

CREATE OR REPLACE FUNCTION traza.clave_no_se_quita() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF OLD.hash_clave IS NOT NULL AND NEW.hash_clave IS NULL THEN
        RAISE EXCEPTION 'La clave de una cuenta no se quita.' USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.clave_no_se_quita() FROM PUBLIC;
CREATE TRIGGER trg_clave_no_se_quita BEFORE UPDATE ON traza.cuenta_acceso
    FOR EACH ROW EXECUTE FUNCTION traza.clave_no_se_quita();

-- -------------------------------------------------------------- enlace_acceso
CREATE TABLE traza.enlace_acceso (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id      uuid        NOT NULL,
    organizacion_id uuid        NOT NULL,
    tipo            text        NOT NULL DEFAULT 'telefono' CHECK (tipo = 'telefono'),
    indice_ciego    bytea       NOT NULL CHECK (octet_length(indice_ciego) = 32),
    version_indice  smallint    NOT NULL CHECK (version_indice >= 1),
    token_hmac      bytea       NOT NULL UNIQUE CHECK (octet_length(token_hmac) = 32),
    version_llave   smallint    NOT NULL CHECK (version_llave >= 1),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    creado_por      uuid        NOT NULL,
    vence_en        timestamptz NOT NULL,
    usado_en        timestamptz,
    sesion_id       uuid        REFERENCES traza.sesion_acceso (id),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT enlace_acceso_vence_despues CHECK (vence_en > creado_en),
    CONSTRAINT enlace_acceso_uso_completo CHECK ((usado_en IS NULL) = (sesion_id IS NULL)),
    CONSTRAINT enlace_acceso_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL)),
    CONSTRAINT enlace_acceso_usado_o_anulado CHECK (usado_en IS NULL OR anulado_en IS NULL)
);
CREATE INDEX enlace_acceso_usuario_idx ON traza.enlace_acceso (usuario_id);
-- Un solo enlace pendiente por persona: emitir uno nuevo anula el anterior, y dos
-- emisiones simultáneas no pueden dejar vivos dos (revisión de seguridad del PR).
CREATE UNIQUE INDEX enlace_acceso_un_pendiente ON traza.enlace_acceso (usuario_id)
    WHERE usado_en IS NULL AND anulado_en IS NULL;
SELECT traza.proteger_tabla('traza.enlace_acceso', 'interna');
CREATE TRIGGER trg_anulados_inmutables BEFORE UPDATE ON traza.enlace_acceso
    FOR EACH ROW EXECUTE FUNCTION traza.congelar_anulados();

-- Un enlace usado queda congelado: no se reusa ni se edita.
CREATE OR REPLACE FUNCTION traza.congelar_enlaces_usados() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF OLD.usado_en IS NOT NULL THEN
        RAISE EXCEPTION 'El enlace ya se usó y no se modifica.' USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.congelar_enlaces_usados() FROM PUBLIC;
CREATE TRIGGER trg_enlaces_usados_inmutables BEFORE UPDATE ON traza.enlace_acceso
    FOR EACH ROW EXECUTE FUNCTION traza.congelar_enlaces_usados();

DO $$
BEGIN
    EXECUTE format('CREATE POLICY enlace_acceso_dueno ON traza.enlace_acceso FOR ALL TO %I '
                   'USING (true) WITH CHECK (true)', current_user);
END
$$;

-- ------------------------------------------------------------------- funciones
-- Emite un enlace. Solo un administrador u operador de la organización del
-- comerciante, y solo para una membresía vigente de comerciante cuya cuenta no
-- tenga clave todavía. Un enlace nuevo anula los anteriores sin usar del mismo
-- comerciante. Devuelve cero filas si algo de esto no se cumple. El índice ciego
-- lo calcula la API a partir del teléfono que quedó cifrado en el registro del
-- beneficiario, no de uno que escoja quien emite (la base no tiene la llave).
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
    IF NOT traza.es_de_entidad() OR v_autor IS NULL THEN
        RETURN;
    END IF;
    -- Emisiones del mismo comerciante, una tras otra.
    PERFORM pg_advisory_xact_lock(hashtextextended('traza.enlace:' || p_usuario::text, 0));
    IF NOT EXISTS (SELECT 1 FROM traza.acceso_membresia(p_usuario) m
                   WHERE m.rol = 'comerciante' AND m.organizacion_id = v_org) THEN
        RETURN;
    END IF;
    -- Ya tiene clave: el enlace no sirve para cambiarla (la recuperación está fuera del MVP).
    IF EXISTS (SELECT 1 FROM traza.cuenta_acceso c
               WHERE c.usuario_id = p_usuario AND c.anulado_en IS NULL AND c.hash_clave IS NOT NULL) THEN
        RETURN;
    END IF;
    -- El teléfono ya es la cuenta vigente de otra persona.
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

-- Consume el enlace: lo marca usado, crea la cuenta sin clave si no existe y abre la
-- sesión. La fila del enlace queda bloqueada (FOR UPDATE) hasta el final: dos usos
-- simultáneos no pueden abrir dos sesiones. Cero filas si el enlace no existe, ya se
-- usó, se anuló, venció, la cuenta ya tiene clave o la membresía ya no está vigente.
CREATE OR REPLACE FUNCTION traza.acceso_consumir_enlace(
    p_token bytea, p_token_sesion bytea, p_version smallint, p_duracion interval
)
RETURNS TABLE (sesion_id uuid, cuenta_id uuid, usuario_id uuid, organizacion_id uuid, rol text,
               nombre_visible text, vence_en timestamptz)
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_enlace traza.enlace_acceso%ROWTYPE;
    v_cuenta uuid;
    v_sesion record;
BEGIN
    SELECT * INTO v_enlace FROM traza.enlace_acceso e WHERE e.token_hmac = p_token FOR UPDATE;
    IF NOT FOUND OR v_enlace.usado_en IS NOT NULL OR v_enlace.anulado_en IS NOT NULL
       OR v_enlace.vence_en <= now() THEN
        RETURN;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('traza.enlace:' || v_enlace.usuario_id::text, 0));
    -- La persona sigue siendo comerciante de la organización que emitió el enlace.
    IF NOT EXISTS (SELECT 1 FROM traza.acceso_membresia(v_enlace.usuario_id) m
                   WHERE m.rol = 'comerciante' AND m.organizacion_id = v_enlace.organizacion_id) THEN
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM traza.cuenta_acceso c
               WHERE c.usuario_id = v_enlace.usuario_id AND c.anulado_en IS NULL AND c.hash_clave IS NOT NULL) THEN
        RETURN;
    END IF;
    SELECT c.id INTO v_cuenta FROM traza.cuenta_acceso c
     WHERE c.usuario_id = v_enlace.usuario_id AND c.anulado_en IS NULL;
    IF v_cuenta IS NULL THEN
        IF EXISTS (SELECT 1 FROM traza.cuenta_acceso c
                   WHERE c.tipo = 'telefono' AND c.indice_ciego = v_enlace.indice_ciego AND c.anulado_en IS NULL) THEN
            RETURN;
        END IF;
        INSERT INTO traza.cuenta_acceso (usuario_id, tipo, indice_ciego, version_indice, hash_clave)
        VALUES (v_enlace.usuario_id, 'telefono', v_enlace.indice_ciego, v_enlace.version_indice, NULL)
        RETURNING id INTO v_cuenta;
    END IF;
    SELECT * INTO v_sesion FROM traza.acceso_abrir_sesion(v_cuenta, p_token_sesion, p_version, p_duracion);
    IF NOT FOUND THEN
        RETURN;
    END IF;
    UPDATE traza.enlace_acceso e SET usado_en = now(), sesion_id = v_sesion.sesion_id WHERE e.id = v_enlace.id;
    RETURN QUERY SELECT * FROM traza.acceso_resolver_sesion(p_token_sesion);
END
$$;

-- ¿La cuenta de esta sesión todavía no tiene clave?
CREATE OR REPLACE FUNCTION traza.acceso_sesion_sin_clave(p_token_sesion bytea)
RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT EXISTS (
        SELECT 1 FROM traza.sesion_acceso s
        JOIN traza.cuenta_acceso c ON c.id = s.cuenta_id AND c.anulado_en IS NULL
        WHERE s.token_hmac = p_token_sesion AND s.cerrada_en IS NULL AND s.vence_en > now()
          AND c.hash_clave IS NULL)
$$;

-- Pone la clave de la cuenta de esta sesión, solo si es de teléfono y no tenía. El
-- hash lo calcula la API (scrypt con pimienta). Devuelve la cuenta o NULL.
CREATE OR REPLACE FUNCTION traza.acceso_crear_clave(p_token_sesion bytea, p_hash text)
RETURNS uuid
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_cuenta uuid;
BEGIN
    IF p_hash IS NULL OR p_hash NOT LIKE 'scrypt$v1$%' THEN
        RAISE EXCEPTION 'Hash de clave con formato inesperado.' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    UPDATE traza.cuenta_acceso c SET hash_clave = p_hash
      FROM traza.sesion_acceso s
     WHERE s.token_hmac = p_token_sesion AND s.cerrada_en IS NULL AND s.vence_en > now()
       AND c.id = s.cuenta_id AND c.anulado_en IS NULL AND c.tipo = 'telefono' AND c.hash_clave IS NULL
    RETURNING c.id INTO v_cuenta;
    RETURN v_cuenta;
END
$$;

REVOKE ALL ON FUNCTION traza.acceso_emitir_enlace(uuid, bytea, smallint, bytea, smallint, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.acceso_consumir_enlace(bytea, bytea, smallint, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.acceso_sesion_sin_clave(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.acceso_crear_clave(bytea, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.acceso_emitir_enlace(uuid, bytea, smallint, bytea, smallint, interval) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.acceso_consumir_enlace(bytea, bytea, smallint, interval) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.acceso_sesion_sin_clave(bytea) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.acceso_crear_clave(bytea, text) TO traza_aplicacion;
