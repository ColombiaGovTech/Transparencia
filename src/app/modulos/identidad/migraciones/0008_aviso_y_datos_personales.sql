-- Aviso de tratamiento de datos e índice ciego del teléfono (issue #12, CA-17 y CA-19).
-- Dueño: identidad.
--
-- Orden de las migraciones de identidad: la 0006 (funciones_dueno) ya está en main, la 0007 está
-- reservada para las concesiones entre entidades (frente A del #12) y esta es la 0008. El migrador
-- rechaza una migración con número menor que alguna ya aplicada del mismo origen (nucleo/migrar.py,
-- "numero < mayor"): si staging aplica esta y luego llega una con número menor, el despliegue se
-- rechaza con MigracionInvalida. Por eso la 0007 de las concesiones se fusiona antes que esta.
--
-- Esta migración no crea funciones SECURITY DEFINER (sus tres funciones son disparadores de la
-- tabla), así que no cambia el dueño de ninguna función a traza_funciones.
--
-- Cuatro cambios:
--   * aviso_tratamiento: las versiones del texto que se le muestra a la persona, con su
--     fecha de vigencia y el hash SHA-256 de su contenido. Una versión publicada no
--     cambia: si el texto cambia, se publica otra versión. La API solo la lee; la
--     publica quien administra la base.
--   * aceptacion_aviso: cuándo y qué versión aceptó cada beneficiario. El registro del
--     beneficiario la exige antes de guardar (identidad.contrato.crear_beneficiario).
--   * beneficiario: índice ciego del teléfono (HMAC con la llave `indice_ciego`, distinta
--     de la del documento) para buscar sin descifrar el contacto, con la versión de la
--     llave con que se calculó. Y un índice único: una persona es un solo beneficiario vigente
--     por organización, también ante dos registros simultáneos.
--   * El propio comerciante recalcula el seudónimo de su documento cuando sube la versión de la
--     llave (CL-6), y nada más de su fila.

-- ------------------------------------------------------------ aviso_tratamiento
CREATE TABLE traza.aviso_tratamiento (
    version         text        PRIMARY KEY CHECK (length(btrim(version)) > 0),
    texto           text        NOT NULL CHECK (length(btrim(texto)) > 0),
    hash_contenido  bytea       NOT NULL CHECK (octet_length(hash_contenido) = 32),
    vigente_desde   timestamptz NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT aviso_tratamiento_hash_del_texto CHECK (
        hash_contenido = public.digest(convert_to(texto, 'UTF8'), 'sha256')),
    CONSTRAINT aviso_tratamiento_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
SELECT traza.proteger_tabla('traza.aviso_tratamiento');

-- Cualquier sesión autenticada lee las versiones (el texto no es dato personal). Sin
-- política de escritura: la aplicación no publica ni modifica versiones.
CREATE POLICY aviso_tratamiento_ver ON traza.aviso_tratamiento FOR SELECT TO traza_aplicacion
    USING (traza.claim_rol() IS NOT NULL);

-- El texto, su hash y su fecha de vigencia no cambian, ni siquiera para quien administra la base.
CREATE OR REPLACE FUNCTION traza.aviso_no_cambia() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF (NEW.version, NEW.texto, NEW.hash_contenido, NEW.vigente_desde)
       IS DISTINCT FROM (OLD.version, OLD.texto, OLD.hash_contenido, OLD.vigente_desde) THEN
        RAISE EXCEPTION 'Una versión publicada del aviso no cambia: publique una versión nueva.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.aviso_no_cambia() FROM PUBLIC;
CREATE TRIGGER trg_aviso_no_cambia BEFORE UPDATE ON traza.aviso_tratamiento
    FOR EACH ROW EXECUTE FUNCTION traza.aviso_no_cambia();

-- ------------------------------------------------------------------ beneficiario
ALTER TABLE traza.beneficiario
    ADD COLUMN telefono_indice_ciego bytea
        CONSTRAINT beneficiario_telefono_indice_largo CHECK (octet_length(telefono_indice_ciego) = 32),
    ADD COLUMN telefono_version_indice smallint
        CONSTRAINT beneficiario_telefono_version_positiva CHECK (telefono_version_indice >= 1),
    ADD CONSTRAINT beneficiario_telefono_con_version CHECK (
        (telefono_indice_ciego IS NULL) = (telefono_version_indice IS NULL));
CREATE INDEX beneficiario_telefono_idx ON traza.beneficiario (telefono_indice_ciego, telefono_version_indice)
    WHERE telefono_indice_ciego IS NOT NULL;

-- ------------------------------------------------------------------ aceptacion_aviso
CREATE TABLE traza.aceptacion_aviso (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    beneficiario_id uuid        NOT NULL REFERENCES traza.beneficiario (id),
    aviso_version   text        NOT NULL REFERENCES traza.aviso_tratamiento (version),
    aceptado_en     timestamptz NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT aceptacion_aviso_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
CREATE INDEX aceptacion_aviso_beneficiario_idx ON traza.aceptacion_aviso (beneficiario_id);
SELECT traza.proteger_tabla('traza.aceptacion_aviso');

-- La aceptación la lee quien ve al beneficiario: la entidad de su organización, el propio comerciante
-- y la entidad que tomó el registro ciudadano (con una toma vigente, como el beneficiario mismo).
CREATE POLICY aceptacion_aviso_ver ON traza.aceptacion_aviso FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY aceptacion_aviso_ver_propia ON traza.aceptacion_aviso FOR SELECT TO traza_aplicacion
    USING (traza.claim_rol() = 'comerciante' AND beneficiario_id IN (
        SELECT b.id FROM traza.beneficiario b WHERE b.usuario_id = traza.claim_usuario()));
CREATE POLICY aceptacion_aviso_ver_tomada ON traza.aceptacion_aviso FOR SELECT TO traza_aplicacion
    USING (traza.es_de_entidad() AND traza.es_registro_ciudadano(organizacion_id) AND beneficiario_id IN (
        SELECT t.beneficiario_id FROM traza.toma_registro t
        WHERE t.organizacion_id = traza.claim_organizacion() AND t.anulado_en IS NULL));

-- Quien opera la organización registra la aceptación, y solo de un beneficiario de esa misma
-- organización (la subconsulta corre con las políticas de quien inserta).
CREATE POLICY aceptacion_aviso_insertar ON traza.aceptacion_aviso FOR INSERT TO traza_aplicacion
    WITH CHECK (
        organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion()
        AND anulado_en IS NULL
        AND EXISTS (
            SELECT 1 FROM traza.beneficiario b
            WHERE b.id = aceptacion_aviso.beneficiario_id AND b.organizacion_id = aceptacion_aviso.organizacion_id));
-- El comerciante que se registra por su cuenta (web o chat) registra la aceptación de SU beneficiario
-- en el registro ciudadano: su sesión no trae organización, así que la fila lleva la del beneficiario.
CREATE POLICY aceptacion_aviso_insertar_propia ON traza.aceptacion_aviso FOR INSERT TO traza_aplicacion
    WITH CHECK (
        traza.claim_rol() = 'comerciante' AND traza.es_registro_ciudadano(organizacion_id)
        AND anulado_en IS NULL
        AND EXISTS (
            SELECT 1 FROM traza.beneficiario b
            WHERE b.id = aceptacion_aviso.beneficiario_id AND b.organizacion_id = aceptacion_aviso.organizacion_id
              AND b.usuario_id = traza.claim_usuario()));
-- Anular: quien anula queda como quien anuló. Sin esta condición, un operador podría firmar la
-- anulación con el nombre de otra persona.
CREATE POLICY aceptacion_aviso_actualizar ON traza.aceptacion_aviso FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion()
                AND (anulado_por IS NULL OR anulado_por = traza.claim_usuario()));

-- Lo aceptado no cambia: solo se puede anular (con fecha, autor y motivo), y una vez anulada, esa
-- fecha, ese autor y ese motivo tampoco cambian ni se quitan. Ni siquiera el id ni la fecha de creación.
CREATE OR REPLACE FUNCTION traza.aceptacion_no_cambia() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF (NEW.id, NEW.organizacion_id, NEW.beneficiario_id, NEW.aviso_version, NEW.aceptado_en, NEW.creado_en)
       IS DISTINCT FROM (OLD.id, OLD.organizacion_id, OLD.beneficiario_id, OLD.aviso_version, OLD.aceptado_en, OLD.creado_en) THEN
        RAISE EXCEPTION 'La aceptación del aviso no cambia: solo se puede anular.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.anulado_en IS NOT NULL
       AND (NEW.anulado_en, NEW.anulado_por, NEW.anulado_motivo)
           IS DISTINCT FROM (OLD.anulado_en, OLD.anulado_por, OLD.anulado_motivo) THEN
        RAISE EXCEPTION 'Una aceptación anulada conserva la fecha, el autor y el motivo de su anulación.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.aceptacion_no_cambia() FROM PUBLIC;
CREATE TRIGGER trg_aceptacion_no_cambia BEFORE UPDATE ON traza.aceptacion_aviso
    FOR EACH ROW EXECUTE FUNCTION traza.aceptacion_no_cambia();

-- ------------------------------------------------------------------ beneficiario: unicidad y recálculo
-- Una persona es un solo beneficiario vigente por organización. La aplicación lo comprueba antes de
-- insertar (Conflicto), pero dos registros simultáneos del mismo documento pasarían los dos esa
-- comprobación: este índice es la barrera de verdad. Si una base ya tuviera un duplicado vigente, la
-- migración falla en vez de esconderlo.
CREATE UNIQUE INDEX beneficiario_documento_vigente_idx
    ON traza.beneficiario (organizacion_id, seudonimo_documento) WHERE anulado_en IS NULL;

-- CL-6: la persona que presenta de nuevo su documento y guarda una versión anterior de la llave recalcula
-- su seudónimo con la vigente. Si quien presenta el documento es el propio comerciante, la política le
-- deja actualizar SU fila y el disparador lo acota a esas dos columnas y a una versión mayor.
CREATE POLICY beneficiario_recalcula_seudonimo ON traza.beneficiario FOR UPDATE TO traza_aplicacion
    USING (traza.claim_rol() = 'comerciante' AND usuario_id = traza.claim_usuario())
    WITH CHECK (traza.claim_rol() = 'comerciante' AND usuario_id = traza.claim_usuario());

CREATE OR REPLACE FUNCTION traza.beneficiario_cambio_del_comerciante() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF traza.claim_rol() = 'comerciante' THEN
        IF (to_jsonb(NEW) - 'seudonimo_documento' - 'version_llave')
           IS DISTINCT FROM (to_jsonb(OLD) - 'seudonimo_documento' - 'version_llave') THEN
            RAISE EXCEPTION 'El comerciante solo recalcula el seudónimo de su documento.'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        IF NEW.version_llave <= OLD.version_llave OR NEW.seudonimo_documento = OLD.seudonimo_documento THEN
            RAISE EXCEPTION 'El seudónimo solo se recalcula con una versión de llave más nueva, y cambia con ella.'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.beneficiario_cambio_del_comerciante() FROM PUBLIC;
CREATE TRIGGER trg_beneficiario_cambio_del_comerciante BEFORE UPDATE ON traza.beneficiario
    FOR EACH ROW EXECUTE FUNCTION traza.beneficiario_cambio_del_comerciante();
