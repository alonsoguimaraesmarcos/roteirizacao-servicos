import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.config import Config, VehicleType
from routeopt.data import generate_synthetic_clients, filter_by_radius, MANGABEIRA_CENTER
from routeopt.distances import RoadNetworkDistanceProvider
from routeopt.synthetic_road_grid import build_grid_graph
from routeopt.optimizer import RoteirizadorCorte


def test_optimizer_accepts_injected_distance_provider():
    df = generate_synthetic_clients(n=300, seed=11)
    df = filter_by_radius(df, MANGABEIRA_CENTER, 6.0)

    grafo = build_grid_graph(center=MANGABEIRA_CENTER, raio_km=7.0, espacamento_m=250.0)
    provider = RoadNetworkDistanceProvider.from_graph(grafo)

    cfg = Config(
        max_servicos_por_equipe=5,
        max_km_por_equipe=6.0,
        raio_semente_km=1.5,
        amostra_sementes=20,
        equipes=[("EQ-A", VehicleType.CARRO), ("EQ-B", VehicleType.MOTO)],
        # motor padrão agora é OR-Tools -> mantém o teste rápido
        n_rotas_candidatas=4,
        or_tools_tempo_limite_seg=1.0,
        or_tools_max_candidatos_por_semente=40,
    )
    roteirizador = RoteirizadorCorte(cfg, distance_provider=provider)
    assert roteirizador.distance_provider is provider

    resultado = roteirizador.rodar(df)
    assert resultado.cenario_escolhido is not None
    for route in resultado.cenario_escolhido.routes.values():
        assert route.total_km <= cfg.max_km_por_equipe + 1e-6
        assert route.n_servicos <= cfg.max_servicos_por_equipe
        assert len(route.path) >= len(route.coords)  # geometria detalhada >= nº de paradas
