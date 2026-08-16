import sys
import os

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.distances import HaversineDistanceProvider
from routeopt.seeds import select_seed_candidates


def _grid_df(n_side=6, step_deg=0.01):
    rows = []
    uc = 1
    for i in range(n_side):
        for j in range(n_side):
            rows.append({
                "UC": uc, "DEB": 100.0, "RE": 50.0,
                "LAT": -7.10 + i * step_deg, "LONG": -34.85 + j * step_deg,
                "CLASS": "RESIDENCIAL", "GR": 1,
            })
            uc += 1
    return pd.DataFrame(rows)


def test_dense_grid_produces_seed_candidates():
    df = _grid_df()
    provider = HaversineDistanceProvider()
    candidatos = select_seed_candidates(
        df_disponivel=df, distance_provider=provider,
        raio_km=2.0, min_servicos=5, amostra=20, random_seed=1,
    )
    assert len(candidatos) > 0
    # ordenado por nº de vizinhos decrescente
    n_viz = [c.n_vizinhos for c in candidatos]
    assert n_viz == sorted(n_viz, reverse=True)


def test_sparse_points_produce_no_seed_candidates():
    df = pd.DataFrame([
        {"UC": 1, "DEB": 100.0, "RE": 50.0, "LAT": -7.10, "LONG": -34.85, "CLASS": "RESIDENCIAL", "GR": 1},
        {"UC": 2, "DEB": 100.0, "RE": 50.0, "LAT": -7.50, "LONG": -34.20, "CLASS": "RESIDENCIAL", "GR": 1},
    ])
    provider = HaversineDistanceProvider()
    candidatos = select_seed_candidates(
        df_disponivel=df, distance_provider=provider,
        raio_km=1.0, min_servicos=5, amostra=2, random_seed=1,
    )
    assert candidatos == []


def test_amostra_respects_available_rows():
    df = _grid_df(n_side=3)  # 9 linhas
    provider = HaversineDistanceProvider()
    # pede amostra de 40 mas só há 9 disponíveis -> não deve quebrar
    candidatos = select_seed_candidates(
        df_disponivel=df, distance_provider=provider,
        raio_km=5.0, min_servicos=3, amostra=40, random_seed=1,
    )
    assert len(candidatos) <= 9
