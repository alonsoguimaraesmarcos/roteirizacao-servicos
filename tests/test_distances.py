import math
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.distances import HaversineDistanceProvider, bbox_from_center


def test_haversine_zero_for_same_point():
    p = HaversineDistanceProvider()
    assert p.distance((-7.115, -34.863), (-7.115, -34.863)) == 0.0


def test_haversine_symmetric():
    p = HaversineDistanceProvider()
    a, b = (-7.115, -34.863), (-7.147, -34.797)
    assert math.isclose(p.distance(a, b), p.distance(b, a), rel_tol=1e-9)


def test_haversine_known_distance_joao_pessoa():
    # Tambaú -> Centro de João Pessoa, ~4-6 km em linha reta
    p = HaversineDistanceProvider()
    tambau = (-7.1000, -34.8280)
    centro = (-7.1195, -34.8628)
    d = p.distance(tambau, centro)
    assert 3.0 < d < 5.5, f"distância fora do esperado: {d} km"


def test_matrix_matches_pairwise():
    p = HaversineDistanceProvider()
    pontos = [(-7.10, -34.82), (-7.12, -34.85), (-7.15, -34.80)]
    mat = p.matrix(pontos)
    for i in range(3):
        for j in range(3):
            assert math.isclose(mat[i][j], p.distance(pontos[i], pontos[j]), abs_tol=1e-9)


def test_bbox_from_center_contains_the_center_point():
    center = (-7.1739, -34.8631)
    minx, miny, maxx, maxy = bbox_from_center(center, raio_km=10.0)
    lat, lon = center
    assert minx < lon < maxx
    assert miny < lat < maxy


def test_bbox_from_center_covers_a_point_at_the_radius():
    # ponto ~9km ao norte do centro (dentro do raio de 10km + margem) deve
    # cair dentro da bbox
    p = HaversineDistanceProvider()
    center = (-7.1739, -34.8631)
    alvo = (center[0] + 0.081, center[1])  # ~9 km ao norte (1 grau lat ~ 111.32km)
    assert p.distance(center, alvo) < 10.0

    minx, miny, maxx, maxy = bbox_from_center(center, raio_km=10.0)
    assert miny < alvo[0] < maxy
    assert minx < alvo[1] < maxx


def test_bbox_from_center_grows_with_radius():
    center = (-7.1739, -34.8631)
    pequena = bbox_from_center(center, raio_km=2.0)
    grande = bbox_from_center(center, raio_km=20.0)
    area_pequena = (pequena[2] - pequena[0]) * (pequena[3] - pequena[1])
    area_grande = (grande[2] - grande[0]) * (grande[3] - grande[1])
    assert area_grande > area_pequena


def test_bbox_from_center_margin_expands_box():
    center = (-7.1739, -34.8631)
    sem_margem = bbox_from_center(center, raio_km=5.0, margem_km=0.0)
    com_margem = bbox_from_center(center, raio_km=5.0, margem_km=2.0)
    assert com_margem[0] < sem_margem[0]
    assert com_margem[2] > sem_margem[2]
