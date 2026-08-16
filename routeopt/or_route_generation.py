"""
Fase 1 da roteirização via OR-Tools: para cada UC-semente candidata, resolve
a MELHOR rota individual partindo dela — quais UCs visitar (0 ou mais) e em
que ordem — usando o solver de roteamento do OR-Tools
(`ortools.constraint_solver.routing`), com o objetivo:

    maximizar RE_total  -  custo_por_km * km_percorridos

sujeito a:
    - no máximo w paradas (capacidade `max_servicos_por_equipe`, contando a
      própria semente);
    - no máximo y km percorridos (`max_km_por_equipe`);
    - a rota é ABERTA (não precisa voltar à semente) — modelada com um nó
      virtual de "fim de rota" com custo zero de chegada, para o qual toda
      rota converge sem obrigação de retorno.

Cada UC candidata (fora a semente, que é sempre visitada) é OPCIONAL: o
solver decide visitá-la ou não, pagando como "penalidade" o próprio RE dela
se optar por não visitar — isso é o padrão de modelagem de
"orienteering"/"prize-collecting VRP" em OR-Tools (`RoutingModel.AddDisjunction`).

Cada rota aqui é gerada de forma INDEPENDENTE das demais (um solve por
semente) — por isso, duas rotas candidatas podem "brigar" pela mesma UC de
alto valor, ou (se as equipes forem de mesma natureza) cruzar uma na outra.
Esse conflito é resolvido depois, na Fase 2
(`routeopt.or_mosaic_selection.selecionar_mosaico`), que escolhe uma
combinação de rotas sem sobreposição.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .config import Config
from .distances import DistanceProvider, HaversineDistanceProvider
from .routing import Route
from .seeds import SeedCandidate


def _candidatos_no_orcamento(
    df_disponivel: pd.DataFrame,
    seed_idx,
    seed_coord,
    y_km: float,
    max_candidatos: int,
) -> pd.DataFrame:
    """Subconjunto de UCs que POSSIVELMENTE cabem numa rota partindo da
    semente: distância em linha reta até a semente <= y km (condição
    necessária, já que a distância real de percurso é sempre >= a reta —
    ver `seeds.py`), limitado às `max_candidatos` mais próximas por
    desempenho do solver."""
    hav = HaversineDistanceProvider()
    outros = df_disponivel[df_disponivel.index != seed_idx]
    d = outros.apply(lambda r: hav.distance(seed_coord, (r["LAT"], r["LONG"])), axis=1)
    dentro = outros[d <= y_km].copy()
    dentro["_d_semente"] = d[d <= y_km]
    dentro = dentro.sort_values("_d_semente").head(max_candidatos)
    return dentro.drop(columns=["_d_semente"])


def _matriz_distancias_m(pontos: List, distance_provider: DistanceProvider, y_km: float) -> np.ndarray:
    """Matriz de distância real (metros, inteiro) entre todos os pares de
    `pontos` (semente + candidatas), exigida pelo OR-Tools. Uma matriz NxN
    por pares ingênua faria N² chamadas a `distance_provider.distance(...)`
    — cara em qualquer provider "de verdade" (um Dijkstra do zero no
    `RoadNetworkDistanceProvider`, ou uma requisição HTTP no
    `LiveOSMDistanceProvider`) — o que fica lento (ou, no caso da API ao
    vivo, estoura o rate limit) rápido. Duas otimizações, verificadas via
    duck-typing, na ordem de preferência:

    1. `matriz_em_lote_m` (ver `distances.LiveOSMDistanceProvider`): a
       matriz inteira resolvida numa ÚNICA requisição ao serviço de TABELA
       do OSRM, em vez de uma por par.
    2. `single_source` + `snap` (ver `distances.RoadNetworkDistanceProvider`):
       1 Dijkstra por LINHA (origem = pontos[i], limitado a `y_km`),
       preenchendo a linha inteira com lookups O(1) no dicionário
       resultante — N Dijkstras em vez de N², o mesmo truque já usado em
       `seeds.py` e `multi_team.py`.

    Sem nenhuma das duas, cai para o laço ingênuo de N² chamadas a
    `distance()` (ok para `HaversineDistanceProvider`, que não tem custo de
    rede/grafo)."""
    n = len(pontos)
    sem_caminho_m = int(y_km * 1000) + 1  # sentinela: "fora do orçamento" (nunca usável)

    tem_matriz_em_lote = hasattr(distance_provider, "matriz_em_lote_m")
    if tem_matriz_em_lote:
        return distance_provider.matriz_em_lote_m(pontos, y_km)

    dist_m = np.zeros((n, n), dtype=np.int64)
    tem_single_source = hasattr(distance_provider, "single_source") and hasattr(distance_provider, "snap")
    if tem_single_source:
        nodes = [distance_provider.snap(p) for p in pontos]
        for i in range(n):
            dist_nos, _ = distance_provider.single_source(pontos[i], cutoff_km=y_km)
            for j in range(n):
                if i == j:
                    continue
                dist_m[i][j] = dist_nos.get(nodes[j], sem_caminho_m)
    else:
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                dist_m[i][j] = int(round(distance_provider.distance(pontos[i], pontos[j]) * 1000))

    return dist_m


def gerar_rota_candidata(
    seed_row: pd.Series,
    df_candidatos: pd.DataFrame,
    distance_provider: DistanceProvider,
    config: Config,
) -> Route:
    """Resolve, com o OR-Tools, a melhor rota partindo de `seed_row`,
    escolhendo quais UCs de `df_candidatos` visitar. Sempre retorna uma
    `Route` válida — na pior hipótese (solver sem solução dentro do tempo
    limite, ou sem candidatos), a rota contendo só a semente."""
    seed_coord = (seed_row["LAT"], seed_row["LONG"])
    route = Route(team_id=f"CANDIDATA-{seed_row['UC']}", vehicle_type="candidata")
    route.add(seed_row["UC"], seed_coord, seed_row["RE"], seed_row["DEB"], leg_km=0.0)

    n = len(df_candidatos)
    if n == 0 or config.max_servicos_por_equipe <= 1:
        return route

    pontos = [seed_coord] + list(zip(df_candidatos["LAT"], df_candidatos["LONG"]))
    n_reais = n + 1              # semente + candidatos
    idx_fim = n_reais            # nó virtual de fim de rota (última posição)
    n_nodes = n_reais + 1

    dist_m = _matriz_distancias_m(pontos, distance_provider, config.max_km_por_equipe)
    # arestas de/para o nó virtual: custo 0 (permite terminar a rota em
    # qualquer UC, sem exigir volta à semente)

    manager = pywrapcp.RoutingIndexManager(n_nodes, 1, [0], [idx_fim])
    routing = pywrapcp.RoutingModel(manager)

    def distancia_m(from_index, to_index):
        i, j = manager.IndexToNode(from_index), manager.IndexToNode(to_index)
        if i == idx_fim or j == idx_fim:
            return 0
        return int(dist_m[i][j])

    transit_dist = routing.RegisterTransitCallback(distancia_m)

    custo_por_metro_centavos = (config.custo_por_km / 1000.0) * 100

    def custo_centavos(from_index, to_index):
        i, j = manager.IndexToNode(from_index), manager.IndexToNode(to_index)
        if i == idx_fim or j == idx_fim:
            return 0
        return int(round(dist_m[i][j] * custo_por_metro_centavos))

    transit_custo = routing.RegisterTransitCallback(custo_centavos)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_custo)

    # orçamento de deslocamento (y km, em metros)
    routing.AddDimension(transit_dist, 0, int(config.max_km_por_equipe * 1000), True, "Distancia")

    # capacidade de paradas (w, contando a semente)
    def demanda(from_index):
        i = manager.IndexToNode(from_index)
        return 0 if i == idx_fim else 1

    transit_demanda = routing.RegisterUnaryTransitCallback(demanda)
    routing.AddDimensionWithVehicleCapacity(
        transit_demanda, 0, [config.max_servicos_por_equipe], True, "Paradas"
    )

    # cada candidata (não a semente) é opcional: penalidade = RE dela em centavos
    for pos in range(n):
        node_index = pos + 1
        re_centavos = int(round(float(df_candidatos.iloc[pos]["RE"]) * 100))
        routing.AddDisjunction([manager.NodeToIndex(node_index)], re_centavos)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromSeconds(int(config.or_tools_tempo_limite_seg))

    solution = routing.SolveWithParameters(params)
    if solution is None:
        return route  # sem solução no tempo limite -> fica só a semente

    supports_path = hasattr(distance_provider, "path_coords")
    prev_node = 0
    index = solution.Value(routing.NextVar(routing.Start(0)))
    while not routing.IsEnd(index):
        node = manager.IndexToNode(index)
        if node == idx_fim:
            break
        row = df_candidatos.iloc[node - 1]
        coord = (row["LAT"], row["LONG"])
        leg_km = dist_m[prev_node][node] / 1000.0
        leg_path = distance_provider.path_coords(pontos[prev_node], coord) if supports_path else [pontos[prev_node], coord]
        route.add(row["UC"], coord, row["RE"], row["DEB"], leg_km=leg_km, leg_path=list(leg_path))
        prev_node = node
        index = solution.Value(routing.NextVar(index))

    return route


def gerar_pool_de_rotas(
    df_disponivel: pd.DataFrame,
    seed_candidates: List[SeedCandidate],
    distance_provider: DistanceProvider,
    config: Config,
) -> List[Route]:
    """Roda a Fase 1 para até `config.n_rotas_candidatas` sementes (as mais
    densas primeiro — mesmo critério de `seeds.select_seed_candidates`),
    devolvendo o pool de rotas candidatas que a Fase 2 vai combinar."""
    n = min(config.n_rotas_candidatas, len(seed_candidates))
    pool: List[Route] = []
    for semente in seed_candidates[:n]:
        seed_row = df_disponivel.loc[semente.idx]
        seed_coord = (seed_row["LAT"], seed_row["LONG"])
        df_cand = _candidatos_no_orcamento(
            df_disponivel, semente.idx, seed_coord,
            config.max_km_por_equipe, config.or_tools_max_candidatos_por_semente,
        )
        rota = gerar_rota_candidata(seed_row, df_cand, distance_provider, config)
        pool.append(rota)
    return pool
