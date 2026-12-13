-- Roles de TRAZA. Se ejecuta una sola vez por clúster, como postgres.
-- Es idempotente: si los roles existen, los deja con los atributos exigidos.
--
-- Cinco roles:
--   traza_admin      LOGIN. Administrador de migraciones y dueño de los objetos.
--   traza_conexion   LOGIN. Único rol con el que se conecta la aplicación.
--   traza_aplicacion NOLOGIN. Se asume en cada transacción con SET LOCAL ROLE.
--   traza_publico    NOLOGIN. Solo lee el corte publicado.
--   traza_funciones  NOLOGIN. Dueño de las funciones SECURITY DEFINER.
--
-- Las contraseñas no viven en este archivo: las fija provision.sh desde una
-- entrada estándar, nunca en un argumento ni en un archivo.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_admin') THEN
        CREATE ROLE traza_admin;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_conexion') THEN
        CREATE ROLE traza_conexion;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_aplicacion') THEN
        CREATE ROLE traza_aplicacion;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_publico') THEN
        CREATE ROLE traza_publico;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        CREATE ROLE traza_funciones;
    END IF;
END
$$;

ALTER ROLE traza_admin      LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE traza_conexion   LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
ALTER ROLE traza_aplicacion NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE traza_publico    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE traza_funciones  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

-- La conexión solo obtiene permisos cuando hace SET ROLE.
GRANT traza_aplicacion, traza_publico TO traza_conexion;

-- El administrador de migraciones necesita poder otorgar la membresía que
-- exige la migración base; no es superusuario.
GRANT traza_aplicacion, traza_publico TO traza_admin WITH ADMIN OPTION;
