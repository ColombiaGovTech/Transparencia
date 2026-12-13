# Desarrollo local de TRAZA. Requiere Python 3.11+ y Docker (solo para PostgreSQL).
# Todo es local y con datos ficticios. Nada de aquí borra datos.
#
#   make instalar   crea el entorno virtual e instala dependencias
#   make dev        API con datos simulados JSON (no necesita base)
#   make db-up      levanta PostgreSQL con PostGIS en 127.0.0.1:54340
#   make migrar     aplica las migraciones SQL (núcleo y módulos)
#   make sembrar    carga los mismos JSON simulados en PostgreSQL
#   make test       corre todas las pruebas (las de PostgreSQL se saltan si no hay base)
#   make db-down    detiene la base (conserva el volumen)

SHELL := /bin/bash
# El entorno virtual vive fuera del repositorio (y fuera de OneDrive).
VENV ?= $(HOME)/.venvs/traza
PY := $(VENV)/bin/python
DB_PORT ?= 54340
ADMIN_URL ?= postgresql://traza_admin:traza_admin_local@127.0.0.1:$(DB_PORT)/traza
CONEXION_CLAVE ?= traza_conexion_local
# Servidor donde las pruebas crean y sueltan bases traza_test_*. Cámbielo para usar un
# contenedor propio: make test TEST_ADMIN_URL=postgresql://...:54355/postgres
TEST_ADMIN_URL ?= postgresql://traza_admin:traza_admin_local@127.0.0.1:$(DB_PORT)/postgres
# Con src/appsettings.json (ignorado por git) se usa ese; si no, el de ejemplo.
SETTINGS := $(if $(wildcard src/appsettings.json),appsettings.json,appsettings.example.json)

.PHONY: help instalar dev db-up db-down migrar estado-migraciones sembrar test datos-simulados

help:
	@sed -n '1,13p' Makefile | sed 's/^# \{0,1\}//'

$(PY): src/requirements-dev.txt
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install --quiet --upgrade pip
	$(VENV)/bin/pip install --quiet -r src/requirements-dev.txt

instalar: $(PY)

dev: $(PY)
	cd src && APPSETTINGS_PATH=$(SETTINGS) $(PY) -m uvicorn app.main:app --reload --port 5001

db-up:
	docker compose up -d --wait
	docker compose exec -T db psql -U traza_admin -d traza -v ON_ERROR_STOP=1 < deploy/postgres/roles.sql

db-down:
	docker compose stop

migrar: $(PY)
	cd src && TRAZA_ADMIN_DATABASE_URL='$(ADMIN_URL)' TRAZA_CONEXION_CLAVE='$(CONEXION_CLAVE)' $(PY) -m app.nucleo.migrar

estado-migraciones: $(PY)
	cd src && TRAZA_ADMIN_DATABASE_URL='$(ADMIN_URL)' $(PY) -m app.nucleo.migrar --estado

sembrar: $(PY)
	cd src && TRAZA_ADMIN_DATABASE_URL='$(ADMIN_URL)' $(PY) -m app.nucleo.datos.semilla

test: $(PY)
	cd src && TRAZA_TEST_ADMIN_URL='$(TEST_ADMIN_URL)' $(PY) -m pytest

datos-simulados: $(PY)
	$(PY) scripts/generar_datos_simulados.py
