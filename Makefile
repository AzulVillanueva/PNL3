PY ?= python

.PHONY: install datos ingesta api test eval lint todo

install:          ## Instala dependencias y el paquete en modo editable
	$(PY) -m pip install -r requirements.txt && $(PY) -m pip install -e .

datos:            ## Genera los datos sintéticos (personas, proyectos, reglas, perfiles, historial)
	$(PY) -m asignacion.data.generar_sinteticos

ingesta:          ## Parsea, chunkea con metadatos e indexa el corpus en la base vectorial
	$(PY) -m asignacion.rag.ingesta

api:              ## Levanta la API en http://localhost:8000 (docs en /docs)
	uvicorn asignacion.api.main:app --reload --port 8000

test:             ## Ejecuta las pruebas unitarias y de integración
	$(PY) -m pytest -q

eval:             ## Corre la evaluación y guarda el reporte en reports/
	$(PY) -m asignacion.evaluacion.ejecutar

lint:
	ruff check src tests

todo: datos ingesta test eval
