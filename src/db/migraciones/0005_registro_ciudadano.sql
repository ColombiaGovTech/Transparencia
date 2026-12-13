-- Registro ciudadano: lo que un comerciante registra por su cuenta (web o chat) tiene
-- una organización dueña propia, la organización de tipo 'ciudadania', y no queda en el
-- padrón de ninguna entidad. Ninguna entidad lo ve por defecto: una entidad lo ve completo
-- solo mientras tenga una toma vigente (tabla toma_registro, issue 12, al final de este archivo),
-- y antes de eso apenas como señal de coincidencia en la conciliación, sin datos personales. El comerciante solo escribe lo suyo.
-- La tabla organizacion sigue visible solo para la propia organización: las políticas
-- preguntan por la ciudadana con funciones que leen solo ese dato.

ALTER TABLE traza.organizacion DROP CONSTRAINT organizacion_tipo_check;
ALTER TABLE traza.organizacion ADD CONSTRAINT organizacion_tipo_check
    CHECK (tipo IN ('alcaldia', 'fundacion', 'empresa', 'veedor', 'ciudadania'));

-- El dueño de las funciones (quien migra) está sujeto a RLS forzado: una política propia le
-- deja leer solo la organización ciudadana.
DO $$
BEGIN
    EXECUTE format(
        'CREATE POLICY organizacion_ciudadana_dueno ON traza.organizacion FOR SELECT TO %I '
        'USING (tipo = ''ciudadania'')', current_user);
END
$$;

CREATE OR REPLACE FUNCTION traza.es_registro_ciudadano(p_organizacion uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT EXISTS (
        SELECT 1 FROM traza.organizacion o
        WHERE o.id = p_organizacion AND o.tipo = 'ciudadania' AND o.anulado_en IS NULL)
$$;

CREATE OR REPLACE FUNCTION traza.organizacion_ciudadana() RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT o.id FROM traza.organizacion o
    WHERE o.tipo = 'ciudadania' AND o.anulado_en IS NULL
    ORDER BY o.creado_en, o.id LIMIT 1
$$;

REVOKE ALL ON FUNCTION traza.es_registro_ciudadano(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION traza.organizacion_ciudadana() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.es_registro_ciudadano(uuid) TO traza_aplicacion;
GRANT EXECUTE ON FUNCTION traza.organizacion_ciudadana() TO traza_aplicacion;

-- El comerciante que se registra por su cuenta recibe su membresía de comerciante en el registro
-- ciudadano: sin ella no tendría organización para iniciar sesión ni para que una entidad que lo
-- tome le emita su enlace de acceso (la membresía pasa a esa entidad al tomarlo; ver acceso_tomar_membresia, más abajo).
CREATE POLICY usuario_organizacion_insertar_propia ON traza.usuario_organizacion FOR INSERT TO traza_aplicacion
    WITH CHECK (traza.claim_rol() = 'comerciante' AND rol = 'comerciante' AND usuario_id = traza.claim_usuario()
                AND traza.es_registro_ciudadano(organizacion_id));

-- El comerciante crea su propio beneficiario en el registro ciudadano.
CREATE POLICY beneficiario_insertar_propio ON traza.beneficiario FOR INSERT TO traza_aplicacion
    WITH CHECK (traza.claim_rol() = 'comerciante' AND usuario_id = traza.claim_usuario()
                AND traza.es_registro_ciudadano(organizacion_id));

-- ------------------------------------------------------------------ toma de un registro ciudadano
-- (Va en el núcleo y no en las migraciones de identidad, que tienen reservada su numeración.)
-- Toma de un registro ciudadano (issue 12). Lo que un comerciante registra por su cuenta
-- queda en la organización de registro ciudadano y ninguna entidad lo ve por defecto. Una
-- entidad (rol entidad o admin) lo "toma" para verlo completo: la fila de esta tabla dice
-- quién lo tomó (tomado_por), cuándo (creado_en) y por qué (motivo). Mientras la toma esté
-- vigente, esa entidad lee el beneficiario y su negocio, sin poder escribirlos. Anular la
-- toma (anulado_en, anulado_por y anulado_motivo) le quita la vista; nada se borra.
CREATE TABLE traza.toma_registro (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    beneficiario_id uuid        NOT NULL REFERENCES traza.beneficiario (id),
    tomado_por      uuid        NOT NULL,
    motivo          text        NOT NULL CHECK (btrim(motivo) <> ''),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    anulado_en      timestamptz,
    anulado_por     uuid,
    anulado_motivo  text,
    CONSTRAINT toma_registro_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL))
);
-- Una entidad tiene a lo sumo una toma vigente por registro; anulada, puede tomarlo otra vez.
CREATE UNIQUE INDEX toma_registro_vigente_idx ON traza.toma_registro (organizacion_id, beneficiario_id)
    WHERE anulado_en IS NULL;
