import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.geometry import routes_cross, new_edge_crosses_existing


def test_parallel_routes_do_not_cross():
    a = [(-7.10, -34.82), (-7.10, -34.83), (-7.10, -34.84)]
    b = [(-7.12, -34.82), (-7.12, -34.83), (-7.12, -34.84)]
    assert routes_cross(a, b) is False


def test_perpendicular_routes_cross():
    a = [(-7.10, -34.83), (-7.14, -34.83)]  # vertical (varia lat)
    b = [(-7.12, -34.81), (-7.12, -34.85)]  # horizontal (varia lon), cruza 'a' em lat=-7.12
    assert routes_cross(a, b) is True


def test_single_point_route_never_crosses():
    a = [(-7.10, -34.83)]
    b = [(-7.12, -34.81), (-7.12, -34.85)]
    assert routes_cross(a, b) is False


def test_new_edge_crosses_existing_route():
    outra_rota = [(-7.10, -34.83), (-7.14, -34.83)]
    novo_segmento = ((-7.12, -34.81), (-7.12, -34.85))
    assert new_edge_crosses_existing(novo_segmento, outra_rota) is True


def test_new_edge_does_not_cross_far_route():
    outra_rota = [(-7.10, -34.83), (-7.14, -34.83)]
    novo_segmento = ((-7.50, -34.81), (-7.50, -34.85))
    assert new_edge_crosses_existing(novo_segmento, outra_rota) is False
