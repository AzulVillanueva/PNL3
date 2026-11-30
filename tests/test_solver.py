from asignacion.data.cargar import cargar_asignacion_base, cargar_personas, cargar_proyectos_activos
from asignacion.motor.solver import comparar, resolver
from asignacion.schemas import Exclusion


def _ctx():
    return cargar_personas(), cargar_proyectos_activos(), cargar_asignacion_base()


def test_plan_base_es_factible_y_respeta_disponibilidad():
    personas, proyectos, base = _ctx()
    res = resolver(personas, proyectos, base)
    assert res.factible and not res.cambios  # sin cambios, el plan vigente es el óptimo
    for p in personas:
        assert sum(a.horas for a in res.asignaciones if a.persona_id == p.id) <= p.horas_semanales


def test_reducir_horas_reasigna_sin_superar_la_nueva_disponibilidad():
    personas, proyectos, base = _ctx()
    res = resolver(personas, proyectos, base, disponibilidad={"E01": 15})
    assert sum(a.horas for a in res.asignaciones if a.persona_id == "E01") <= 15
    assert res.cambios


def test_respeta_maximo_de_proyectos_y_minimo_de_horas():
    personas, proyectos, base = _ctx()
    res = resolver(personas, proyectos, base, disponibilidad={"E01": 0, "E12": 0})
    por_persona: dict[str, dict[str, int]] = {}
    for a in res.asignaciones:
        por_persona.setdefault(a.persona_id, {}).setdefault(a.proyecto_id, 0)
        por_persona[a.persona_id][a.proyecto_id] += a.horas
    for proyectos_p in por_persona.values():
        assert len(proyectos_p) <= 3
        assert all(h >= 4 for h in proyectos_p.values())


def test_exclusiones_se_respetan():
    personas, proyectos, base = _ctx()
    criticos = [j.id for j in proyectos if j.critico]
    excl = [Exclusion(persona_id="E25", proyecto_id=j) for j in criticos]
    res = resolver(personas, proyectos, base, disponibilidad={"E01": 0}, exclusiones=excl)
    assert not any(a.persona_id == "E25" and a.proyecto_id in criticos for a in res.asignaciones)


def test_ausencias_multiples_generan_deficit_explicito():
    personas, proyectos, base = _ctx()
    res = resolver(personas, proyectos, base, disponibilidad={"E01": 0, "E12": 0, "E15": 0, "E25": 0})
    assert not res.factible and any(f.habilidad == "ml" for f in res.faltantes)


def test_comparar_detecta_diferencias():
    _, _, base = _ctx()
    assert comparar(base, base) == []
