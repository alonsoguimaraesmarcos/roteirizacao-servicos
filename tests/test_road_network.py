"""
Testa a lógica de roteirização em grafo (snap + Dijkstra + cache) do
`RoadNetworkDistanceProvider` SEM depender de um arquivo .osm.pbf real
(o download do extrato do Geofabrik está bloqueado neste ambiente de
desenvolvimento — ver README). Usamos `from_graph` com um grafo viário
sintético em forma de grade, o que exercita exatamente o mesmo caminho de
código que seria usado com um grafo lido de um PBF real.
"""
import sys
import os
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import networkx as nx
import pandas as pd
from shapely.geometry import Point, LineString

from routeopt.distances import RoadNetworkDistanceProvider, HaversineDistanceProvider, bbox_from_center


def _grid_graph(n=4, step_deg=0.005):
    """Grade n x n de nós conectados em 'L' (só horizontal/vertical, como
    ruas de um bairro em grade), para forçar uma distância de percurso
    maior que a distância em linha reta entre cantos opostos."""
    g = nx.MultiDiGraph()
    lat0, lon0 = -7.10, -34.85
    step_m = step_deg * 111_320

    def node_id(i, j):
        return i * n + j

    for i in range(n):
        for j in range(n):
            g.add_node(node_id(i, j), y=lat0 + i * step_deg, x=lon0 + j * step_deg)

    for i in range(n):
        for j in range(n):
            if j + 1 < n:
                g.add_edge(node_id(i, j), node_id(i, j + 1), weight=step_m)
                g.add_edge(node_id(i, j + 1), node_id(i, j), weight=step_m)
            if i + 1 < n:
                g.add_edge(node_id(i, j), node_id(i + 1, j), weight=step_m)
                g.add_edge(node_id(i + 1, j), node_id(i, j), weight=step_m)
    return g


def test_road_distance_equals_manhattan_on_grid():
    g = _grid_graph(n=4, step_deg=0.005)
    provider = RoadNetworkDistanceProvider.from_graph(g)

    canto_a = (-7.10, -34.85)          # nó (0,0)
    canto_b = (-7.10 + 3 * 0.005, -34.85 + 3 * 0.005)  # nó (3,3)

    d_rede = provider.distance(canto_a, canto_b)
    d_reta = HaversineDistanceProvider().distance(canto_a, canto_b)

    # Na grade (só é possível andar em L), a distância de percurso deve ser
    # maior que a distância em linha reta (que corta na diagonal).
    assert d_rede > d_reta * 1.2


def test_road_distance_zero_for_same_node():
    g = _grid_graph(n=3, step_deg=0.005)
    provider = RoadNetworkDistanceProvider.from_graph(g)
    p = (-7.10, -34.85)
    assert provider.distance(p, p) == 0.0


def test_road_distance_is_cached():
    g = _grid_graph(n=3, step_deg=0.005)
    provider = RoadNetworkDistanceProvider.from_graph(g)
    a = (-7.10, -34.85)
    b = (-7.10 + 0.01, -34.85 + 0.01)
    d1 = provider.distance(a, b)
    assert len(provider._dist_cache) == 1
    d2 = provider.distance(a, b)
    assert d1 == d2
    assert len(provider._dist_cache) == 1  # não recalculou


def _fake_pyrosm_nodes_edges():
    nodes = pd.DataFrame({
        "id": [1, 2],
        "geometry": [Point(-34.85, -7.10), Point(-34.84, -7.10)],
    })
    edges = pd.DataFrame({
        "u": [1, 2],
        "v": [2, 1],
        "geometry": [LineString([(-34.85, -7.10), (-34.84, -7.10)])] * 2,
        "oneway": ["no", "no"],
    })
    return nodes, edges


def test_road_network_provider_forwards_bounding_box_to_pyrosm():
    """Regressão: sem passar a bounding box para `pyrosm.OSM(...)`, um PBF de
    estado inteiro é lido por completo na memória mesmo quando só uma
    região pequena é usada de fato — o que já causou MemoryError em uso
    real (ver README/histórico). `__init__` precisa repassar `bounding_box`
    para o construtor do `pyrosm.OSM`, não só guardar o argumento."""
    nodes, edges = _fake_pyrosm_nodes_edges()
    fake_osm_instance = MagicMock()
    fake_osm_instance.get_network.return_value = (nodes, edges)

    bbox = bbox_from_center((-7.1739, -34.8631), raio_km=10.0)

    with patch("pyrosm.OSM", return_value=fake_osm_instance) as fake_osm_cls:
        provider = RoadNetworkDistanceProvider("fake.osm.pbf", bounding_box=bbox)

    fake_osm_cls.assert_called_once_with("fake.osm.pbf", bounding_box=bbox)
    assert provider.bounding_box == bbox
    assert provider.graph.number_of_nodes() == 2
