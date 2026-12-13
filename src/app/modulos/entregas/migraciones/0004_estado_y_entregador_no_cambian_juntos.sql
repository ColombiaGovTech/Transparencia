-- La confirmación con QR (#19) valida al entregador de la entrega y después escribe con permisos
-- propios. Si en ese intervalo la entidad reasigna la entrega a otro entregador, la escritura no
-- debe confirmar una entrega que ya es ajena. La confirmación escribe el estado nuevo junto con
-- el entregador que validó; este disparador rechaza todo cambio de estado que, a la vez, cambie
-- el entregador, salvo pasar a 'asignada' (la asignación misma). Con la reasignación concurrente,
-- la actualización se reevalúa sobre la fila nueva, el entregador ya no coincide y se rechaza.
-- Dueño: entregas.
CREATE OR REPLACE FUNCTION traza.entrega_estado_y_entregador_no_cambian_juntos() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF NEW.estado IS DISTINCT FROM OLD.estado
       AND NEW.estado <> 'asignada'
       AND NEW.entregador_id IS DISTINCT FROM OLD.entregador_id THEN
        RAISE EXCEPTION 'La entrega cambió de entregador mientras se registraba su estado. Intente de nuevo.'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER trg_retroceso_y_entregador BEFORE UPDATE OF estado, entregador_id ON traza.entrega
    FOR EACH ROW EXECUTE FUNCTION traza.entrega_estado_y_entregador_no_cambian_juntos();
