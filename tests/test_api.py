from fastapi.testclient import TestClient


def _cliente(indice):
    from asignacion.api.main import app

    return TestClient(app)


def test_salud(indice):
    assert _cliente(indice).get("/salud").json()["estado"] == "ok"


def test_requiere_clave(indice):
    r = _cliente(indice).post("/simular", json={"consulta": "Ana pasa a 10 horas"})
    assert r.status_code == 401


def test_simular_ok(indice):
    r = _cliente(indice).post("/simular", json={"consulta": "Si Ana pasa de 30 a 15 horas"},
                              headers={"X-API-Key": "clave-test"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["factible"] is True and cuerpo["cambios"] and "tokens_entrada" in cuerpo["metricas"]


def test_valida_largo(indice):
    r = _cliente(indice).post("/simular", json={"consulta": "a" * 1000}, headers={"X-API-Key": "clave-test"})
    assert r.status_code == 422


def test_admin_protegido(indice):
    assert _cliente(indice).post("/admin/reindexar", headers={"X-API-Key": "clave-test"}).status_code == 403
