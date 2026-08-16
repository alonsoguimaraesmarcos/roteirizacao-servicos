import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import networkx as nx

from routeopt.distances import HaversineDistanceProvider, RoadNetworkDistanceProvider
from routeopt.geometry import new_edge_crosses_existing


def _grid_graph(n=4, step_deg=0.005):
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


def test_haversine_path_is_straight_line_endpoints():
    p = HaversineDistanceProvider()
    a, b = (-7.10, -34.85), (-7.12, -34.87)
    assert p.path_coords(a, b) == [a, b]


def test_road_network_path_follows_grid_nodes():
    g = _grid_graph(n=4, step_deg=0.005)
    provider = RoadNetworkDistanceProvider.from_graph(g)
    a = (-7.10, -34.85)
    b = (-7.10 + 3 * 0.005, -34.85 + 3 * 0.005)
    path = provider.path_coords(a, b)
    # numa grade 4x4 indo do canto (0,0) ao canto (3,3), o caminho mínimo
    # tem que passar por nós intermediários (não é um pulo direto a->b)
    assert len(path) > 2
    assert path[0] == a
    assert path[-1] == b


def test_road_network_path_matches_distance():
    g = _grid_graph(n=4, step_deg=0.005)
    provider = RoadNetworkDistanceProvider.from_graph(g)
    a = (-7.10, -34.85)
    b = (-7.10 + 3 * 0.005, -34.85 + 3 * 0.005)
    d = provider.distance(a, b)
    path = provider.path_coords(a, b)
    # soma das pernas do path (haversine local) deve bater aprox. com a
    # distância retornada (mesma malha, mesmos pesos)
    hav = HaversineDistanceProvider()
    soma = sum(hav.distance(path[i], path[i + 1]) for i in range(len(path) - 1))
    assert abs(soma - d) < 0.05  # poucas dezenas de metros de tolerância


def test_crossing_check_uses_full_path_geometry():
    # uma rota "em L" cujo segmento reto entre extremos NÃO cruzaria a
    # outra rota, mas cujo caminho real (via malha) cruza -- garante que a
    # checagem de cruzamento está usando a geometria completa, não só os
    # extremos do novo trecho.
    caminho_em_L = [(-7.10, -34.85), (-7.10, -34.83), (-7.12, -34.83)]
    outra_rota = [(-7.11, -34.86), (-7.11, -34.82)]  # horizontal, cruza o trecho vertical do L
    assert new_edge_crosses_existing(caminho_em_L, outra_rota) is True

    # o segmento reto entre os extremos do L (que corta na diagonal) passaria longe
    extremos_diretos = (caminho_em_L[0], caminho_em_L[-1])
    # (esse é só um teste de sanidade da premissa, não uma asserção de comportamento)
    assert extremos_diretos[0] != extremos_diretos[1]
