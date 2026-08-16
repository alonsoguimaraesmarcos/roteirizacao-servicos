"""
Fase 2 da roteirização via OR-Tools: dado o POOL de rotas candidatas gerado
independentemente pela Fase 1 (`routeopt.or_route_generation`) — que por
isso podem se sobrepor (mesma UC em duas rotas) ou cruzar geometricamente
(se viessem a ser atribuídas a duas equipes de mesma natureza) — escolhe o
"mosaico" de rotas que preenche as vagas de equipe:

    - nunca repetindo uma UC entre as rotas escolhidas;
    - nunca cruzando geometricamente duas rotas atribuídas ao MESMO tipo de
      veículo (carro-carro / moto-moto — carro-moto pode cruzar);
    - maximizando o valor total (soma de RE) das rotas escolhidas, até o
      limite de vagas configurado por tipo de equipe.

É um problema de "conjunto independente de peso máximo" (cada rota é um
nó; um conflito de UC ou de cruzamento vira uma aresta proibindo as duas
pontas juntas) com uma restrição extra de contagem por tipo de veículo.
Resolvido com CP-SAT (`ortools.sat.python.cp_model`).
"""
from __future__ import annotations

from typing import Dict, List

from ortools.sat.python import cp_model

from .config import Config
from .geometry import routes_cross
from .routing import Route


def selecionar_mosaico(
    candidatos: List[Route],
    config: Config,
) -> Dict[str, Route]:
    """Retorna um dict {team_id: Route} com a melhor combinação viável de
    rotas candidatas para as vagas de equipe definidas em `config.equipes`.
    Pode devolver MENOS equipes do que o configurado se não houver rotas
    candidatas suficientes sem conflito (nesse caso, prioriza usar o maior
    valor total possível com as vagas que der para preencher, em vez de
    falhar)."""
    equipes_por_tipo: Dict[str, List[str]] = {}
    for team_id, tipo in config.equipes:
        tv = tipo.value if hasattr(tipo, "value") else tipo
        equipes_por_tipo.setdefault(tv, []).append(team_id)

    tipos_unicos = list(equipes_por_tipo.keys())
    n = len(candidatos)
    if n == 0:
        return {}

    model = cp_model.CpModel()
    x = {(r, t): model.NewBoolVar(f"x_{r}_{t}") for r in range(n) for t in tipos_unicos}

    # cada rota candidata é usada em, no máximo, 1 vaga (de 1 tipo)
    for r in range(n):
        model.Add(sum(x[r, t] for t in tipos_unicos) <= 1)

    # nº de rotas escolhidas por tipo não pode passar do nº de equipes daquele tipo
    for t in tipos_unicos:
        model.Add(sum(x[r, t] for r in range(n)) <= len(equipes_por_tipo[t]))

    # nenhuma UC pode aparecer em mais de 1 rota selecionada (de qualquer tipo)
    uc_para_rotas: Dict[object, List[int]] = {}
    for r, rota in enumerate(candidatos):
        for uc in rota.ucs:
            uc_para_rotas.setdefault(uc, []).append(r)
    for uc, rs in uc_para_rotas.items():
        if len(rs) > 1:
            model.Add(sum(x[r, t] for r in rs for t in tipos_unicos) <= 1)

    # 2 rotas que se cruzam geometricamente não podem ser do MESMO tipo ao mesmo tempo
    if config.proibir_cruzamento_mesmo_tipo:
        for i in range(n):
            geom_i = candidatos[i].path or candidatos[i].coords
            for j in range(i + 1, n):
                geom_j = candidatos[j].path or candidatos[j].coords
                if routes_cross(geom_i, geom_j):
                    for t in tipos_unicos:
                        model.Add(x[i, t] + x[j, t] <= 1)

    model.Maximize(
        sum(x[r, t] * int(round(candidatos[r].total_re * 100)) for r in range(n) for t in tipos_unicos)
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = config.or_tools_tempo_limite_mosaico_seg
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ValueError(
            "A Fase 2 (seleção do mosaico) não encontrou nenhuma combinação "
            "viável de rotas dentro do tempo limite. Aumente "
            "'n_rotas_candidatas' (mais opções para combinar) ou "
            "'or_tools_tempo_limite_mosaico_seg'."
        )

    rotas_finais: Dict[str, Route] = {}
    contadores = {t: 0 for t in tipos_unicos}
    for r in range(n):
        for t in tipos_unicos:
            if solver.Value(x[r, t]) == 1:
                team_id = equipes_por_tipo[t][contadores[t]]
                contadores[t] += 1
                rota = candidatos[r]
                rota.team_id = team_id
                rota.vehicle_type = t
                rotas_finais[team_id] = rota

    return rotas_finais
