# Actores y permisos

TRAZA es una sola plataforma con cuatro áreas de trabajo, no cuatro aplicaciones. Los permisos son parte del alcance desde el primer issue, no un detalle posterior.

| Actor | Entra por | Puede | No puede ver |
|---|---|---|---|
| Comerciante (beneficiario) | Web ligera o chat | Registrarse, consultar su QR y sus apoyos, confirmar recepciones | Datos de otros beneficiarios ni de la operación |
| Entidad (alcaldía, fundación, empresa, veedor) | Portal de gestión | Importar datos, revisar coincidencias, ver el puntaje de recepción previa y sus motivos, crear jornadas, asignar entregadores, ver su mapa operativo, según su rol dentro de la entidad | Registros de otras entidades para los que no tiene autorización |
| Entregador | Web móvil | Ver sus entregas asignadas, marcar avance, escanear QR, registrar la entrega | Jornadas o beneficiarios que no le fueron asignados, ni puntajes |
| Ciudadanía | Observatorio público | Consultar mapas y cifras agregadas | Cualquier dato personal, puntajes individuales, ubicación exacta de comerciantes o de entregadores |

## Dónde se atiende cada área

Decisión del equipo (ADR [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md), que reemplaza en esto al [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md)): toda la interfaz va en una sola aplicación en Cloudflare Pages, que llama a la API con CORS y credenciales. El observatorio es un área pública, sin sesión, que solo recibe agregados; las demás áreas exigen sesión en la API.

| Actor | Dónde entra |
|---|---|
| Comerciante | Formulario de registro sin JavaScript, servido por la API, y chat web propio (ADR [0004](../adr/0004-canal-conversacional.md)) |
| Entidad | Área de la entidad, con su mapa operativo |
| Entregador | Área del entregador, en versión web móvil |
| Ciudadanía | Observatorio público en Cloudflare Pages |

## Roles dentro de una entidad

Decisión de producto del 12 de diciembre de 2026 (issue #12). Cada persona de una entidad tiene un solo rol. La base lo lee de su membresía vigente en cada petición y nunca de lo que envía el cliente.

| Rol | Quién lo tiene | Lee lo de su entidad | Escribe lo de su entidad | Solo este rol |
|---|---|---|---|---|
| `admin` | Administrador de la entidad | Sí | Sí | Crea y anula usuarios y entregadores, concede y anula concesiones de lectura y lee la bitácora de su entidad |
| `entidad` | Operador | Sí | Importa, resuelve coincidencias, crea jornadas, asigna entregadores, toma registros ciudadanos y emite el enlace de acceso del comerciante | Nada |
| `consulta` | Veedor | Sí | No | Nada |

`entidad` es a la vez el rol del operador y el tipo de actor de la primera tabla; el contexto dice cuál de los dos es.

## Matriz de acceso por dato

Esta matriz es la decisión de producto del 12 de diciembre de 2026 (issue #12) sobre la tabla anterior y las reglas de los flujos. En la columna Entidad, leer lo de su propia organización es de los tres roles; escribir es de `entidad` y `admin`; `consulta` nunca escribe. Donde una fila dice otra cosa, la fila manda.

| Dato | Comerciante | Entidad | Entregador | Ciudadanía |
|---|---|---|---|---|
| Datos personales del beneficiario | Solo los suyos | Los de su padrón y los registros ciudadanos que tomó. Los del padrón de otra entidad, solo para leer y solo mientras esa entidad le tenga concedida su lectura | Del beneficiario, solo el nombre del negocio y el apoyo de la entrega asignada; ni documento, ni teléfono, ni dirección exacta | No |
| Registro que el comerciante hizo por su cuenta (registro ciudadano) | Los suyos | Ninguno por defecto. Si ya conoce a la persona, solo la señal "posible duplicado" o "posible complemento", sin teléfono, documento ni negocio. Completo únicamente mientras tenga una toma vigente | No | No |
| Aviso de tratamiento de datos y su aceptación | Lee las versiones del aviso y su propia aceptación | Lee las versiones y las aceptaciones de los beneficiarios que ve. La aceptación la registra quien opera, o el propio comerciante cuando se registra por su cuenta | Lee las versiones del aviso, no las aceptaciones | No |
| QR | El suyo | No | Lo escanea; no lo almacena | No |
| Puntaje de recepción previa | No | Sí. Los motivos de su propia entidad, con detalle; los de otra entidad, como una sola línea "evidencia de otra entidad" (ADR [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md)). Nunca por concesión | No | No |
| Coincidencias entre registros | No | Las de sus registros; con registros de otra entidad o del registro ciudadano, solo "posible duplicado" o "posible complemento" (ADR [0006](../adr/0006-conciliacion-de-registros.md)). Nunca por concesión | No | No |
| Jornadas y entregas | Las suyas | Las de su entidad. Nunca por concesión | Las asignadas a él | Solo agregados por zona |
| Ubicación del entregador | No | Durante la jornada, en su mapa operativo | La propia | No |
| Cifras por zona | Sí | Sí | Sí | Sí, con umbral de anonimización (ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md)) |
| Catálogo de ofertas | Sí | Sí | Sí | Sí. Son datos públicos con fuente, sin datos personales; nadie los escribe desde la API (ADR [0016](../adr/0016-catalogo-de-oferta-y-cruce-por-reglas.md)) |
| Aviso de oferta confirmado | Los de su negocio | Los de su entidad; los confirma quien opera la entidad, a su nombre, y solo se anulan | No | No |
| Usuarios y entregadores de la entidad | Su propia membresía | Los de su entidad los lee cualquiera de los tres roles; solo `admin` los crea y los anula | La propia | No |
| Bitácora de la entidad | No | Solo `admin`, y solo la de su organización | No | No |
| Concesión de lectura entre entidades | No | La ven el `admin` de la entidad dueña y el de la receptora; la crea y la anula solo el de la dueña | No | No |

Cada fila de esta matriz se convierte en una política de acceso en la base de datos (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)) y en una prueba automática que intenta romperla.

