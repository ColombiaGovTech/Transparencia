-- Roles compartidos de TRAZA. Se ejecuta como superusuario una vez por clúster
-- (provision.sh en la VPS, preparar-ci.sh en el CI y `make db-up` en local).
--
--   traza_aplicacion  NOLOGIN. Se asume en cada transacción con SET LOCAL ROLE.
--   traza_publico     NOLOGIN. Solo lee el corte publicado.
--   traza_conexion    LOGIN. Rol histórico de la aplicación. En la VPS se
--                     reemplaza por traza_conexion_<entorno> y se desactiva al
--                     final de la transición (TRAZA_DESACTIVAR_LEGADO=1).
--   traza_funciones   NOLOGIN. Dueño de las funciones SECURITY DEFINER.
--
-- Los roles con login por entorno los crea provision.sh con sus propias claves.
-- Este archivo no toca contraseñas ni desactiva traza_conexion: así se puede
-- ejecutar en local y en el CI sin romper el rol que ya usa la aplicación.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_aplicacion') THEN
        CREATE ROLE traza_aplicacion;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_publico') THEN
        CREATE ROLE traza_publico;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_conexion') THEN
        CREATE ROLE traza_conexion LOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        CREATE ROLE traza_funciones;
    END IF;
END
$$;

ALTER ROLE traza_aplicacion NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE traza_publico    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE traza_conexion   NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
ALTER ROLE traza_funciones  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

GRANT traza_aplicacion, traza_publico TO traza_conexion;
