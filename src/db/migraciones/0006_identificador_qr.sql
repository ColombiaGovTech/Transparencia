-- Identificador del QR del beneficiario (issue #24, pedido al carril 1 en #12). Dueño: registro.
--
-- Se crea en el núcleo para no depender del orden de las migraciones de los módulos. El QR
-- contiene solo un código aleatorio de 128 bits (nucleo/qr.py); la base guarda su HMAC
-- (llave `indice_ciego`, etiqueta propia) y el código cifrado atado a la fila, nunca el
-- código en claro ni dato personal alguno.
--
-- Quién ve qué (issue #12 CA-18, issue #24 CA-8): el comerciante ve, crea y revoca solo el
-- QR de su beneficiario. Entidad, consulta, entregador y ciudadanía ven cero filas. El
-- entregador resuelve un código con traza.resolver_qr(), que devuelve solo el id del
-- beneficiario de un QR vigente.

CREATE TABLE traza.identificador_qr (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    beneficiario_id uuid        NOT NULL REFERENCES traza.beneficiario (id),
    codigo_hmac     bytea       NOT NULL UNIQUE CHECK (octet_length(codigo_hmac) = 32),
    version_llave   smallint    NOT NULL CHECK (version_llave >= 1),
    codigo_cifrado  bytea       NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT identificador_qr_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
-- Un solo QR vigente por beneficiario (#24 CA-4); los revocados quedan como rastro (CA-6).
CREATE UNIQUE INDEX identificador_qr_un_vigente ON traza.identificador_qr (beneficiario_id)
    WHERE anulado_en IS NULL;
SELECT traza.proteger_tabla('traza.identificador_qr');

-- El QR del beneficiario del comerciante de la sesión, en la organización de ese beneficiario.
CREATE POLICY identificador_qr_ver ON traza.identificador_qr FOR SELECT TO traza_aplicacion
    USING (traza.claim_rol() = 'comerciante' AND EXISTS (
        SELECT 1 FROM traza.beneficiario b
        WHERE b.id = beneficiario_id AND b.usuario_id = traza.claim_usuario()));
-- Las columnas van calificadas con el nombre de la tabla: sin calificar, `organizacion_id`
-- dentro de la subconsulta sería la de beneficiario y la condición siempre se cumpliría.
CREATE POLICY identificador_qr_insertar ON traza.identificador_qr FOR INSERT TO traza_aplicacion
    WITH CHECK (traza.claim_rol() = 'comerciante' AND identificador_qr.anulado_en IS NULL AND EXISTS (
        SELECT 1 FROM traza.beneficiario b
        WHERE b.id = identificador_qr.beneficiario_id AND b.usuario_id = traza.claim_usuario()
          AND b.organizacion_id = identificador_qr.organizacion_id AND b.anulado_en IS NULL));
-- Revocar: el comerciante anula su QR a su nombre. Qué cambia de la fila lo acota el disparador.
CREATE POLICY identificador_qr_actualizar ON traza.identificador_qr FOR UPDATE TO traza_aplicacion
    USING (traza.claim_rol() = 'comerciante' AND EXISTS (
        SELECT 1 FROM traza.beneficiario b
        WHERE b.id = identificador_qr.beneficiario_id AND b.usuario_id = traza.claim_usuario()))
    WITH CHECK (traza.claim_rol() = 'comerciante'
                AND (identificador_qr.anulado_por IS NULL OR identificador_qr.anulado_por = traza.claim_usuario())
                AND EXISTS (
        SELECT 1 FROM traza.beneficiario b
        WHERE b.id = identificador_qr.beneficiario_id AND b.usuario_id = traza.claim_usuario()));

-- De un QR solo cambian las marcas de anulación: no se rota en el sitio ni se reasigna. Un
-- código nuevo es una fila nueva, y el anterior queda revocado como rastro (#24 CA-6, CA-11).
CREATE OR REPLACE FUNCTION traza.identificador_qr_solo_anula() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF (to_jsonb(NEW) - 'anulado_en' - 'anulado_por' - 'anulado_motivo')
       IS DISTINCT FROM (to_jsonb(OLD) - 'anulado_en' - 'anulado_por' - 'anulado_motivo') THEN
        RAISE EXCEPTION 'De un QR solo cambian las marcas de anulación.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.identificador_qr_solo_anula() FROM PUBLIC;
CREATE TRIGGER trg_identificador_qr_solo_anula BEFORE UPDATE ON traza.identificador_qr
    FOR EACH ROW EXECUTE FUNCTION traza.identificador_qr_solo_anula();

-- El dueño (quien migra) opera la tabla desde las funciones de abajo; RLS forzado lo alcanza.
DO $$
BEGIN
    EXECUTE format('CREATE POLICY identificador_qr_dueno ON traza.identificador_qr FOR ALL TO %I '
                   'USING (true) WITH CHECK (true)', current_user);
    -- El disparador de abajo deja en la auditoría la anulación en cascada del QR.
    EXECUTE format('CREATE POLICY auditoria_dueno_insertar ON traza.auditoria FOR INSERT TO %I '
                   'WITH CHECK (true)', current_user);
END
$$;

-- Resolución con permisos propios: solo un entregador, solo el id del beneficiario de un QR
-- vigente, y solo si el QR es de su organización o de un registro ciudadano que su organización
-- tomó. Revocado, inexistente o sin permiso: NULL, la misma respuesta (#24 CL-2). Si ese
-- entregador puede usar el QR en una entrega concreta lo valida el escaneo (#19).
CREATE OR REPLACE FUNCTION traza.resolver_qr(p_huellas bytea[])
RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT q.beneficiario_id
    FROM traza.identificador_qr q
    WHERE q.codigo_hmac = ANY (p_huellas) AND q.anulado_en IS NULL
      AND traza.claim_rol() = 'entregador'
      AND traza.claim_organizacion() IS NOT NULL AND traza.claim_usuario() IS NOT NULL
      AND (q.organizacion_id = traza.claim_organizacion()
           OR EXISTS (SELECT 1 FROM traza.toma_registro t
                      WHERE t.beneficiario_id = q.beneficiario_id
                        AND t.organizacion_id = traza.claim_organizacion() AND t.anulado_en IS NULL))
    LIMIT 1
$$;
REVOKE ALL ON FUNCTION traza.resolver_qr(bytea[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.resolver_qr(bytea[]) TO traza_aplicacion;

-- Sin registro no hay QR (#24 CL-3 y CL-4): anular un beneficiario anula su QR vigente en la
-- misma transacción, con el autor de la anulación.
CREATE OR REPLACE FUNCTION traza.anular_qr_del_beneficiario() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF OLD.anulado_en IS NULL AND NEW.anulado_en IS NOT NULL THEN
        INSERT INTO traza.auditoria (accion, entidad, entidad_id, detalle)
        SELECT 'identificador_qr.anular', 'identificador_qr', q.id::text,
               jsonb_build_object('motivo', 'se anuló el registro del beneficiario', 'beneficiario_id', NEW.id::text)
          FROM traza.identificador_qr q
         WHERE q.beneficiario_id = NEW.id AND q.anulado_en IS NULL;
        UPDATE traza.identificador_qr q
           SET anulado_en = NEW.anulado_en, anulado_por = NEW.anulado_por,
               anulado_motivo = 'se anuló el registro del beneficiario'
         WHERE q.beneficiario_id = NEW.id AND q.anulado_en IS NULL;
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.anular_qr_del_beneficiario() FROM PUBLIC;
CREATE TRIGGER trg_anular_qr_del_beneficiario AFTER UPDATE OF anulado_en ON traza.beneficiario
    FOR EACH ROW EXECUTE FUNCTION traza.anular_qr_del_beneficiario();
