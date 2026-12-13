-- El entregador cambia el estado de SUS entregas y nada más. La política da el permiso
-- por fila; el disparador lo acota por columna y por transición, porque una política no
-- distingue qué columna cambia. A 'confirmada' solo se llega con el escaneo del QR, por una
-- función con permisos propios que define el issue 19.
CREATE POLICY entrega_actualizar_entregador ON traza.entrega FOR UPDATE TO traza_aplicacion
    USING (traza.claim_rol() = 'entregador' AND entregador_id IN (
        SELECT e.id FROM traza.entregador e WHERE e.usuario_id = traza.claim_usuario()))
    WITH CHECK (traza.claim_rol() = 'entregador' AND entregador_id IN (
        SELECT e.id FROM traza.entregador e WHERE e.usuario_id = traza.claim_usuario()));

CREATE OR REPLACE FUNCTION traza.entrega_cambio_del_entregador() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF traza.claim_rol() = 'entregador' THEN
        IF (to_jsonb(NEW) - 'estado') IS DISTINCT FROM (to_jsonb(OLD) - 'estado') THEN
            RAISE EXCEPTION 'El entregador solo cambia el estado de su entrega.'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        IF NEW.estado IS DISTINCT FROM OLD.estado AND NOT (
            (OLD.estado = 'asignada' AND NEW.estado = 'en_camino')
            OR (OLD.estado = 'en_camino' AND NEW.estado = 'reportada')
        ) THEN
            RAISE EXCEPTION 'El entregador solo pasa su entrega de asignada a en camino y de en camino a reportada.'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER trg_entregador_solo_estado BEFORE UPDATE ON traza.entrega
    FOR EACH ROW EXECUTE FUNCTION traza.entrega_cambio_del_entregador();
