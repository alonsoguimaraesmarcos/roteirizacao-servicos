import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd

from routeopt.seeds import select_seed_candidates_dbscan


def _grid_df(n_side=6, step_deg=0.01, lat0=-7.10, lon0=-34.85, re=50.0, uc_start=1):
    rows = []
    uc = uc_start
    for i in range(n_side):
        for j in range(n_side):
            rows.append({
                "UC": uc, "DEB": re * 2, "RE": re,
                "LAT": lat0 + i * step_deg, "LONG": lon0 + j * step_deg,
                "CLASS": "RESIDENCIAL", "GR": 1,
            })
            uc += 1
    return pd.DataFrame(rows)


def test_dense_grid_yields_core_point_candidates():
    df = _grid_df()
    candidatos = select_seed_candidates_dbscan(df, raio_km=2.0, min_servicos=5)
    assert len(candidatos) > 0
    # todo candidato deve de fato ter >= min_servicos vizinhos no raio (checagem
    # da premissa central: DBSCAN core point == "pelo menos w vizinhos no raio x")
    for c in candidatos:
        assert c.n_vizinhos >= 5


def test_sparse_points_yield_no_candidates():
    df = pd.DataFrame([
        {"UC": 1, "DEB": 100.0, "RE": 50.0, "LAT": -7.10, "LONG": -34.85, "CLASS": "RESIDENCIAL", "GR": 1},
        {"UC": 2, "DEB": 100.0, "RE": 50.0, "LAT": -7.50, "LONG": -34.20, "CLASS": "RESIDENCIAL", "GR": 1},
    ])
    candidatos = select_seed_candidates_dbscan(df, raio_km=1.0, min_servicos=5)
    assert candidatos == []


def test_prioritizes_higher_value_cluster_first():
    # 2 clusters densos e bem separados (bem longe um do outro, sem risco de
    # o DBSCAN misturar os 2 num cluster só): um "pobre" (RE baixo por UC),
    # outro "rico" (RE alto por UC)
    pobre = _grid_df(n_side=5, step_deg=0.005, lat0=-7.00, lon0=-34.60, re=10.0, uc_start=1)
    rico = _grid_df(n_side=5, step_deg=0.005, lat0=-8.00, lon0=-35.60, re=1000.0, uc_start=1000)
    df = pd.concat([pobre, rico], ignore_index=True)

    candidatos = select_seed_candidates_dbscan(df, raio_km=1.0, min_servicos=5)
    assert len(candidatos) > 0
    # a primeira candidata da lista (maior prioridade) deve vir do cluster rico
    assert candidatos[0].uc >= 1000
    # todas as candidatas do cluster rico devem vir antes das do cluster pobre
    ucs_ordenadas = [c.uc for c in candidatos]
    primeiro_pobre = next(i for i, uc in enumerate(ucs_ordenadas) if uc < 1000)
    ultimo_rico = max(i for i, uc in enumerate(ucs_ordenadas) if uc >= 1000)
    assert ultimo_rico < primeiro_pobre


def test_top_k_limits_number_of_candidates():
    df = _grid_df(n_side=8, step_deg=0.005)
    candidatos_completos = select_seed_candidates_dbscan(df, raio_km=2.0, min_servicos=5)
    candidatos_limitados = select_seed_candidates_dbscan(df, raio_km=2.0, min_servicos=5, top_k=3)
    assert len(candidatos_limitados) == min(3, len(candidatos_completos))
    # todas as candidatas devolvidas continuam sendo candidatas válidas da lista completa
    ucs_completos = {c.uc for c in candidatos_completos}
    assert all(c.uc in ucs_completos for c in candidatos_limitados)


def test_top_k_diversifies_spatially_instead_of_bunching_up():
    # regressão do bug real observado no demo: um cluster grande e valioso
    # tinha tantos pontos-núcleo que as top_k primeiras candidatas ficavam
    # todas a poucas centenas de metros umas das outras -> a Fase 1 do
    # OR-Tools gerava rotas quase idênticas, brigando pelas mesmas UCs, e a
    # Fase 2 só conseguia preencher 1 de 3 vagas de equipe.
    grande = _grid_df(n_side=12, step_deg=0.003, lat0=-7.10, lon0=-34.85, re=100.0, uc_start=1)
    df = grande

    candidatos = select_seed_candidates_dbscan(df, raio_km=2.0, min_servicos=10, top_k=10)
    assert len(candidatos) == 10

    from routeopt.distances import HaversineDistanceProvider
    hav = HaversineDistanceProvider()
    coords = [(df.loc[c.idx, "LAT"], df.loc[c.idx, "LONG"]) for c in candidatos]

    # nem todas as candidatas podem estar espremidas num raio pequeno: a
    # dispersão (distância máxima entre quaisquer 2 escolhidas) deve ser
    # bem maior que a separação mínima de diversificação usada (raio_km)
    dispersao_max = max(
        hav.distance(coords[i], coords[j])
        for i in range(len(coords)) for j in range(i + 1, len(coords))
    )
    assert dispersao_max > 2.0  # bem além de um único "pedacinho" de 2km


def test_diversification_min_sep_is_configurable():
    grande = _grid_df(n_side=12, step_deg=0.003, lat0=-7.10, lon0=-34.85, re=100.0, uc_start=1)
    candidatos = select_seed_candidates_dbscan(
        grande, raio_km=2.0, min_servicos=10, top_k=5, diversificar_min_sep_km=0.01,
    )
    assert len(candidatos) == 5


def test_valor_local_reflects_re_weighted_neighborhood():
    df = _grid_df(n_side=6, step_deg=0.005)
    candidatos = select_seed_candidates_dbscan(df, raio_km=2.0, min_servicos=5)
    assert len(candidatos) > 0
    for c in candidatos:
        # cada vizinho tem RE=50 (ver _grid_df default) -> valor_local == n_vizinhos * 50
        assert abs(c.valor_local - c.n_vizinhos * 50.0) < 1e-6
