-- El catálogo de ofertas es de solo lectura para la aplicación también por permisos (ADR 0016).
-- Hasta aquí lo frenaba solo la falta de política de escritura; ahora tampoco tiene el permiso.
-- Las restrictivas del rol consulta sobran en una tabla que nadie de la aplicación escribe
-- (la prueba de rol consulta exige que existan solo donde la aplicación puede actualizar).
-- No toca filas: el catálogo queda igual.
REVOKE INSERT, UPDATE ON traza.oferta FROM traza_aplicacion;
DROP POLICY IF EXISTS consulta_no_inserta ON traza.oferta;
DROP POLICY IF EXISTS consulta_no_actualiza ON traza.oferta;
