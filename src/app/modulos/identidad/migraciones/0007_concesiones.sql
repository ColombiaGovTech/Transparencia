-- Concesiones de lectura entre entidades (issue #12, CA-26, CL-11 y la parte de CA-27 que
-- dice que solo el administrador concede). Dueño: identidad.
--
-- Decisión de producto del 2026-12-12 (comentario en #12):
--   * La concede el administrador de la entidad dueña del padrón (A) a otra entidad (B).
--   * Alcance único: los datos personales de ese padrón. Nada de puntajes, coincidencias
--     ni jornadas: esas tablas no consultan la concesión.
--   * Vence siempre (30 días por defecto, tope de un año) y se anula con fecha, autor y
--     motivo; nada se borra.
--   * La tabla es el registro de lo que se autorizó: las fechas que figuran (creación,
--     vencimiento, anulación) se comparan con la hora de la base y el autor es quien
--     firma la sesión. Ni siquiera el administrador de la dueña, por SQL directo, puede
--     fechar a su gusto una concesión ni anular a nombre de otra persona.
--
-- Cómo se hace cumplir:
--   * traza.concesion es una tabla de modo normal con RLS forzado. La ven solo los
--     administradores de las dos organizaciones; la crea y la anula solo el administrador
--     de la dueña del padrón. Sus términos no se editan: para cambiarlos se anula y se
--     concede otra.
--   * traza.tiene_concesion(dueña) dice si la organización de los claims tiene hoy una
--     concesión vigente de esa dueña. Es lo único que otra tabla necesita para abrir su
--     lectura a una entidad con concesión. Corre con los privilegios del dueño porque un
--     operador o un veedor de B no ve la tabla de concesiones ni la organización de A;
--     devuelve solo un booleano sobre la organización de sus propios claims.
--   * La concesión se evalúa en cada petición: vencida, anulada o con cualquiera de las
--     dos organizaciones anulada (CL-11), deja de valer sin tocar ninguna otra tabla.
--   * Aquí solo se abre la tabla beneficiario (padrón dueño de identidad). Cada módulo
--     decide para sus tablas; puntaje, conciliación y entregas no la usan.

-- ------------------------------------------------------------------- concesion
CREATE TABLE traza.concesion (
    id                        uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    organizacion_id           uuid        NOT NULL REFERENCES traza.organizacion (id),
    organizacion_receptora_id uuid        NOT NULL REFERENCES traza.organizacion (id),
    alcance                   text        NOT NULL
        CONSTRAINT concesion_alcance_valido CHECK (alcance = ANY (ARRAY['datos_personales_padron'])),
    creado_por                uuid        NOT NULL,
    vence_en                  timestamptz NOT NULL,
    creado_en                 timestamptz NOT NULL DEFAULT now(),
    anulado_en                timestamptz,
    anulado_por               uuid,
    anulado_motivo            text,
    CONSTRAINT concesion_a_otra_organizacion CHECK (organizacion_receptora_id <> organizacion_id),
    CONSTRAINT concesion_vence_despues CHECK (vence_en > creado_en),
    CONSTRAINT concesion_vigencia_acotada CHECK (vence_en <= creado_en + interval '366 days'),
    CONSTRAINT concesion_anulacion_completa CHECK (
        (anulado_en IS NULL) = (anulado_por IS NULL) AND (anulado_en IS NULL) = (anulado_motivo IS NULL)),
    CONSTRAINT concesion_motivo_con_contenido CHECK (anulado_motivo IS NULL OR btrim(anulado_motivo) <> '')
);
-- Una sola concesión sin anular por pareja: anular una corta el acceso de verdad, sin
-- que quede otra paralela. Una vencida se anula antes de conceder la siguiente
-- (el contrato lo hace en la misma transacción).
CREATE UNIQUE INDEX concesion_una_por_pareja ON traza.concesion (organizacion_id, organizacion_receptora_id)
    WHERE anulado_en IS NULL;
CREATE INDEX concesion_receptora_idx ON traza.concesion (organizacion_receptora_id, organizacion_id)
    WHERE anulado_en IS NULL;
SELECT traza.proteger_tabla('traza.concesion');

CREATE POLICY concesion_ver ON traza.concesion FOR SELECT TO traza_aplicacion
    USING (traza.claim_rol() = 'admin'
           AND (organizacion_id = traza.claim_organizacion()
                OR organizacion_receptora_id = traza.claim_organizacion()));
-- Las fechas que la aplicación escribe salen de su reloj y se comparan aquí con la hora de la
-- base, con un minuto de margen. Así una concesión no se puede fechar en el futuro para que
-- viva más de un año (el tope de la CHECK se mide contra creado_en y creado_en lo escribe
-- quien inserta), ni fechar en el pasado, y un reloj de la aplicación desfasado falla en voz
-- alta al conceder en vez de mover el vencimiento sin que nadie lo note.
CREATE POLICY concesion_insertar ON traza.concesion FOR INSERT TO traza_aplicacion
    WITH CHECK (traza.claim_rol() = 'admin'
                AND organizacion_id = traza.claim_organizacion()
                AND creado_por = traza.claim_usuario()
                AND anulado_en IS NULL
                AND creado_en BETWEEN now() - interval '1 minute' AND now() + interval '1 minute'
                AND vence_en <= now() + interval '366 days');
-- Solo la organización dueña del padrón la anula; la receptora la ve pero no la toca. Quien
-- anula queda como autor y la fecha es la de ahora: no se anula a nombre de otra persona ni
-- con fecha falsa (una concesión anulada queda congelada, así que no habría cómo corregirlo).
CREATE POLICY concesion_anular ON traza.concesion FOR UPDATE TO traza_aplicacion
    USING (traza.claim_rol() = 'admin' AND organizacion_id = traza.claim_organizacion())
    WITH CHECK (traza.claim_rol() = 'admin' AND organizacion_id = traza.claim_organizacion()
                AND (anulado_en IS NULL
                     OR (anulado_por = traza.claim_usuario()
                         AND anulado_en BETWEEN now() - interval '1 minute' AND now() + interval '1 minute')));

-- tiene_concesion lee la tabla con los privilegios del dueño, y RLS forzado también lo
-- alcanza: necesita su política, igual que la auditoría y las cuentas de acceso.
DO $$
BEGIN
    EXECUTE format('CREATE POLICY concesion_dueno ON traza.concesion FOR SELECT TO %I USING (true)',
                   current_user);
END
$$;

-- Lo que la aplicación puede cambiar de una concesión es anularla. Los términos (a quién,
-- hasta cuándo, qué alcance, quién la dio) quedan como se concedieron: así la tabla es el
-- registro de lo que se autorizó. Quien administra la base, con otro rol, conserva la
-- puerta para corregir un dato; la aplicación no.
CREATE OR REPLACE FUNCTION traza.concesion_terminos_fijos() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF current_user = 'traza_aplicacion' AND
       ROW(NEW.id, NEW.organizacion_id, NEW.organizacion_receptora_id, NEW.alcance,
           NEW.creado_por, NEW.vence_en, NEW.creado_en)
       IS DISTINCT FROM
       ROW(OLD.id, OLD.organizacion_id, OLD.organizacion_receptora_id, OLD.alcance,
           OLD.creado_por, OLD.vence_en, OLD.creado_en) THEN
        RAISE EXCEPTION 'Los términos de una concesión no se editan: anúlela y conceda otra.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION traza.concesion_terminos_fijos() FROM PUBLIC;
CREATE TRIGGER trg_concesion_terminos_fijos BEFORE UPDATE ON traza.concesion
    FOR EACH ROW EXECUTE FUNCTION traza.concesion_terminos_fijos();

-- --------------------------------------------------------------- tiene_concesion
-- ¿La organización de los claims puede leer hoy los datos personales del padrón de
-- p_org_duena? Verdadero si hay una concesión sin anular, no vencida, de esa dueña a
-- esa organización, y ambas organizaciones siguen vigentes (CL-11). Solo para quien lee
-- lo de su organización (entidad, administrador o consulta): un entregador o un
-- comerciante de B no heredan la lectura. No toma la organización como parámetro: solo
-- responde por la de los claims, de modo que no sirve para sondear a otras.
CREATE OR REPLACE FUNCTION traza.tiene_concesion(p_org_duena uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT traza.es_de_entidad()
       AND EXISTS (
            SELECT 1
            FROM traza.concesion c
            JOIN traza.organizacion d ON d.id = c.organizacion_id AND d.anulado_en IS NULL
            JOIN traza.organizacion r ON r.id = c.organizacion_receptora_id AND r.anulado_en IS NULL
            WHERE c.organizacion_id = p_org_duena
              AND c.organizacion_receptora_id = traza.claim_organizacion()
              AND c.alcance = 'datos_personales_padron'
              AND c.anulado_en IS NULL
              AND c.vence_en > now())
$$;
REVOKE ALL ON FUNCTION traza.tiene_concesion(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.tiene_concesion(uuid) TO traza_aplicacion;

-- ------------------------------------------------- lectura del padrón por concesión
-- A la lectura de siempre (los de su organización y el comerciante su propio registro)
-- se suma: un usuario de B lee los beneficiarios sin anular de A mientras la concesión
-- esté vigente. Escribir sigue siendo solo de la organización dueña: las políticas de
-- INSERT y UPDATE no cambian.
ALTER POLICY beneficiario_ver ON traza.beneficiario
    USING ((organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())
           OR (traza.claim_rol() = 'comerciante' AND usuario_id = traza.claim_usuario())
           OR (anulado_en IS NULL AND traza.tiene_concesion(organizacion_id)));

-- ------------------------------------------------------------- a quién se puede conceder
-- La tabla organizacion solo la ve su propia organización, así que un administrador no puede
-- listar a quién concederle. Esta función con permisos propios responde, solo a un
-- administrador, el identificador, el nombre y el tipo de las demás organizaciones vigentes
-- que pueden recibir una concesión: todas menos la suya y el registro ciudadano, que no es
-- una entidad. No devuelve nada más de ellas.
CREATE OR REPLACE FUNCTION traza.organizaciones_receptoras() RETURNS TABLE (id uuid, nombre text, tipo text)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT o.id, o.nombre, o.tipo
    FROM traza.organizacion o
    WHERE traza.claim_rol() = 'admin'
      AND o.anulado_en IS NULL
      AND o.tipo <> 'ciudadania'
      AND o.id <> traza.claim_organizacion()
    ORDER BY o.nombre, o.id
$$;
REVOKE ALL ON FUNCTION traza.organizaciones_receptoras() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.organizaciones_receptoras() TO traza_aplicacion;

-- ------------------------------------------------- dueño de las funciones (ADR 0002, #38)
-- Las dos funciones con privilegios de esta migración pasan a ser propiedad de
-- traza_funciones (NOLOGIN, sin superusuario ni BYPASSRLS), como las demás (núcleo 0007 y
-- 0008, identidad 0006). El rol de migraciones conserva la propiedad de las tablas.
--
-- traza_funciones recibe solo lo que esas funciones leen:
--   tiene_concesion            lee concesion y organizacion (las dos, solo SELECT).
--   organizaciones_receptoras  lee organizacion.
-- organizacion ya la lee desde el núcleo 0007; aquí se repite el permiso y la política solo si
-- faltan, para que esta migración no dependa de ese orden. El esquema (USAGE y CREATE, que pide
-- ALTER FUNCTION ... OWNER TO) también lo concede el núcleo 0007. Las políticas son para
-- traza_funciones, no para la aplicación. Si el rol compartido no existe (una base de pruebas
-- creada a mano), la migración no hace nada y las funciones conservan su dueño.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        RETURN;
    END IF;

    EXECUTE 'GRANT SELECT ON traza.concesion TO traza_funciones';
    EXECUTE 'GRANT SELECT ON traza.organizacion TO traza_funciones';

    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'traza'
                   AND tablename = 'concesion' AND policyname = 'concesion_funciones') THEN
        EXECUTE 'CREATE POLICY concesion_funciones ON traza.concesion '
                'FOR SELECT TO traza_funciones USING (true)';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'traza'
                   AND tablename = 'organizacion' AND policyname = 'organizacion_funciones') THEN
        EXECUTE 'CREATE POLICY organizacion_funciones ON traza.organizacion '
                'FOR SELECT TO traza_funciones USING (true)';
    END IF;

    EXECUTE 'ALTER FUNCTION traza.tiene_concesion(uuid) OWNER TO traza_funciones';
    EXECUTE 'ALTER FUNCTION traza.organizaciones_receptoras() OWNER TO traza_funciones';
END
$$;
