"""
Malha viária SINTÉTICA (grade), usada apenas como substituta de um arquivo
.osm.pbf real do Geofabrik para fins de demonstração.

Por quê isso existe: o ambiente de nuvem onde este projeto foi desenvolvido
não tem saída de rede para download.geofabrik.de (só para os repositórios de
pacotes, ex. PyPI) — então não foi possível baixar um extrato real do
Nordeste/Paraíba para testar a roteirização "sobre ruas de verdade" ponta a
ponta aqui. Para não deixar a visualização com rotas em linha reta "cortando
quarteirões" no demo, este módulo gera uma grade de ruas plausível cobrindo
uma bounding box — o suficiente para mostrar o comportamento real do
pipeline (rota seguindo "ruas", cruzamento calculado sobre a geometria real
do trajeto, etc.) sem depender de internet.

**Isso é só para o demo.** Em produção, troque por
`RoadNetworkDistanceProvider(pbf_path="...")` com um extrato real do
Geofabrik (ver README, seção 4) — a interface é idêntica, então nenhuma
outra parte do código muda.
"""
from __future__ import annotations

import networkx as nx
import numpy as np


def build_grid_graph(
    center: tuple[float, float],
    raio_km: float,
    espacamento_m: float = 180.0,
    seed: int = 7,
    prob_remover_quarteirao: float = 0.06,
) -> "nx.MultiDiGraph":
    """Gera uma grade de ruas (bidirecional) cobrindo um quadrado de lado
    `2*raio_km` centrado em `center` (lat, lon), com nós espaçados a cada
    `espacamento_m` metros — como um bairro planejado em quadras. Remove
    aleatoriamente uma fração pequena de arestas (`prob_remover_quarteirao`)
    para simular quarteirões sem saída/ruas fechadas, evitando uma grade
    perfeitamente regular."""
    rng = np.random.default_rng(seed)
    lat0, lon0 = center
    km_per_deg_lat = 110.574
    km_per_deg_lon = 111.320 * np.cos(np.radians(lat0))

    lado_km = 2 * raio_km
    n_lat = max(2, int((lado_km * 1000) / espacamento_m))
    n_lon = max(2, int((lado_km * 1000) / espacamento_m))

    step_lat_deg = (espacamento_m / 1000) / km_per_deg_lat
    step_lon_deg = (espacamento_m / 1000) / km_per_deg_lon

    lat_start = lat0 - (n_lat / 2) * step_lat_deg
    lon_start = lon0 - (n_lon / 2) * step_lon_deg

    g = nx.MultiDiGraph()

    def nid(i, j):
        return i * (n_lon + 1) + j

    for i in range(n_lat + 1):
        for j in range(n_lon + 1):
            g.add_node(nid(i, j), y=lat_start + i * step_lat_deg, x=lon_start + j * step_lon_deg)

    def add_bidir(u, v, dist_m):
        g.add_edge(u, v, weight=dist_m)
        g.add_edge(v, u, weight=dist_m)

    step_m_lat = step_lat_deg * km_per_deg_lat * 1000
    step_m_lon = step_lon_deg * km_per_deg_lon * 1000

    for i in range(n_lat + 1):
        for j in range(n_lon + 1):
            if j + 1 <= n_lon and rng.random() > prob_remover_quarteirao:
                add_bidir(nid(i, j), nid(i, j + 1), step_m_lon)
            if i + 1 <= n_lat and rng.random() > prob_remover_quarteirao:
                add_bidir(nid(i, j), nid(i + 1, j), step_m_lat)

    # garante conectividade: mantém só o maior componente conexo
    componentes = list(nx.weakly_connected_components(g))
    maior = max(componentes, key=len)
    if len(componentes) > 1:
        g = g.subgraph(maior).copy()

    return g
