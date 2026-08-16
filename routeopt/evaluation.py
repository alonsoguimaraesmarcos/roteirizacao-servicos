"""
Métricas de rota/cenário, custo operacional e aplicação da regra de
ponderação completude x valor no nível de CENÁRIO (conjunto de rotas de
todas as equipes construído sob uma mesma estratégia — ver
`multi_team.build_scenario`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import pandas as pd

from .config import Config
from .multi_team import Scenario
from .routing import Route
from .selection_rule import Candidato, escolher_por_completude_x_valor


def route_metrics(route: Route, config: Config) -> dict:
    custo = route.total_km * config.custo_por_km
    return {
        "equipe": route.team_id,
        "veiculo": route.vehicle_type,
        "n_servicos": route.n_servicos,
        "completude_pct": round(100 * route.completude(config.max_servicos_por_equipe), 1),
        "km_percorridos": round(route.total_km, 2),
        "valor_esperado_total": round(route.total_re, 2),
        "divida_total": round(route.total_deb, 2),
        "custo_deslocamento": round(custo, 2),
        "valor_liquido": round(route.total_re - custo, 2),
        "ucs": list(route.ucs),
    }


def scenario_metrics(scenario: Scenario, config: Config) -> pd.DataFrame:
    rows = [route_metrics(r, config) for r in scenario.routes.values()]
    return pd.DataFrame(rows)


def scenario_completude_media(scenario: Scenario, config: Config) -> float:
    w = config.max_servicos_por_equipe
    if not scenario.routes:
        return 0.0
    return sum(r.completude(w) for r in scenario.routes.values()) / len(scenario.routes)


def escolher_cenario(
    cenarios: List[Scenario],
    config: Config,
) -> Scenario:
    """Aplica a regra de ponderação completude x valor (ver
    `selection_rule.py`) para escolher, dentre os cenários construídos com
    diferentes estratégias, qual será o resultado final da roteirização."""
    candidatos = [
        Candidato(item=c, valor=c.total_re, completude=scenario_completude_media(c, config))
        for c in cenarios
    ]
    escolhido = escolher_por_completude_x_valor(candidatos, threshold=config.threshold_completude_pct)
    return escolhido.item


@dataclass
class ResultadoRoteirizacao:
    cenario_escolhido: Scenario
    todos_cenarios: Dict[str, Scenario]
    metrics: pd.DataFrame
    resumo: dict


def montar_resultado(cenarios: List[Scenario], config: Config) -> ResultadoRoteirizacao:
    escolhido = escolher_cenario(cenarios, config)
    metrics = scenario_metrics(escolhido, config)
    resumo = {
        "estrategia_escolhida": escolhido.estrategia,
        "n_equipes": len(escolhido.routes),
        "total_servicos": int(metrics["n_servicos"].sum()),
        "total_km": round(float(metrics["km_percorridos"].sum()), 2),
        "total_valor_esperado": round(float(metrics["valor_esperado_total"].sum()), 2),
        "total_custo_deslocamento": round(float(metrics["custo_deslocamento"].sum()), 2),
        "total_valor_liquido": round(float(metrics["valor_liquido"].sum()), 2),
        "completude_media_pct": round(100 * scenario_completude_media(escolhido, config), 1),
        "comparativo_cenarios": {
            c.estrategia: {
                "valor_total": round(c.total_re, 2),
                "completude_media_pct": round(100 * scenario_completude_media(c, config), 1),
                "km_total": round(c.total_km, 2),
            }
            for c in cenarios
        },
    }
    return ResultadoRoteirizacao(
        cenario_escolhido=escolhido,
        todos_cenarios={c.estrategia: c for c in cenarios},
        metrics=metrics,
        resumo=resumo,
    )
