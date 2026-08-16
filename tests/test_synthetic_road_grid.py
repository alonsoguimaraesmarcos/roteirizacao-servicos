import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import networkx as nx

from routeopt.synthetic_road_grid import build_grid_graph
from routeopt.distances import RoadNetworkDistanceProvider, HaversineDistanceProvider
from routeopt.data import MANGABEIRA_CENTER


def test_grid_graph_is_connected_and_nonempty():
    g = build_grid_graph(center=MANGABEIRA_CENTER, raio_km=2.0, espacamento_m=250.0)
    assert g.number_of_nodes() > 0
    assert nx.is_weakly_connected(g)


def test_grid_graph_provider_distance_is_close_to_straight_line():
    g = build_grid_graph(center=MANGABEIRA_CENTER, raio_km=3.0, espacamento_m=200.0)
    provider = RoadNetworkDistanceProvider.from_graph(g)
    hav = HaversineDistanceProvider()

    a = MANGABEIRA_CENTER
    b = (MANGABEIRA_CENTER[0] + 0.01, MANGABEIRA_CENTER[1] + 0.01)

    d_rede = provider.distance(a, b)
    d_reta = hav.distance(a, b)
    # numa grade de ruas a distância de percurso é sempre >= linha reta,
    # mas não deveria ser um exagero (grade "razoavelmente" conectada)
    assert d_rede >= d_reta
    assert d_rede < d_reta * 2.0


def test_single_source_matches_pairwise_distance():
    g = build_grid_graph(center=MANGABEIRA_CENTER, raio_km=2.0, espacamento_m=250.0)
    provider = RoadNetworkDistanceProvider.from_graph(g)

    a = MANGABEIRA_CENTER
    b = (MANGABEIRA_CENTER[0] + 0.005, MANGABEIRA_CENTER[1] + 0.005)

    d_par = provider.distance(a, b)
    dist_m, _ = provider.single_source(a, cutoff_km=5.0)
    node_b = provider.snap(b)
    assert node_b in dist_m
    assert abs(dist_m[node_b] / 1000.0 - d_par) < 1e-6
