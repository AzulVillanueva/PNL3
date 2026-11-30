"""Demo por consola: python -m asignacion.cli "Si Ana pasa de 30 a 15 horas esta semana" """

from __future__ import annotations

import sys

from asignacion.agents.grafo import ejecutar


def main() -> None:
    consulta = " ".join(sys.argv[1:]) or "Si Ana pasa de 30 a 15 horas esta semana, ¿podemos cubrir los proyectos?"
    estado = ejecutar(consulta)
    print(f"\nConsulta: {consulta}\n\n{estado['respuesta']}\n")
    for c in estado.get("citas", []):
        print(f"  Fuente: {c['documento']} · {c['seccion']} (v{c['version']})")
    print(f"\nIteraciones de corrección: {estado.get('iteraciones', 0)} · Tiempos: {estado.get('tiempos', {})}")


if __name__ == "__main__":
    main()