CREATE INDEX toma_registro_beneficiario_idx ON traza.toma_registro (beneficiario_id);
SELECT traza.proteger_tabla('traza.toma_registro');

-- Solo existe una toma sobre un beneficiario que pertenece a la organización de registro
-- ciudadano. La entidad que toma todavía no puede leerlo, así que la pregunta la contesta
-- una función con permisos propios (como es_registro_ciudadano), que no devuelve nada más
-- que sí o no. Quien migra está sujeto a RLS forzado: una política le deja leer solo los
-- beneficiarios del registro ciudadano.
DO $$
BEGIN
    EXECUTE format(
        'CREATE POLICY beneficiario_ciudadano_dueno ON traza.beneficiario FOR SELECT TO %I '
        'USING (traza.es_registro_ciudadano(organizacion_id))', current_user);
END
$$;

CREATE OR REPLACE FUNCTION traza.es_beneficiario_ciudadano(p_beneficiario uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT EXISTS (
        SELECT 1 FROM traza.beneficiario b
        WHERE b.id = p_beneficiario AND b.anulado_en IS NULL AND traza.es_registro_ciudadano(b.organizacion_id))
$$;
REVOKE ALL ON FUNCTION traza.es_beneficiario_ciudadano(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.es_beneficiario_ciudadano(uuid) TO traza_aplicacion;

-- La entidad dueña ve sus tomas (consulta también las lee); quien la opera (entidad o admin) las crea a su
-- nombre y las anula; nadie más las ve.
CREATE POLICY toma_registro_ver ON traza.toma_registro FOR SELECT TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad());
CREATE POLICY toma_registro_insertar ON traza.toma_registro FOR INSERT TO traza_aplicacion
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion()
                AND tomado_por = traza.claim_usuario() AND anulado_en IS NULL
                AND traza.es_beneficiario_ciudadano(beneficiario_id));
CREATE POLICY toma_registro_anular ON traza.toma_registro FOR UPDATE TO traza_aplicacion
    USING (organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion())
    WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.opera_su_organizacion()
                AND (anulado_por IS NULL OR anulado_por = traza.claim_usuario()));

-- La política da el permiso por fila; el disparador lo acota por columna: de una toma solo
-- cambian las marcas de anulación. A quién se tomó, quién y por qué quedan como se dijeron.
CREATE OR REPLACE FUNCTION traza.toma_registro_solo_anula() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF (to_jsonb(NEW) - 'anulado_en' - 'anulado_por' - 'anulado_motivo')
       IS DISTINCT FROM (to_jsonb(OLD) - 'anulado_en' - 'anulado_por' - 'anulado_motivo') THEN
        RAISE EXCEPTION 'De una toma solo cambian las marcas de anulación.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER trg_toma_registro_solo_anula BEFORE UPDATE ON traza.toma_registro
    FOR EACH ROW EXECUTE FUNCTION traza.toma_registro_solo_anula();

-- Con una toma vigente, la entidad lee el beneficiario del registro ciudadano que tomó.
-- (La del negocio vive en la migración 0002 de registro.)
CREATE POLICY beneficiario_ver_tomado ON traza.beneficiario FOR SELECT TO traza_aplicacion
    USING (traza.es_de_entidad() AND traza.es_registro_ciudadano(organizacion_id)
           AND id IN (
               SELECT t.beneficiario_id FROM traza.toma_registro t
               WHERE t.organizacion_id = traza.claim_organizacion() AND t.anulado_en IS NULL));

