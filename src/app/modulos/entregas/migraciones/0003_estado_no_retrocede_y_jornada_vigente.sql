-- Dos reglas de la jornada (#18) que la aplicación no puede garantizar sola cuando dos
-- transacciones corren a la vez. Dueño: entregas.
--
-- 1. Una entrega que ya salió a ruta (en camino, reportada, confirmada u observada) no
--    vuelve a programada ni a asignada. Si la entidad valida una entrega asignada y, antes
--    de que actualice, el entregador la pasa a en camino, la actualización de la entidad se
--    reevalúa sobre la fila nueva y este disparador la rechaza (CL-6).
CREATE OR REPLACE FUNCTION traza.entrega_no_retrocede() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF NEW.estado IN ('programada', 'asignada') AND OLD.estado NOT IN ('programada', 'asignada') THEN
        RAISE EXCEPTION 'Una entrega que salió a ruta no vuelve a programada ni a asignada.'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

-- Se llama trg_retroceso_... para correr después de trg_entregador_solo_estado (los BEFORE
-- corren por orden alfabético): al entregador lo rechaza primero su propia regla.
CREATE TRIGGER trg_retroceso_entrega BEFORE UPDATE OF estado ON traza.entrega
    FOR EACH ROW EXECUTE FUNCTION traza.entrega_no_retrocede();

-- 2. No entra una entrega a una jornada cancelada (anulada). El candado compartido sobre la
--    fila de la jornada ordena la inclusión y la cancelación: la cancelación anula primero la
--    jornada y después lee sus entregas, así que o la inclusión espera y ve la jornada
--    anulada, o la cancelación espera y ve la entrega nueva para anularla (CA-15).
CREATE OR REPLACE FUNCTION traza.entrega_en_jornada_vigente() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_anulada timestamptz;
BEGIN
    SELECT j.anulado_en INTO v_anulada FROM traza.jornada j WHERE j.id = NEW.jornada_id FOR SHARE;
    IF v_anulada IS NOT NULL THEN
        RAISE EXCEPTION 'La jornada está cancelada y no admite entregas nuevas.'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER trg_entrega_en_jornada_vigente BEFORE INSERT ON traza.entrega
    FOR EACH ROW EXECUTE FUNCTION traza.entrega_en_jornada_vigente();
