"""
Visualização de conferência: mapa estático (matplotlib, sem depender de
internet) e mapa interativo (folium — abre no navegador; os "tiles" de
fundo requerem internet ao abrir o HTML, mas a geração do arquivo em si não
depende de rede).

Convenção visual:
    - TODAS as UCs disponíveis nesta rodada (roteirizadas ou não) aparecem
      como pontinhos cinza-claro ("disponível / não roteirizado").
    - As UCs efetivamente SELECIONADAS por alguma equipe aparecem com
      destaque (cor da equipe, marcador maior, borda) e conectadas por uma
      linha TRACEJADA seguindo `route.path` — que é a geometria real da
      malha viária quando o provider é `RoadNetworkDistanceProvider`, ou o
      segmento reto entre paradas quando é `HaversineDistanceProvider`.
    - A semente de cada rota (1ª parada) recebe um marcador em formato de
      estrela.
"""
from __future__ import annotations

from typing import Dict, Optional

import matplotlib.pyplot as plt
import pandas as pd

from .multi_team import Scenario
from .routing import Route

_CORES = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#8c564b"]
_COR_DISPONIVEL = "#c9c9c9"


def plot_scenario_static(
    scenario: Scenario,
    titulo: str = "",
    path_png: str | None = None,
    df_disponiveis: Optional[pd.DataFrame] = None,
):
    fig, ax = plt.subplots(figsize=(10, 10))

    if df_disponiveis is not None and len(df_disponiveis) > 0:
        ax.scatter(
            df_disponiveis["LONG"], df_disponiveis["LAT"],
            s=14, color=_COR_DISPONIVEL, alpha=0.6, zorder=1,
            label=f"Disponível / não roteirizado ({len(df_disponiveis)} UCs)",
        )

    for i, (team_id, route) in enumerate(scenario.routes.items()):
        cor = _CORES[i % len(_CORES)]
        marker = "o" if route.vehicle_type == "carro" else "^"

        # geometria completa do trajeto (segue a malha viária real quando
        # disponível) desenhada como linha TRACEJADA
        path_lats = [c[0] for c in route.path] or [c[0] for c in route.coords]
        path_lons = [c[1] for c in route.path] or [c[1] for c in route.coords]
        ax.plot(
            path_lons, path_lats, linestyle="--", color=cor, linewidth=1.8,
            alpha=0.9, zorder=2,
            label=f"{team_id} ({route.vehicle_type}) — {route.n_servicos} serv., R$ {route.total_re:,.0f}",
        )

        # destaque nas PARADAS (UCs efetivamente selecionadas)
        stop_lats = [c[0] for c in route.coords]
        stop_lons = [c[1] for c in route.coords]
        ax.scatter(stop_lons, stop_lats, color=cor, marker=marker, s=70, zorder=3,
                    edgecolor="black", linewidth=0.7)
        ax.scatter([stop_lons[0]], [stop_lats[0]], color=cor, marker="*", s=320,
                    zorder=4, edgecolor="black", linewidth=1.0)

    ax.set_title(titulo or f"Cenário: {scenario.estrategia}")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.legend(loc="best", fontsize=8)
    ax.set_aspect("equal", adjustable="datalim")
    fig.tight_layout()
    if path_png:
        fig.savefig(path_png, dpi=150)
    plt.close(fig)
    return path_png


def build_folium_map(
    scenario: Scenario,
    path_html: str,
    df_disponiveis: Optional[pd.DataFrame] = None,
):
    import folium

    if df_disponiveis is not None and len(df_disponiveis) > 0:
        all_lats = list(df_disponiveis["LAT"])
        all_lons = list(df_disponiveis["LONG"])
    else:
        all_lats = [c[0] for r in scenario.routes.values() for c in r.coords]
        all_lons = [c[1] for r in scenario.routes.values() for c in r.coords]
    centro = (sum(all_lats) / len(all_lats), sum(all_lons) / len(all_lons))

    m = folium.Map(location=centro, zoom_start=13, tiles="cartodbpositron")

    ucs_roteirizadas = {uc for r in scenario.routes.values() for uc in r.ucs}

    if df_disponiveis is not None and len(df_disponiveis) > 0:
        grupo_disponiveis = folium.FeatureGroup(name="Disponível / não roteirizado")
        for _, row in df_disponiveis.iterrows():
            if row["UC"] in ucs_roteirizadas:
                continue  # já aparece destacado na rota — evita marcador duplicado
            folium.CircleMarker(
                location=(row["LAT"], row["LONG"]),
                radius=3,
                color=_COR_DISPONIVEL,
                fill=True,
                fill_opacity=0.5,
                weight=1,
                tooltip=f"UC {row['UC']} (disponível, não roteirizado) | RE R$ {row['RE']:.2f}",
            ).add_to(grupo_disponiveis)
        grupo_disponiveis.add_to(m)

    for i, (team_id, route) in enumerate(scenario.routes.items()):
        cor = _CORES[i % len(_CORES)]
        grupo_rota = folium.FeatureGroup(name=f"{team_id} ({route.vehicle_type})")

        path = route.path or route.coords
        folium.PolyLine(
            path, color=cor, weight=4, opacity=0.9,
            dash_array="10,8",  # linha TRACEJADA
            tooltip=f"{team_id} ({route.vehicle_type}) — {route.n_servicos} serviços, R$ {route.total_re:,.2f}",
        ).add_to(grupo_rota)

        for j, (lat, lon) in enumerate(route.coords):
            uc = route.ucs[j]
            is_seed = j == 0
            folium.CircleMarker(
                location=(lat, lon),
                radius=11 if is_seed else 7,
                color="black",
                weight=1.5 if is_seed else 1,
                fill=True,
                fill_color=cor,
                fill_opacity=1.0,
                tooltip=f"{team_id} | UC {uc} | {'SEMENTE' if is_seed else f'parada {j}'}",
            ).add_to(grupo_rota)

        grupo_rota.add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)
    m.save(path_html)
    return path_html
