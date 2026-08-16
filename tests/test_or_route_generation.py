import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd

from routeopt.config import Config
from routeopt.distances import HaversineDistanceProvider
from routeopt.or_route_generation import gerar_rota_candidata


def _cfg(**kw):
    base = dict(
        max_servicos_por_equipe=4,
        max_km_por_equipe=5.0,
        custo_por_km=15.0,
        or_tools_tempo_limite_seg=2.0,
    )
    base.update(kw)
    return Config(**base)


def test_picks_high_value_nearby_client_over_low_value_one():
    seed = pd.Series({"UC": 1, "LAT": -7.10, "LONG": -34.85, "RE": 500.0, "DEB": 800.0})
    candidatos = pd.DataFrame([
        # perto e valioso -> deveria ser visitado
        {"UC": 2, "LAT": -7.101, "LONG": -34.851, "RE": 300.0, "DEB": 400.0},
        # perto mas quase sem valor -> custo de deslocamento não compensa muito, mas como é bem perto (quase 0 custo) deveria entrar mesmo assim
        {"UC": 3, "LAT": -7.1005, "LONG": -34.8505, "RE": 1.0, "DEB": 2.0},
    ])
    cfg = _cfg(max_servicos_por_equipe=3, max_km_por_equipe=5.0)
    provider = HaversineDistanceProvider()
    rota = gerar_rota_candidata(seed, candidatos, provider, cfg)

    assert seed["UC"] in rota.ucs
    assert 2 in rota.ucs  # UC valiosa e pertinho -> deve entrar


def test_far_low_value_client_is_skipped_when_not_worth_the_detour():
    seed = pd.Series({"UC": 1, "LAT": -7.10, "LONG": -34.85, "RE": 100.0, "DEB": 200.0})
    candidatos = pd.DataFrame([
        # muito longe (perto do limite do orçamento) e de baixíssimo valor:
        # o custo do deslocamento (RE$15/km) supera o RE oferecido -> não deve entrar
        {"UC": 9, "LAT": -7.14, "LONG": -34.85, "RE": 5.0, "DEB": 10.0},  # ~4.4km só de ida
    ])
    cfg = _cfg(max_servicos_por_equipe=3, max_km_por_equipe=5.0, custo_por_km=15.0)
    provider = HaversineDistanceProvider()
    rota = gerar_rota_candidata(seed, candidatos, provider, cfg)

    assert 9 not in rota.ucs


def test_respects_capacity_w():
    seed = pd.Series({"UC": 1, "LAT": -7.10, "LONG": -34.85, "RE": 50.0, "DEB": 100.0})
    candidatos = pd.DataFrame([
        {"UC": i, "LAT": -7.10 + 0.001 * i, "LONG": -34.85 + 0.001 * i, "RE": 200.0, "DEB": 300.0}
        for i in range(2, 12)  # 10 candidatas bem valiosas e bem pertinho
    ])
    cfg = _cfg(max_servicos_por_equipe=4, max_km_por_equipe=10.0)
    provider = HaversineDistanceProvider()
    rota = gerar_rota_candidata(seed, candidatos, provider, cfg)

    assert rota.n_servicos <= cfg.max_servicos_por_equipe


def test_respects_budget_y():
    seed = pd.Series({"UC": 1, "LAT": -7.10, "LONG": -34.85, "RE": 50.0, "DEB": 100.0})
    candidatos = pd.DataFrame([
        {"UC": i, "LAT": -7.10 + 0.01 * i, "LONG": -34.85, "RE": 1000.0, "DEB": 2000.0}
        for i in range(1, 8)  # espalhadas ao longo de uma linha, ~1.1km entre cada uma
    ])
    cfg = _cfg(max_servicos_por_equipe=10, max_km_por_equipe=3.0, custo_por_km=0.01)
    provider = HaversineDistanceProvider()
    rota = gerar_rota_candidata(seed, candidatos, provider, cfg)

    assert rota.total_km <= cfg.max_km_por_equipe + 1e-6


def test_no_candidates_returns_seed_only_route():
    seed = pd.Series({"UC": 1, "LAT": -7.10, "LONG": -34.85, "RE": 50.0, "DEB": 100.0})
    candidatos = pd.DataFrame(columns=["UC", "LAT", "LONG", "RE", "DEB"])
    cfg = _cfg()
    provider = HaversineDistanceProvider()
    rota = gerar_rota_candidata(seed, candidatos, provider, cfg)

    assert rota.ucs == [1]
    assert rota.total_km == 0.0
