# Calidad de ms10 en local. Lo mismo corre en GitHub Actions en los PR hacia
# main (.github/workflows/calidad.yml).
#   make calidad       compileall + Ruff + Pylint + pruebas con cobertura >= 80 %
#   make lint          solo compilación y linters (Ruff + Pylint)
#   make pruebas       pruebas con cobertura
#   make integracion   colección Postman contra un ms10 ya levantado (MS10_URL)

PY ?= python
MS10_URL ?= http://localhost:8110

.PHONY: calidad lint compile ruff pylint pruebas integracion

calidad: lint pruebas

lint: compile ruff pylint

compile:
	$(PY) -m compileall -q config reportes

ruff:
	$(PY) -m ruff check .

pylint:
	$(PY) -m pylint config reportes --ignore=tests,migrations

pruebas:
	$(PY) -m coverage run manage.py test
	$(PY) -m coverage report

integracion:
	npx -y newman run postman/ms10-reportes.postman_collection.json --env-var baseUrl=$(MS10_URL)
