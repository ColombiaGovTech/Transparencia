-- Extensiones, esquema y roles de TRAZA (ADR 0002).
--
-- Roles:
--   traza_conexion   LOGIN, sin privilegios propios ni BYPASSRLS. Es el único que
--                    usa la aplicación para conectarse; por sí mismo no lee nada.
--   traza_aplicacion NOLOGIN. Lo asume cada transacción con SET LOCAL ROLE.
--   traza_publico    NOLOGIN. Solo lectura de lo publicado; no lee las tablas del núcleo.
-- El rol que ejecuta las migraciones (administrador) es el dueño de los objetos y
-- solo se usa en el despliegue. La contraseña de traza_conexion la fija el migrador
-- desde fuera; ningún secreto vive en estos archivos.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE SCHEMA IF NOT EXISTS traza;
REVOKE ALL ON SCHEMA traza FROM PUBLIC;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_aplicacion') THEN
        CREATE ROLE traza_aplicacion NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_publico') THEN
        CREATE ROLE traza_publico NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_conexion') THEN
        CREATE ROLE traza_conexion LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
$$;

-- Con NOINHERIT la membresía solo sirve para SET ROLE: sin SET ROLE no hay permisos.
GRANT traza_aplicacion, traza_publico TO traza_conexion;

GRANT USAGE ON SCHEMA traza TO traza_aplicacion, traza_publico;
