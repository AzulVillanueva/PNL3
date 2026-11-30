from asignacion.features.chunking import chunkear, texto_para_embedding

DOC = """---
documento: Política
version: 2
vigente: true
reemplaza: Política v1
participantes: [E01, E02]
---
# Política

## R-04 Antigüedad
Texto de la regla.
"""


def test_chunk_hereda_metadatos_del_documento():
    (c,) = chunkear(DOC, "reglas/p.md")
    md = c["metadata"]
    assert md["regla_id"] == "R-04" and md["version"] == 2 and md["vigente"] is True
    assert md["participantes"] == "|E01|E02|" and md["archivo"] == "reglas/p.md"


def test_embedding_enriquecido_incluye_documento_y_seccion():
    (c,) = chunkear(DOC, "reglas/p.md")
    assert texto_para_embedding(c, True).startswith("[Política | R-04 Antigüedad]")
    assert texto_para_embedding(c, False) == c["texto"]


def test_filtra_reglas_vigentes_y_trae_version_relacionada(indice):
    from asignacion.rag.retriever import Retriever

    r = Retriever()
    chunks = r.buscar_reglas("persona con poca antigüedad en un proyecto crítico", k=3)
    vigentes = [c for c in chunks if c["metadata"]["vigente"]]
    assert vigentes[0]["metadata"]["regla_id"] == "R-04"
    relacionadas = [c for c in chunks if not c["metadata"]["vigente"]]
    assert relacionadas and all("relacionada_con" in c for c in relacionadas)


def test_evidencia_filtrada_por_persona(indice):
    from asignacion.rag.retriever import Retriever

    ev = Retriever().buscar_evidencia("experiencia", ["E01"])
    assert ev and all(c["metadata"].get("persona_id") == "E01" or "|E01|" in c["metadata"].get("participantes", "")
                      for c in ev)
