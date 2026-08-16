"""
Orquestração da roteirização SIMULTÂNEA de várias equipes.

Ideia central: como as equipes atuam ao mesmo tempo na mesma região, as
rotas não podem ser otimizadas uma de cada vez de forma totalmente
independente — a escolha de UCs de uma equipe afeta o que sobra (e o que é
geometricamente permitido) para as demais. Este módulo constrói TODAS as
rotas em paralelo, por RODADAS: em cada rodada, cada equipe ainda ativa
tenta estender sua rota em um passo; a UC escolhida é imediatamente
removida do pool global (não pode ser reaproveitada por outra equipe).

Isso é repetido para diferentes ESTRATÉGIAS de pontuação (ver
`routing.STRATEGIES`) — cada estratégia gera um "cenário" completo e
internamente consistente (nenhuma rota cruza outra de mesma natureza DENTRO
do próprio cenário). No fim, `selection_rule.escolher_cenario` decide qual
cenário será o resultado final, aplicando a regra de ponderação
completude x valor.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

import pandas as pd

from .config import Config
from .distances import DistanceProvider, HaversineDistanceProvider
from .geometry import new_edge_crosses_existing
from .routing import Route, STRATEGIES, ScoringStrategy
from .seeds import SeedCandidate


@dataclass
class Scenario:
    estrategia: str
    routes: Dict[str, Route]

    @property
    def total_re(self) -> float:
        return sum(r.total_re for r in self.routes.values())

    @property
    def total_km(self) -> float:
        return sum(r.total_km for r in self.routes.values())

    @property
    def completude_media(self) -> float:
        # completude ponderada pela capacidade w é aplicada fora (precisa do w)
        raise NotImplementedError  # ver evaluation.py, que tem acesso ao Config


def _diversify_seeds(
    candidates: List[SeedCandidate],
    n_teams: int,
    min_sep_km: float,
    df: pd.DataFrame,
    haversine: HaversineDistanceProvider,
) -> List[SeedCandidate]:
    """Seleciona até `n_teams` sementes, priorizando as mais densas
    (n_vizinhos) mas tentando espalhá-las (>= min_sep_km entre si) para que
    as equipes não comecem empilhadas no mesmo ponto."""
    chosen: List[SeedCandidate] = []

    def coord_of(c: SeedCandidate):
        row = df.loc[c.idx]
        return (row["LAT"], row["LONG"])

    for cand in candidates:
        if len(chosen) >= n_teams:
            break
        c_coord = coord_of(cand)
        if all(haversine.distance(c_coord, coord_of(ch)) >= min_sep_km for ch in chosen):
            chosen.append(cand)

    if len(chosen) < n_teams:
        for cand in candidates:
            if len(chosen) >= n_teams:
                break
            if cand not in chosen:
                chosen.append(cand)

    return chosen[:n_teams]


def build_scenario(
    df_disponivel: pd.DataFrame,
    config: Config,
    distance_provider: DistanceProvider,
    seed_candidates: List[SeedCandidate],
    estrategia: str,
) -> Scenario:
    """Constrói um cenário completo (uma rota por equipe) usando a
    estratégia de pontuação indicada, respeitando w, y e a restrição de
    não-cruzamento entre equipes de mesma natureza."""
    score_fn: ScoringStrategy = STRATEGIES[estrategia]
    haversine = HaversineDistanceProvider()
    is_road_provider = not isinstance(distance_provider, HaversineDistanceProvider)
    tem_single_source = hasattr(distance_provider, "single_source") and hasattr(distance_provider, "snap")

    # pré-calcula o nó da malha viária mais próximo de cada UC uma única vez
    # (evita repetir o snap/KD-Tree a cada rodada de cada equipe)
    node_por_idx = {}
    if is_road_provider and tem_single_source:
        for idx in df_disponivel.index:
            row = df_disponivel.loc[idx]
            node_por_idx[idx] = distance_provider.snap((row["LAT"], row["LONG"]))

    n_teams = len(config.equipes)
    sementes = _diversify_seeds(
        seed_candidates, n_teams, config.raio_semente_km, df_disponivel, haversine
    )
    if len(sementes) < n_teams:
        raise ValueError(
            f"Só foram encontradas {len(sementes)} sementes válidas para "
            f"{n_teams} equipes configuradas. Aumente 'amostra_sementes', "
            f"'raio_semente_km' ou reduza o nº de equipes/w."
        )

    claimed: set = set()
    routes: Dict[str, Route] = {}

    for (team_id, vehicle_type), semente in zip(config.equipes, sementes):
        row = df_disponivel.loc[semente.idx]
        route = Route(team_id=team_id, vehicle_type=vehicle_type.value if hasattr(vehicle_type, "value") else vehicle_type)
        route.add(row["UC"], (row["LAT"], row["LONG"]), row["RE"], row["DEB"], leg_km=0.0)
        routes[team_id] = route
        claimed.add(semente.idx)

    # pool de índices ainda disponíveis (não reivindicados por nenhuma semente)
    pool = [idx for idx in df_disponivel.index if idx not in claimed]

    def outras_rotas_mesmo_tipo(team_id: str, vehicle_type: str) -> List[List]:
        outras = []
        for other_id, r in routes.items():
            if other_id == team_id:
                continue
            # usa a geometria completa (`path`, seguindo a malha viária
            # quando disponível) em vez de só as paradas — checagem de
            # cruzamento fiel às ruas reais, não a uma linha reta entre UCs.
            if r.vehicle_type == vehicle_type and len(r.path) >= 2:
                outras.append(r.path)
        return outras

    while pool:
        progresso = False
        for team_id, vehicle_type in config.equipes:
            route = routes[team_id]
            if not route.active:
                continue
            if route.n_servicos >= config.max_servicos_por_equipe:
                route.active = False
                continue

            last_coord = route.coords[-1]
            budget_restante = config.max_km_por_equipe - route.total_km

            melhor_idx = None
            melhor_score = None
            melhor_leg_km = None
            melhor_leg_path = None

            outras = outras_rotas_mesmo_tipo(team_id, route.vehicle_type) if config.proibir_cruzamento_mesmo_tipo else []

            if is_road_provider and tem_single_source:
                # 1 Dijkstra (limitado ao orçamento de km restante) a partir
                # da última parada, em vez de 1 Dijkstra por candidato do
                # pool — essencial para não travar com pools grandes.
                dist_m, caminho_por_no = distance_provider.single_source(last_coord, cutoff_km=budget_restante)

                for idx in pool:
                    node = node_por_idx[idx]
                    if node not in dist_m:
                        continue  # fora do orçamento de km restante
                    leg_km = dist_m[node] / 1000.0
                    row = df_disponivel.loc[idx]

                    leg_path = [distance_provider.node_coord(n) for n in caminho_por_no[node]]
                    if leg_path:
                        leg_path[0] = last_coord
                        leg_path[-1] = (row["LAT"], row["LONG"])
                    else:
                        leg_path = [last_coord, (row["LAT"], row["LONG"])]

                    if outras:
                        cruzou = any(
                            new_edge_crosses_existing(leg_path, outra_coords)
                            for outra_coords in outras
                        )
                        if cruzou:
                            continue

                    score = score_fn(row["RE"], leg_km)
                    if melhor_score is None or score > melhor_score:
                        melhor_score = score
                        melhor_idx = idx
                        melhor_leg_km = leg_km
                        melhor_leg_path = leg_path
            else:
                for idx in pool:
                    row = df_disponivel.loc[idx]
                    cand_coord = (row["LAT"], row["LONG"])

                    d_hav = haversine.distance(last_coord, cand_coord)
                    if d_hav > budget_restante:
                        continue  # haversine é limite inferior da distância real -> descarta cedo
                    leg_km = distance_provider.distance(last_coord, cand_coord) if is_road_provider else d_hav
                    if leg_km > budget_restante:
                        continue

                    # geometria do trecho candidato: caminho real na malha
                    # viária quando disponível, senão o segmento reto.
                    leg_path = distance_provider.path_coords(last_coord, cand_coord) if is_road_provider else (last_coord, cand_coord)

                    if outras:
                        cruzou = any(
                            new_edge_crosses_existing(leg_path, outra_coords)
                            for outra_coords in outras
                        )
                        if cruzou:
                            continue

                    score = score_fn(row["RE"], leg_km)
                    if melhor_score is None or score > melhor_score:
                        melhor_score = score
                        melhor_idx = idx
                        melhor_leg_km = leg_km
                        melhor_leg_path = leg_path

            if melhor_idx is None:
                route.active = False
                continue

            row = df_disponivel.loc[melhor_idx]
            route.add(
                row["UC"], (row["LAT"], row["LONG"]), row["RE"], row["DEB"],
                leg_km=melhor_leg_km, leg_path=list(melhor_leg_path),
            )
            pool.remove(melhor_idx)
            claimed.add(melhor_idx)
            progresso = True

            if route.n_servicos >= config.max_servicos_por_equipe:
                route.active = False

        if not progresso:
            break

    return Scenario(estrategia=estrategia, routes=routes)
