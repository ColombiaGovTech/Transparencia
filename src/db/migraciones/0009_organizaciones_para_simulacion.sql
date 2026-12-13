-- Organizaciones que puede recorrer la simulación del observatorio.
--
-- La aplicación se conecta con un rol sujeto a RLS: cada organización solo ve la
-- suya, y una sesión pública no ve ninguna. El corte público necesita recorrer
-- todas las organizaciones para agregar sus datos sin exponerlos. Esta función
-- con permisos propios devuelve solo los identificadores vigentes; cada lectura
-- posterior sigue pasando por la sesión de esa organización y por sus políticas.
CREATE OR REPLACE FUNCTION traza.organizaciones_para_simulacion() RETURNS SETOF uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT o.id
    FROM traza.organizacion o
    WHERE o.anulado_en IS NULL
    ORDER BY o.creado_en, o.id
$$;

REVOKE ALL ON FUNCTION traza.organizaciones_para_simulacion() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.organizaciones_para_simulacion() TO traza_aplicacion;

-- El dueño es traza_funciones (NOLOGIN, sin superusuario ni BYPASSRLS), igual que
-- las demás funciones con permisos propios. La política de 0007 le deja leer la
-- tabla de organizaciones; aquí solo se concede por si la migración corre sola.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        EXECUTE 'GRANT SELECT ON traza.organizacion TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.organizaciones_para_simulacion() OWNER TO traza_funciones';
    END IF;
END
$$;
