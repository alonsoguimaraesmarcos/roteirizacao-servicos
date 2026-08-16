import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.config import Config, VehicleType
from routeopt.data import generate_synthetic_clients
from routeopt.distances import HaversineDistanceProvider
from routeopt.geometry import routes_cross
from routeopt.seeds import select_seed_candidates
from routeopt.multi_team import build_scenario


def _setup(n=400, w=8, y=12.0, raio=2.5, n_equipes_carro=2, n_equipes_moto=1, seed=7):
    df = generate_synthetic_clients(n=n, seed=seed)
    provider = HaversineDistanceProvider()
    equipes = [(f"CARRO-{i+1}", VehicleType.CARRO) for i in range(n_equipes_carro)]
    equipes += [(f"MOTO-{i+1}", VehicleType.MOTO) for i in range(n_equipes_moto)]
    cfg = Config(
        max_servicos_por_equipe=w,
        max_km_por_equipe=y,
        raio_semente_km=raio,
        amostra_sementes=40,
        equipes=equipes,
        semente_random_seed=seed,
    )
    candidatos = select_seed_candidates(
        df_disponivel=df, distance_provider=provider,
        raio_km=cfg.raio_semente_km, min_servicos=cfg.max_servicos_por_equipe,
        amostra=cfg.amostra_sementes, random_seed=cfg.semente_random_seed,
    )
    return df, provider, cfg, candidatos


def test_routes_respect_capacity_w():
    df, provider, cfg, candidatos = _setup()
    cenario = build_scenario(df, cfg, provider, candidatos, estrategia="densidade_valor")
    for route in cenario.routes.values():
        assert route.n_servicos <= cfg.max_servicos_por_equipe


def test_routes_respect_budget_y():
    df, provider, cfg, candidatos = _setup()
    cenario = build_scenario(df, cfg, provider, candidatos, estrategia="densidade_valor")
    for route in cenario.routes.values():
        assert route.total_km <= cfg.max_km_por_equipe + 1e-6


def test_no_uc_assigned_twice():
    df, provider, cfg, candidatos = _setup()
    cenario = build_scenario(df, cfg, provider, candidatos, estrategia="densidade_valor")
    todas_ucs = [uc for r in cenario.routes.values() for uc in r.ucs]
    assert len(todas_ucs) == len(set(todas_ucs))


def test_same_vehicle_type_routes_never_cross():
    df, provider, cfg, candidatos = _setup(n=500, w=10, y=18.0, raio=2.0, n_equipes_carro=3, n_equipes_moto=0, seed=3)
    for estrategia in ("valor_bruto", "densidade_valor", "vizinho_mais_proximo"):
        cenario = build_scenario(df, cfg, provider, candidatos, estrategia=estrategia)
        rotas_carro = [r.coords for r in cenario.routes.values() if r.vehicle_type == "carro"]
        for i in range(len(rotas_carro)):
            for j in range(i + 1, len(rotas_carro)):
                assert not routes_cross(rotas_carro[i], rotas_carro[j]), (
                    f"rotas de duas equipes de CARRO se cruzaram na estratégia {estrategia}"
                )


def test_different_vehicle_types_may_cross_is_not_restricted():
    # Não afirmamos que VÃO cruzar (depende dos dados), só que a restrição
    # de não-cruzamento NÃO é aplicada entre tipos distintos — ou seja, o
    # algoritmo não deve rejeitar candidatos só por causa de uma equipe de
    # tipo diferente. Validamos isso checando que a config permite.
    df, provider, cfg, candidatos = _setup(n_equipes_carro=1, n_equipes_moto=1)
    assert cfg.permitir_cruzamento_tipos_distintos is True
    cenario = build_scenario(df, cfg, provider, candidatos, estrategia="densidade_valor")
    assert len(cenario.routes) == 2
