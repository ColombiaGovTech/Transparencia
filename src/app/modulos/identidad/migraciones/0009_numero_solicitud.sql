-- Número de solicitud para "seguir mi apoyo" sin cuenta (#108).
--
-- Es un código aleatorio, no secuencial, que no revela cuántas solicitudes hay
-- ni el orden de registro. La persona lo recibe al confirmar su registro y lo
-- usa junto con su teléfono para consultar el estado de su entrega. El número
-- no es un secreto por sí solo: la consulta exige el teléfono, que se compara
-- por su índice ciego, y responde igual si el número no existe.
ALTER TABLE traza.beneficiario ADD COLUMN numero_solicitud text;

-- Relleno de las filas que ya existían. Son datos ficticios y la columna es
-- nueva; el valor se genera una vez y no se vuelve a tocar.
UPDATE traza.beneficiario
   SET numero_solicitud = 'SOL' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 10))
 WHERE numero_solicitud IS NULL;

ALTER TABLE traza.beneficiario
    ADD CONSTRAINT beneficiario_numero_solicitud_forma
        CHECK (numero_solicitud ~ '^SOL[0-9A-Z]{8,12}$');

-- La columna queda opcional para filas creadas por pruebas o integraciones
-- antiguas; la API siempre la llena al registrar. El índice único permite varios
-- NULL y garantiza que dos solicitudes no compartan número.
CREATE UNIQUE INDEX beneficiario_numero_solicitud_idx
    ON traza.beneficiario (numero_solicitud);

-- El número es inmutable: se asigna al crear el beneficiario y no cambia.
-- La aplicación no lo actualiza; esta función solo lo lee.
CREATE OR REPLACE FUNCTION traza.solicitud_por_numero_y_telefono(
    p_numero text, p_indices bytea[]
)
RETURNS TABLE (beneficiario_id uuid, organizacion_id uuid)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT b.id, b.organizacion_id
    FROM traza.beneficiario b
    WHERE b.numero_solicitud = p_numero
      AND b.anulado_en IS NULL
      AND b.telefono_indice_ciego = ANY (p_indices)
    LIMIT 1
$$;

REVOKE ALL ON FUNCTION traza.solicitud_por_numero_y_telefono(text, bytea[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION traza.solicitud_por_numero_y_telefono(text, bytea[]) TO traza_aplicacion;

-- El dueño es traza_funciones (NOLOGIN, sin superusuario ni BYPASSRLS), como
-- las demás funciones con permisos propios. La política de 0007 le deja leer
-- la tabla de beneficiarios; aquí solo se concede por si la migración corre sola.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones') THEN
        EXECUTE 'GRANT SELECT ON traza.beneficiario TO traza_funciones';
        EXECUTE 'ALTER FUNCTION traza.solicitud_por_numero_y_telefono(text, bytea[]) OWNER TO traza_funciones';
    END IF;
END
$$;
