# Pruebas en local sin tocar la base compartida

Varias personas y pestañas de agentes trabajan a la vez sobre este repositorio. La base `traza-db` (127.0.0.1:54340) es compartida: quien la use para correr pruebas le deja bases `traza_test_*` a los demás, y nadie puede borrarlas sin visto bueno. Por eso cada quien prueba PostgreSQL contra su propio contenedor, o no lo prueba en local y deja que lo haga el CI.

## Las dos formas de correr la suite

| Quiero | Comando, desde la raíz | Qué pasa con PostgreSQL |
|---|---|---|
| Probar rápido, sin base | `cd src && TRAZA_TEST_ADMIN_URL="postgresql://x:y@127.0.0.1:1/postgres" ~/.venvs/traza/bin/python -m pytest` | Las pruebas de PostgreSQL y RLS se saltan con su motivo; todo lo demás corre contra el backend JSON |
| Probar también PostgreSQL | `make test TEST_ADMIN_URL=postgresql://traza_admin:traza_admin_local@127.0.0.1:PUERTO/postgres` | Corren contra el contenedor propio del puerto indicado |

La URL a un puerto sin servidor (`127.0.0.1:1`) hace que la conexión falle al instante y las pruebas de PostgreSQL se salten. Se fija de forma explícita porque `make test` sin `TEST_ADMIN_URL` usa por defecto el 54340 (`Makefile`, `TEST_ADMIN_URL ?=`), y porque el valor por defecto de `src/tests/conftest.py` debe comprobarse antes de confiar en él (ver al final).

## Contenedor propio

Uno por persona o por pestaña, cada uno en su puerto. Los de la noche del 12 de diciembre usan el 54351 (carril 3), el 54352 (carril 4), el 54354 (integración) y el 54355 (identidad); antes de elegir uno, `docker ps` muestra los ocupados.

```bash
NOMBRE=traza-mio-pg   # nombre propio, nunca traza-db
PUERTO=54356          # libre según docker ps
docker run -d --name "$NOMBRE" \
  -e POSTGRES_USER=traza_admin -e POSTGRES_PASSWORD=traza_admin_local -e POSTGRES_DB=traza \
  -p 127.0.0.1:$PUERTO:5432 imresamu/postgis:17-3.6.1-bookworm postgres -c log_statement=none
docker exec "$NOMBRE" pg_isready -U traza_admin -d traza        # repetir hasta "accepting connections"
docker exec -i "$NOMBRE" psql -q -U traza_admin -d traza -v ON_ERROR_STOP=1 < deploy/postgres/roles.sql
make test TEST_ADMIN_URL=postgresql://traza_admin:traza_admin_local@127.0.0.1:$PUERTO/postgres
```

No sirve `docker compose up` con otro puerto: `docker-compose.yml` fija `container_name: traza-db`, así que con el mismo proyecto recrea la base compartida y con otro choca por el nombre. La imagen es la del `docker-compose.yml`; en un equipo amd64 vale también `postgis/postgis:17-3.6`. Los roles de `deploy/postgres/roles.sql` se aplican una vez por contenedor, como hace `make db-up`.

Cuando termine, `docker stop "$NOMBRE"` lo detiene y conserva sus datos ficticios; borrarlo es decisión de su dueño.

## Por qué el CI no permite saltarlas

En el CI la variable `CI` está definida, y ahí la ausencia de `TRAZA_TEST_ADMIN_URL` hace fallar las pruebas de PostgreSQL en lugar de saltarlas (`servidor_pg` en `src/tests/conftest.py`). Así el CI no pierde cobertura en silencio: `ci-api.yml` levanta su propio PostGIS como servicio y fija `TRAZA_TEST_ADMIN_URL` y `TRAZA_TEST_OWNER_URL`. Saltar PostgreSQL en local es aceptable porque el CI siempre lo corre antes de fusionar.

## Migraciones que chocan con main

Antes de abrir un PR con migraciones, `git fetch origin` y correr:

```bash
cd src && TRAZA_TEST_ADMIN_URL="postgresql://x:y@127.0.0.1:1/postgres" \
  ~/.venvs/traza/bin/python -m pytest tests/test_migraciones_reglas.py tests/test_migraciones_contra_main.py
```

`test_migraciones_reglas.py` falla si dos migraciones de una misma carpeta (`src/db/migraciones` o `src/app/modulos/MODULO/migraciones`) comparten número dentro de la rama. `test_migraciones_contra_main.py` compara la rama con `origin/main`: toda migración que la rama agrega debe llevar un número mayor que la última de su carpeta en main. La segunda detecta el caso que rompió main el 12 de diciembre a las 22:15, cuando dos ramas cortadas por separado trajeron cada una su `0006` al núcleo. Las dos corren sin base; la segunda se salta si el clon no tiene `origin/main`.

## La regla

Nadie apunta pruebas a `traza-db` (54340) ni borra sus bases `traza_test_*`. Para comprobar adónde iría una corrida sin la variable:

```bash
cd src && env -u TRAZA_TEST_ADMIN_URL ~/.venvs/traza/bin/python -c "import tests.conftest as c; print(c.URL_SERVIDOR)"
```

Debe imprimir `None`. Si imprime una URL con el puerto 54340, la corrida sin variable iría a la base compartida.
