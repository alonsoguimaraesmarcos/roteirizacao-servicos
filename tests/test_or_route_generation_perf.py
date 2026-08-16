"""
Regressão de performance: `_matriz_distancias_m` deve usar `single_source`
(1 Dijkstra por LINHA) em vez de 1 Dijkstra por PAR quando o provider
oferece esse atalho — é o que faz `gerar_rota_candidata` não travar em
bases grandes com `RoadNetworkDistanceProvider` (ver histórico: sem isso,
uma rodada de 15 sementes em ~1400 UCs não terminava em 2 minutos).
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import networkx as nx
import numpy as np

from routeopt.distances import RoadNetworkDistanceProvider, HaversineDistanceProvider
from routeopt.or_route_generation import _matriz_distancias_m


def _grid_graph(n=6, step_deg=0.004):
    g = nx.MultiDiGraph()
    lat0, lon0 = -7.10, -34.85
    step_m = step_deg * 111_320

    def nid(i, j):
        return i * n + j

    for i in range(n):
        for j in range(n):
            g.add_node(nid(i, j), y=lat0 + i * step_deg, x=lon0 + j * step_deg)
    for i in range(n):
        for j in range(n):
            if j + 1 < n:
                g.add_edge(nid(i, j), nid(i, j + 1), weight=step_m)
                g.add_edge(nid(i, j + 1), nid(i, j), weight=step_m)
            if i + 1 < n:
                g.add_edge(nid(i, j), nid(i + 1, j), weight=step_m)
                g.add_edge(nid(i + 1, j), nid(i, j), weight=step_m)
    return g


def test_matrix_uses_one_dijkstra_per_row_not_per_pair():
    g = _grid_graph()
    provider = RoadNetworkDistanceProvider.from_graph(g)

    chamadas = {"n": 0}
    original = provider.single_source

    def contador(*args, **kwargs):
        chamadas["n"] += 1
        return original(*args, **kwargs)

    provider.single_source = contador

    pontos = [(-7.10 + 0.004 * i, -34.85 + 0.004 * i) for i in range(10)]
    _matriz_distancias_m(pontos, provider, y_km=5.0)

    assert chamadas["n"] == len(pontos)  # 1 por linha, não 1 por par (que seria 90)


def test_matrix_values_match_pairwise_distance():
    g = _grid_graph()
    provider = RoadNetworkDistanceProvider.from_graph(g)
    pontos = [(-7.10, -34.85), (-7.10 + 0.008, -34.85 + 0.008), (-7.10 + 0.016, -34.85)]

    dist_m = _matriz_distancias_m(pontos, provider, y_km=10.0)

    for i in range(len(pontos)):
        for j in range(len(pontos)):
            if i == j:
                continue
            esperado_m = round(provider.distance(pontos[i], pontos[j]) * 1000)
            assert abs(int(dist_m[i][j]) - esperado_m) <= 1


def test_matrix_works_with_haversine_provider_too():
    provider = HaversineDistanceProvider()
    pontos = [(-7.10, -34.85), (-7.11, -34.86), (-7.12, -34.87)]
    dist_m = _matriz_distancias_m(pontos, provider, y_km=100.0)
    assert dist_m[0][1] > 0
    esperado_m = round(provider.distance(pontos[0], pontos[1]) * 1000)
    assert abs(int(dist_m[0][1]) - esperado_m) <= 1


def test_matrix_prefers_matriz_em_lote_m_over_single_source_when_both_exist():
    """Regressão: quando o provider expõe `matriz_em_lote_m` (ver
    `LiveOSMDistanceProvider`, 1 requisição HTTP para a matriz inteira), ele
    deve ser preferido sobre `single_source` (1 chamada por linha) — usar
    `single_source` aqui faria N requisições HTTP em vez de 1, estourando o
    rate limit da API ao vivo sem necessidade."""
    g = _grid_graph()
    provider = RoadNetworkDistanceProvider.from_graph(g)

    chamadas_lote = {"n": 0}

    def matriz_em_lote_m_fake(pontos, y_km=None):
        chamadas_lote["n"] += 1
        return np.zeros((len(pontos), len(pontos)), dtype=np.int64)

    # provider "híbrido" só para o teste: tem os dois atalhos disponíveis,
    # e o dispatch precisa preferir o de lote.
    provider.matriz_em_lote_m = matriz_em_lote_m_fake

    chamadas_single_source = {"n": 0}
    original_single_source = provider.single_source

    def contador(*args, **kwargs):
        chamadas_single_source["n"] += 1
        return original_single_source(*args, **kwargs)

    provider.single_source = contador

    pontos = [(-7.10 + 0.004 * i, -34.85 + 0.004 * i) for i in range(5)]
    _matriz_distancias_m(pontos, provider, y_km=5.0)

    assert chamadas_lote["n"] == 1
    assert chamadas_single_source["n"] == 0