-- Al tomar un registro, la cuenta del comerciante pasa a la entidad (issue 12). El enlace de
-- acceso (migración 0004) exige que el comerciante tenga una única membresía vigente de rol
-- comerciante en la organización de quien lo emite, y el registro ciudadano no es de ninguna
-- entidad. Esta función, con permisos propios, anula la membresía que la persona tiene en el
-- registro ciudadano (con quién y por qué) y le crea una vigente en la entidad que tomó el
-- registro. Solo mueve la membresía de quien tiene una sola, de comerciante, en el registro
-- ciudadano: si otra entidad ya lo tomó antes, la cuenta es de la primera y las demás solo
-- ganan la vista. Anular la toma no devuelve la membresía.
DO $$
BEGIN
    EXECUTE format(
        'CREATE POLICY toma_registro_dueno ON traza.toma_registro FOR SELECT TO %I USING (true)', current_user);
    EXECUTE format(
        'CREATE POLICY usuario_organizacion_dueno_toma_nueva ON traza.usuario_organizacion FOR INSERT TO %I '
        'WITH CHECK (rol = ''comerciante'')', current_user);
    EXECUTE format(
        'CREATE POLICY usuario_organizacion_dueno_toma_anula ON traza.usuario_organizacion FOR UPDATE TO %I '
        'USING (rol = ''comerciante'' AND anulado_en IS NULL) WITH CHECK (rol = ''comerciante'')', current_user);
END
$$;

CREATE OR REPLACE FUNCTION traza.acceso_tomar_membresia(p_beneficiario uuid) RETURNS boolean
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_org uuid := traza.claim_organizacion();
    v_autor uuid := traza.claim_usuario();
    v_usuario uuid;
    v_vieja uuid;
    v_nombre text;
    v_entidad text;
BEGIN
    IF NOT traza.opera_su_organizacion() OR v_autor IS NULL THEN
        RETURN false;
    END IF;
    -- Solo con una toma vigente de la propia entidad sobre ese registro ciudadano.
    IF NOT EXISTS (SELECT 1 FROM traza.toma_registro t
                   WHERE t.beneficiario_id = p_beneficiario AND t.organizacion_id = v_org AND t.anulado_en IS NULL) THEN
        RETURN false;
    END IF;
    SELECT b.usuario_id INTO v_usuario FROM traza.beneficiario b
    WHERE b.id = p_beneficiario AND b.anulado_en IS NULL AND traza.es_registro_ciudadano(b.organizacion_id);
    IF v_usuario IS NULL THEN
        RETURN false;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('traza.membresia:' || v_usuario::text, 0));
    SELECT m.id, m.nombre_visible INTO v_vieja, v_nombre
    FROM traza.usuario_organizacion m
    WHERE m.usuario_id = v_usuario AND m.anulado_en IS NULL AND m.rol = 'comerciante'
      AND traza.es_registro_ciudadano(m.organizacion_id)
      AND (SELECT count(*) FROM traza.usuario_organizacion x
           WHERE x.usuario_id = v_usuario AND x.anulado_en IS NULL) = 1;
    IF v_vieja IS NULL THEN
        RETURN false;
    END IF;
    SELECT o.nombre INTO v_entidad FROM traza.organizacion o WHERE o.id = v_org;
    UPDATE traza.usuario_organizacion
       SET anulado_en = now(), anulado_por = v_autor, anulado_motivo = 'tomado por ' || v_entidad
     WHERE id = v_vieja;
    INSERT INTO traza.usuario_organizacion (usuario_id, organizacion_id, rol, nombre_visible)
    VALUES (v_usuario, v_org, 'comerciante', v_nombre);
    RETURN true;
END
$$;
REVOKE ALL ON FUNCTION traza.acceso_tomar_membresia(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.acceso_tomar_membresia(uuid) TO traza_aplicacion;
