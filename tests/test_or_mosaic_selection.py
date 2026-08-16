import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.config import Config, VehicleType
from routeopt.or_mosaic_selection import selecionar_mosaico
from routeopt.routing import Route


def _rota(team_id, ucs_coords_re, vehicle_type="candidata"):
    """Helper: ucs_coords_re = lista de (uc, (lat,lon), re, deb)"""
    r = Route(team_id=team_id, vehicle_type=vehicle_type)
    for uc, coord, re, deb in ucs_coords_re:
        r.add(uc, coord, re, deb, leg_km=0.1, leg_path=[coord] if not r.coords else [r.coords[-1], coord])
    return r


def _cfg(equipes):
    return Config(equipes=equipes, or_tools_tempo_limite_mosaico_seg=5.0)


def test_no_conflict_selects_all_available_slots():
    rotas = [
        _rota("c1", [(1, (-7.10, -34.85), 100.0, 200.0)]),
        _rota("c2", [(2, (-7.20, -34.95), 200.0, 400.0)]),
    ]
    cfg = _cfg([("EQ-01", VehicleType.CARRO), ("EQ-02", VehicleType.MOTO)])
    resultado = selecionar_mosaico(rotas, cfg)
    assert len(resultado) == 2
    valores = {r.total_re for r in resultado.values()}
    assert valores == {100.0, 200.0}


def test_duplicate_uc_between_candidates_keeps_only_the_higher_value_one():
    # 2 rotas candidatas disputando a MESMA UC — só 1 equipe disponível
    rotas = [
        _rota("baixo_valor", [(1, (-7.10, -34.85), 50.0, 100.0), (2, (-7.101, -34.851), 30.0, 60.0)]),
        _rota("alto_valor", [(1, (-7.10, -34.85), 50.0, 100.0), (3, (-7.102, -34.852), 900.0, 1200.0)]),
    ]
    cfg = _cfg([("EQ-01", VehicleType.CARRO)])
    resultado = selecionar_mosaico(rotas, cfg)
    assert len(resultado) == 1
    escolhida = list(resultado.values())[0]
    assert escolhida.total_re == 950.0  # 50 + 900 -> a rota de maior valor venceu


def test_crossing_routes_of_same_type_are_not_both_selected():
    # duas rotas "em cruz": uma vertical, outra horizontal, se cruzando
    vertical = _rota("vertical", [
        (1, (-7.10, -34.83), 500.0, 800.0),
        (2, (-7.14, -34.83), 500.0, 800.0),
    ])
    horizontal = _rota("horizontal", [
        (3, (-7.12, -34.81), 500.0, 800.0),
        (4, (-7.12, -34.85), 500.0, 800.0),
    ])
    # só equipes de CARRO -> não podem cruzar entre si
    cfg = _cfg([("EQ-01", VehicleType.CARRO), ("EQ-02", VehicleType.CARRO)])
    resultado = selecionar_mosaico([vertical, horizontal], cfg)
    assert len(resultado) == 1  # só uma das duas pode ser escolhida


def test_crossing_routes_allowed_across_different_vehicle_types():
    vertical = _rota("vertical", [
        (1, (-7.10, -34.83), 500.0, 800.0),
        (2, (-7.14, -34.83), 500.0, 800.0),
    ])
    horizontal = _rota("horizontal", [
        (3, (-7.12, -34.81), 500.0, 800.0),
        (4, (-7.12, -34.85), 500.0, 800.0),
    ])
    cfg = _cfg([("EQ-01-CARRO", VehicleType.CARRO), ("EQ-02-MOTO", VehicleType.MOTO)])
    resultado = selecionar_mosaico([vertical, horizontal], cfg)
    assert len(resultado) == 2  # carro x moto pode cruzar -> as 2 entram


def test_more_candidates_than_slots_picks_best_value_combo():
    rotas = [
        _rota("baixo", [(1, (-7.30, -34.95), 10.0, 20.0)]),
        _rota("medio", [(2, (-7.31, -34.96), 100.0, 200.0)]),
        _rota("alto", [(3, (-7.32, -34.97), 1000.0, 2000.0)]),
    ]
    cfg = _cfg([("EQ-01", VehicleType.CARRO)])  # só 1 vaga
    resultado = selecionar_mosaico(rotas, cfg)
    assert len(resultado) == 1
    assert list(resultado.values())[0].total_re == 1000.0


def test_empty_candidate_pool_returns_empty_result():
    cfg = _cfg([("EQ-01", VehicleType.CARRO)])
    resultado = selecionar_mosaico([], cfg)
    assert resultado == {}