## Qué hace cumplir cada fila

La política vive en la base y el backend JSON la emula con las mismas reglas (`src/app/nucleo/datos/politicas.py`). Las pruebas de contrato corren contra los dos backends; las que ejercen una simulación de otro módulo corren solo sobre JSON y así se indica. Cada prueba se cita con el archivo de `src/tests/` y el nombre de su función. Una fila sin prueba lo dice.

| Fila | Barrera en la base | Pruebas |
|---|---|---|
| Sin sesión y aislamiento entre entidades (toda tabla) | RLS forzado, claims fijados por la sesión y filtro por `claim_organizacion()` en cada política de lectura y de escritura; `traza.proteger_tabla()` en toda tabla nueva | `test_postgres.py`: `test_toda_tabla_tiene_rls_forzado_triggers_anti_borrado_y_permisos_minimos`, `test_con_set_role_pero_sin_claims_no_se_ve_ninguna_fila`, `test_el_rol_publico_no_lee_ninguna_tabla_ni_con_claims`. `test_claims.py`: `test_sin_claims_cada_tabla_del_dominio_da_cero_filas_en_los_dos_backends`. `test_contrato_datos.py`: `test_una_entidad_nunca_ve_filas_de_otra`, `test_una_entidad_no_escribe_en_otra_organizacion`, `test_quien_no_puede_escribir_no_se_entera_de_que_existe`. `test_matriz_acceso.py`: `test_ca2_la_base_devuelve_cero_filas_de_la_otra_entidad`, `test_matriz_la_base_rechaza_el_insert_directo_donde_no_corresponde` (INSERT por SQL directo en cada tabla escribible), `test_toda_tabla_del_esquema_tiene_su_fila_en_la_matriz` (una tabla nueva sin su fila y sus tres intentos deja el CI en rojo) |
| Roles de la entidad | `traza.es_de_entidad()` (leen los tres roles) y `traza.opera_su_organizacion()` (escriben `entidad` y `admin`); políticas restrictivas `consulta_no_inserta` y `consulta_no_actualiza`, que `proteger_tabla()` pone en toda tabla de modo normal; `entregador_insertar` y `usuario_organizacion_insertar` solo para `admin` | `test_rol_consulta.py`: `test_consulta_lee_lo_mismo_que_el_operador_de_su_organizacion`, `test_consulta_no_actualiza_ni_anula_nada`, `test_consulta_no_importa_ni_crea_jornadas_y_el_operador_si`, `test_solo_el_admin_crea_usuarios_y_entregadores`, `test_consulta_no_emite_enlaces_de_acceso_y_el_operador_si`, `test_toda_tabla_de_modo_normal_tiene_la_restrictiva_de_consulta`, `test_una_tabla_nueva_nace_con_la_restrictiva` |
| Datos personales del beneficiario | `beneficiario_ver` (su organización y el propio comerciante), `beneficiario_insertar` y `beneficiario_actualizar`; el entregador no tiene política sobre `beneficiario` ni sobre `negocio` | `test_matriz_acceso.py`: `test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron`, `test_ca4_cada_comerciante_ve_solo_su_beneficiario_y_no_lo_escribe`, `test_matriz_datos_personales_el_entregador_no_ve_documento_telefono_ni_direccion`, `test_matriz_datos_personales_quien_no_opera_no_ve_el_registro_de_ayuda_ni_su_direccion`, `test_matriz_la_ciudadania_no_lee_ninguna_fila`. `test_entregas_jornada.py` (solo JSON): `test_el_entregador_ve_solo_lo_suyo_con_negocio_y_apoyo_sin_puntajes` |
| Registro ciudadano | `beneficiario_ver_tomado`, `negocio_ver_tomado` y las políticas de `toma_registro`: lo ve solo la entidad con una toma vigente, y la toma se anula sin borrar; `beneficiario_insertar_propio` y `negocio_insertar_propio` para el registro del propio comerciante | `test_postgres.py`: `test_en_la_base_una_entidad_no_lee_un_registro_ciudadano_que_no_tomo`, `test_en_la_base_anular_la_toma_quita_la_vista_y_no_borra_nada`, `test_en_la_base_las_tomas_no_se_falsean_ni_se_editan`, `test_en_la_base_una_entidad_ajena_no_anula_ni_ve_la_toma_de_otra`. `test_politicas_registro_y_entrega.py`: `test_ninguna_entidad_ve_un_registro_ciudadano_por_defecto`, `test_la_entidad_que_toma_el_registro_lo_ve_completo_sin_poder_escribirlo`, `test_nadie_mas_ve_el_registro_de_un_comerciante`, `test_una_toma_solo_la_hace_una_entidad_a_su_nombre_y_sobre_un_registro_ciudadano`, `test_el_comerciante_no_registra_a_otro_ni_en_otra_organizacion`. `test_simulacion_ingesta_conciliacion.py` (solo JSON): `test_la_entidad_ve_un_registro_ciudadano_solo_como_posible_duplicado_o_complemento` |
| Aviso de tratamiento y aceptación | `aviso_tratamiento_ver` (toda sesión autenticada, sin política de escritura); `aceptacion_aviso_ver`, `aceptacion_aviso_ver_propia` y `aceptacion_aviso_ver_tomada`; inserción por quien opera la organización o por el propio comerciante en el registro ciudadano; disparadores que fijan lo aceptado | `test_datos_personales.py`: `test_cualquier_sesion_autenticada_lee_los_avisos_y_la_ciudadania_no`, `test_la_aplicacion_no_publica_ni_cambia_versiones_del_aviso`, `test_quien_solo_lee_o_es_de_otra_organizacion_no_registra_aceptaciones`, `test_el_comerciante_sin_organizacion_guarda_su_registro_con_su_aceptacion`, `test_nadie_ve_la_aceptacion_de_un_registro_ciudadano_hasta_que_una_entidad_lo_toma`, `test_la_base_rechaza_cambiar_una_aceptacion_aunque_se_salte_el_repositorio`, `test_la_base_no_deja_firmar_una_anulacion_con_otro_nombre_ni_reescribir_la_aceptacion`. `test_matriz_acceso.py`: `test_matriz_aviso_toda_sesion_lee_las_versiones_y_la_ciudadania_ninguna`, `test_matriz_aviso_nadie_publica_ni_cambia_una_version_desde_la_aplicacion`, `test_matriz_aceptacion_la_ve_quien_ve_al_beneficiario_y_nadie_mas`, `test_matriz_aceptacion_solo_la_registra_quien_opera_el_padron_del_beneficiario`, `test_matriz_aceptacion_no_se_edita_y_solo_la_anula_su_entidad` |
| QR | `identificador_qr_ver`, `identificador_qr_insertar` e `identificador_qr_actualizar`, solo del comerciante dueño; el entregador resuelve el código de su entrega por una función con permisos propios, sin leer la tabla | `test_identificador_qr.py`: `test_el_comerciante_ve_su_qr_y_nadie_mas`, `test_nadie_mas_crea_ni_revoca_un_qr`, `test_el_comerciante_no_crea_el_qr_de_otro_beneficiario`, `test_el_entregador_resuelve_un_qr_vigente_y_nadie_mas`, `test_la_aplicacion_no_lee_la_tabla_saltandose_la_politica`, `test_con_sql_directo_el_comerciante_no_cambia_columnas_ni_suplanta_al_autor` |
| Puntaje de recepción previa | Sin tabla ni política: el módulo guarda su estado en la simulación en memoria (issue #17) | `test_simulacion_puntaje_entregas.py` (solo JSON): `test_el_puntaje_solo_lo_ven_las_entidades_autorizadas`, `test_la_evidencia_de_otra_entidad_suma_pero_no_revela_nada`, `test_la_lista_de_un_entregador_son_solo_sus_entregas_sin_puntaje`. `test_cruce.py` (solo JSON): `test_el_factor_de_otras_entidades_es_solo_un_numero`. Sin prueba contra la base: no hay tabla |
| Coincidencias entre registros | Sin tabla ni política: el motor existe, pero el estado se guarda en la simulación (issue #16) | `test_simulacion_ingesta_conciliacion.py` (solo JSON): `test_otra_entidad_no_ve_ni_resuelve_las_coincidencias_ajenas`, `test_clasificar_cruce_devuelve_solo_la_clase`. `test_conciliacion_motor.py`: `test_el_cruce_entre_entidades_solo_da_la_clase`. Sin prueba contra la base: no hay tabla |
| Jornadas y entregas | `programa_ver`, `jornada_ver`, `entrega_ver` (la entidad, las de su organización; el entregador, solo las que le asignaron) y `entrega_actualizar_entregador` con su disparador, que limita al entregador a cambiar el estado de su entrega, solo de asignada a en camino y de en camino a reportada | `test_matriz_acceso.py`: `test_matriz_jornadas_y_entregas_la_entidad_solo_las_suyas`, `test_matriz_jornadas_y_entregas_el_entregador_no_crea_ni_asigna`, `test_ca3_un_entregador_no_lee_ni_modifica_la_entrega_de_otro`, `test_ca3_la_base_rechaza_al_entregador_que_toca_la_entrega_de_otro`, `test_ca3_por_la_api_el_entregador_solo_recibe_su_entrega`, `test_ca4_el_comerciante_no_lee_datos_de_la_operacion`. `test_politicas_registro_y_entrega.py`: `test_el_entregador_no_toca_entregas_ajenas`, `test_el_entregador_no_salta_estados_ni_confirma`, `test_el_entregador_no_cambia_otra_columna_ni_anula`. La lectura de las entregas por el comerciante tiene su prueba marcada `xfail` estricta, en `test_matriz_acceso.py`: `test_matriz_jornadas_y_entregas_el_comerciante_ve_las_suyas` |
| Ubicación del entregador | Sin tabla ni dato en el MVP actual (issue #21) | Sin prueba |
| Cifras por zona | `zona_ver` para toda sesión y ninguna política de escritura; el umbral de 5 personas lo aplica el cálculo del observatorio | `test_matriz_acceso.py`: `test_matriz_cifras_por_zona_las_lee_cualquier_sesion_y_nadie_las_escribe`. `test_contrato_datos.py`: `test_las_zonas_las_lee_cualquiera_con_sesion_y_nadie_las_escribe`. El umbral, sobre el cálculo simulado (solo JSON), en `test_simulacion_observatorio.py`: `test_una_zona_publica_su_cifra_solo_con_cinco_o_mas_personas_y_el_cero_se_publica`, `test_el_verificador_atrapa_la_reidentificacion_por_diferencia_y_los_datos_personales` |
| Catálogo de ofertas y avisos de oferta | `oferta_ver` para cualquier sesión de la aplicación, con o sin claims, y ninguna política de escritura; `aviso_oferta_ver` (la entidad dueña), `aviso_oferta_ver_propio` (el comerciante del negocio), `aviso_oferta_insertar` y `aviso_oferta_anular` solo para quien opera la entidad, con disparador que deja el aviso sin cambios salvo su anulación | `test_matriz_acceso.py`: `test_matriz_oferta_la_lee_cualquiera_y_nadie_la_escribe`, `test_matriz_aviso_oferta_lo_ven_la_entidad_duena_y_el_comerciante_del_negocio`, `test_matriz_aviso_oferta_solo_lo_confirma_quien_opera_la_entidad_a_su_nombre`, `test_matriz_aviso_oferta_solo_lo_anula_quien_opera_la_entidad_y_no_cambia` |
| Usuarios y entregadores de la entidad | `usuario_organizacion_ver`, `usuario_organizacion_insertar` y `usuario_organizacion_actualizar`; `entregador_ver`, `entregador_insertar` y `entregador_actualizar`; escribir es solo del `admin` de la propia organización | `test_contrato_datos.py`: `test_solo_el_admin_modifica_los_usuarios_de_su_organizacion`. `test_rol_consulta.py`: `test_solo_el_admin_crea_usuarios_y_entregadores`, `test_el_admin_crea_usuarios_y_entregadores_de_su_organizacion`. `test_matriz_acceso.py`: `test_matriz_un_admin_no_modifica_ni_anula_usuarios_de_otra_entidad` |
| Bitácora de la entidad | `auditoria_ver` solo para `admin` y su organización; `auditoria_insertar` para cualquier sesión, con quién y organización fijados por el disparador a partir de los claims; solo inserción | `test_contrato_datos.py`: `test_cada_organizacion_ve_solo_su_auditoria_y_solo_un_administrador`, `test_solo_el_modulo_auditoria_consulta_la_bitacora`. `test_matriz_acceso.py`: `test_matriz_la_bitacora_de_una_entidad_solo_la_lee_su_admin`, `test_ca11_el_repositorio_no_ofrece_via_para_cambiar_la_auditoria`. `test_postgres.py`: `test_la_auditoria_solo_admite_inserciones` |
| Concesión de lectura entre entidades | Tabla `concesion` con `concesion_ver`, `concesion_insertar` y `concesion_anular` solo para el `admin`; disparador que fija los términos; función `traza.tiene_concesion()` dentro de la política `beneficiario_ver`; `traza.organizaciones_receptoras()` para escoger a quién conceder | `test_concesiones.py`: `test_sin_concesion_b_no_lee_el_padron_de_a`, `test_con_concesion_vigente_b_lee_el_padron_de_a_ademas_del_suyo`, `test_b_nunca_escribe_en_el_padron_de_a`, `test_b_no_ve_nada_mas_de_a_ni_puntajes_ni_jornadas_ni_coincidencias`, `test_vencida_b_obtiene_cero_filas_del_padron_de_a`, `test_anulada_b_obtiene_cero_filas_y_la_anulacion_deja_fecha_autor_y_motivo`, `test_si_se_anula_una_de_las_organizaciones_la_concesion_deja_de_valer`, `test_solo_el_admin_concede`, `test_la_concesion_no_da_acceso_a_una_tercera_entidad_ni_se_encadena`, `test_las_politicas_de_la_tabla_de_concesiones_resisten_sql_directo`, `test_solo_la_politica_de_beneficiario_consulta_la_concesion`. `test_concesiones_http.py`: `test_conceder_leer_anular_y_ver_que_deja_de_leer`, `test_solo_el_admin_concede`. `test_matriz_acceso.py`: `test_matriz_concesion_la_ven_solo_los_admin_de_las_dos_entidades`, `test_matriz_concesion_solo_la_da_el_admin_de_la_duena_a_su_nombre`, `test_matriz_concesion_solo_la_anula_el_admin_de_la_duena_y_no_cambia_sus_terminos` |

## Toma de un registro ciudadano

Lo que un comerciante registra por su cuenta, por la web o por el chat, queda en una organización propia, el registro ciudadano, y no en el padrón de ninguna entidad. Ninguna entidad lo ve por defecto. Una entidad que ya conoce a esa persona recibe del módulo de conciliación una señal, sin datos personales, de que existe un registro que podría ser el mismo. Si quiere verlo completo, una persona de la entidad con rol entidad o admin lo toma e indica por qué.

- La toma queda registrada con quién la hizo, cuándo y por qué, y se audita. Desde ese momento solo esa entidad ve el beneficiario y su negocio, sin poder modificarlos.
- Anular la toma devuelve el registro a la reserva: la entidad deja de verlo y la fila de la toma queda con `anulado_en`, `anulado_por` y `anulado_motivo`. Nada se borra.
- La cuenta del comerciante pasa a la entidad: su membresía en el registro ciudadano se anula con el motivo "tomado por" y el nombre de la entidad, y se crea una vigente en la entidad, que así puede emitirle el enlace de acceso. Si otra entidad toma el mismo registro después, solo gana la vista.
- La política vive en la base, con una prueba que intenta romperla: una entidad que no tomó el registro no puede leer sus datos personales, y nadie toma un registro a nombre de otra persona ni de otra entidad.

Las funciones, las tablas y las pruebas están en [contratos.md](../desarrollo/contratos.md).

## Concesión de lectura entre entidades

Una entidad puede concederle a otra la lectura de los datos personales de su propio padrón. Decisión de producto del 12 de diciembre de 2026, comentada en el issue #12.

- La concede el administrador de la entidad dueña del padrón. Ningún otro rol la da ni la anula; el administrador de la entidad receptora la ve, sin poder cambiarla. Para escoger a quién concederla, el administrador recibe una lista con el identificador, el nombre y el tipo de las demás entidades vigentes, sin el registro ciudadano.
- Cubre los datos personales de ese padrón, hoy los beneficiarios. No incluye sus negocios, los registros de ayuda que importó, los puntajes, las coincidencias, las jornadas ni las entregas, que siguen siendo de cada entidad. La receptora nunca escribe en el padrón ajeno.
- Leen con ella los usuarios de la receptora con rol entidad, admin o consulta. El entregador y el comerciante de la receptora no.
- Vence siempre: 30 días si no se indica otro plazo, con un tope de un año. El plazo por defecto se configura en `seguridad.acceso.vigencia_concesion_dias`.
- Se anula con fecha, autor y motivo, y la receptora deja de leer en la siguiente petición. Vencida o anulada, la receptora obtiene cero filas, y lo mismo pasa si se anula cualquiera de las dos organizaciones. Nada se borra.
- Hay una sola concesión sin anular por pareja de entidades. No se encadena: la receptora solo concede lo de su propio padrón, no lo que recibió.
- Cada consulta del padrón concedido deja una entrada de bitácora con quién consultó, qué beneficiarios (por identificador interno) y cuándo, sin copiar el dato. La bitácora la ve el administrador de la organización de quien consultó; la entidad dueña no ve en la suya quién leyó su padrón.
- Con la concesión vigente, quien lee el padrón ajeno también puede pedir el contacto descifrado de un beneficiario concedido (`identidad.consultar_contacto`); la bitácora lo registra con el motivo `concesion`. Si la concesión debe cubrir ese contacto o solo la existencia de las personas del padrón es una decisión de producto abierta (ver el PR de las concesiones).
- Las funciones con las que el resto de módulos recorre el padrón (`listar_beneficiarios`, `obtener_beneficiario`) entregan solo el padrón propio. La concesión no mete a las personas de otra entidad en las coincidencias, el puntaje ni las jornadas de la receptora.

La política vive en la base, con una prueba que intenta romperla: una entidad sin concesión no lee el padrón de otra, una concesión vencida o anulada no abre nada, y la tabla de concesiones no se puede fechar ni anular a nombre de otra persona ni siquiera con SQL escrito a mano. Las funciones, las tablas y las rutas están en [contratos.md](../desarrollo/contratos.md).

## Alcance de la implementación vigente

La matriz dice qué debe ocurrir. Estos son los puntos en los que la implementación de hoy cubre menos que la matriz, según las pruebas del apartado anterior.

- El comerciante todavía no lee las entregas que son suyas: `entrega_ver` solo cubre a la entidad y al entregador asignado.
- La vista del entregador con el nombre del negocio y el apoyo sale de `entregas.mis_entregas`, que usa una simulación de función con permisos propios. En PostgreSQL el entregador no lee `negocio`, `jornada` ni `programa`.
- El puntaje y las coincidencias no tienen tabla en la base. Sus reglas de visibilidad se prueban sobre la simulación en memoria.
- La ubicación del entregador no existe como dato en el MVP actual.
- El umbral de 5 personas de las cifras públicas se prueba sobre el cálculo simulado del observatorio, no sobre un cálculo en la base.
- Mientras el QR simulado de identidad siga montado (issue #24), una entidad puede emitirlo por las rutas de identidad. El QR real, el de la tabla `identificador_qr`, solo lo ve y lo crea su comerciante.
- La concesión cubre la tabla `beneficiario`. Los registros de ayuda que una entidad importó, con su dirección y su contacto cifrado, no se abren por concesión.

Los límites que el equipo aceptó antes de cargar datos reales se llevan en el issue #43.
