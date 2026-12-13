# ADR-0002: PostgreSQL en la VPS con permisos por fila y sin borrados

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

TRAZA necesita relaciones entre entidades, consultas geográficas por zona, historial de auditoría y permisos por entidad. Las reglas 4 (nada público es personal), 5 (acceso por autorización) y 6 (todo deja rastro) no pueden depender de que cada ruta filtre bien.

PostgreSQL ofrece permisos por fila (RLS), pero los superusuarios y los roles con `BYPASSRLS` los ignoran, el dueño de la tabla también salvo con `FORCE ROW LEVEL SECURITY`, y `TRUNCATE` no está sujeto a las políticas ([documentación](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)). El borrado necesita barreras propias. El repositorio aún no tiene base de datos ni migraciones.

## Decisión

1. PostgreSQL con la extensión PostGIS, en la VPS y sin puerto público.
2. RLS habilitado y forzado en todas las tablas. La aplicación se conecta con un rol sin superusuario, sin `BYPASSRLS` y sin permisos sobre las tablas. En cada transacción asume el rol de aplicación (`SET LOCAL ROLE`) y fija los claims del usuario, es decir identidad, organización y rol, con `set_config(..., true)`. Las políticas leen esos claims, y el rol y los claims valen solo hasta cerrar la transacción ([SET LOCAL](https://www.postgresql.org/docs/current/sql-set.html), [SET ROLE](https://www.postgresql.org/docs/current/sql-set-role.html)).
3. Las migraciones son archivos SQL numerados por módulo que solo avanzan. Las aplica el CD con un rol administrador distinto del de la aplicación. Deshacer una es escribir otra hacia adelante.
4. Nada se borra: los registros se anulan con fecha, autor y motivo. Un trigger bloquea `DELETE` y `TRUNCATE`, y el rol de la aplicación no tiene permiso `DELETE`.
5. Los agregados públicos se calculan en funciones de la base; el umbral lo fija el [ADR 0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md).
6. Hay un respaldo con `pg_dump` antes de cada migración y uno diario fuera de la VPS. La restauración se prueba en una base aparte antes de cargar datos reales.
7. El documento de identidad se guarda solo como seudónimo HMAC-SHA256, calculado sobre tipo y número normalizados con una llave secreta versionada y separada de la base. Los datos de contacto se cifran por campo.

## Alternativas consideradas

- **Supabase gestionado:** agrega un proveedor y una API REST generada sobre la base ([PostgREST](https://supabase.com/docs/guides/api)) que habría que configurar y auditar, cuando la VPS del equipo ya existe.
- **Permisos solo en la aplicación:** un error en una ruta expondría datos de otra entidad, lo que incumple las reglas 4 y 5.
- **Migraciones con un ORM:** esconden el SQL de las políticas, que es lo que hay que auditar.
- **Hash simple del documento:** hay pocos números posibles, así que quien tenga la base calcula el hash de todos y los revierte en segundos. Con HMAC, sin la llave no se puede revertir ni recalcular.

## Consecuencias

### Positivas
- Un error de filtrado en una ruta no se salta los permisos: la base responde que no. Un error al fijar la identidad sí los afecta, porque las políticas confían en los claims que fija la aplicación; por eso los claims salen de un solo punto del código, con prueba (ver seguimiento).
- El rol de conexión no lee nada por sí mismo, así que un `RESET ROLE` no le da acceso.

### Negativas / Trade-offs
- El equipo administra la base: actualizaciones, respaldos y disco de la VPS.
- Cada política RLS exige más cuidado que filtrar en la aplicación y su propia prueba.
- La base no verifica quién es el usuario: lee lo que la aplicación declara. Un fallo al fijar organización o rol, o una inyección SQL que ejecute `set_config`, entregaría datos de otra entidad sin que la base lo impida.
- El dueño de la tabla puede desactivar un trigger con `ALTER TABLE ... DISABLE TRIGGER` ([documentación](https://www.postgresql.org/docs/current/sql-altertable.html)); por eso el rol administrador se usa solo en el CD.
- Como el documento no se guarda, rotar la llave HMAC exige derivar el seudónimo nuevo del anterior o recalcularlo cuando la persona presente de nuevo su documento.

### Riesgos o acciones de seguimiento
- Antes del primer dato real, escribir las pruebas que intentan romper cada política: una entidad lee registros de otra, un entregador lee una entrega ajena, la aplicación intenta saltarse las políticas.
- Los claims se fijan en un único componente auditado, al abrir cada transacción. Todo SQL va parametrizado, y una prueba comprueba que ninguna ruta puede cambiar los claims a mitad de la transacción ni ejecutar `set_config` con valores que vengan de una petición.
- PostgreSQL advierte que, salvo en casos simples, `pg_dump` no es la opción general para respaldos regulares de producción ([documentación](https://www.postgresql.org/docs/current/app-pgdump.html)). Se acepta para el MVP por su volumen; antes de un piloto con datos reales se evalúa el archivado continuo. `pg_dump` no incluye los roles: se crean con un script versionado.
- Medir la memoria y el disco libres de la VPS antes de instalar PostgreSQL con PostGIS.
- Las llaves HMAC y de cifrado se guardan como secrets ([ADR 0003](./0003-configuracion-y-secretos.md)).
