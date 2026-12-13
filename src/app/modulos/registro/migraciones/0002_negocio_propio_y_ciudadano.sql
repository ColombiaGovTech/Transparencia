-- El comerciante lee y registra sus propios negocios. Las entidades ven los del registro
-- ciudadano solo si tienen una toma vigente sobre su beneficiario (la tabla toma_registro la
-- crea la migración 0005 del núcleo, que corre antes que esta).
CREATE POLICY negocio_ver_propio ON traza.negocio FOR SELECT TO traza_aplicacion
    USING (traza.claim_rol() = 'comerciante' AND beneficiario_id IN (
        SELECT b.id FROM traza.beneficiario b WHERE b.usuario_id = traza.claim_usuario()));
CREATE POLICY negocio_ver_tomado ON traza.negocio FOR SELECT TO traza_aplicacion
    USING (traza.es_de_entidad() AND traza.es_registro_ciudadano(organizacion_id)
           AND beneficiario_id IN (
               SELECT t.beneficiario_id FROM traza.toma_registro t
               WHERE t.organizacion_id = traza.claim_organizacion() AND t.anulado_en IS NULL));
CREATE POLICY negocio_insertar_propio ON traza.negocio FOR INSERT TO traza_aplicacion
    WITH CHECK (traza.claim_rol() = 'comerciante' AND traza.es_registro_ciudadano(organizacion_id)
                AND beneficiario_id IN (
                    SELECT b.id FROM traza.beneficiario b WHERE b.usuario_id = traza.claim_usuario()));
