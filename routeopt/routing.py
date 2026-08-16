"""
Estruturas e funções de apoio para a construção de UMA rota de equipe.

A construção efetiva e SIMULTÂNEA de todas as equipes acontece em
`multi_team.py` (que usa as peças definidas aqui). Este módulo isola:

- a representação de uma rota (`Route`)
- as estratégias de pontuação (`ScoringStrategy`) usadas para decidir, a
  cada passo, qual é a "melhor próxima UC" a visitar
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Tuple

Coord = Tuple[float, float]  # (lat, lon)

EPS_KM = 1e-4  # evita divisão por zero quando duas UCs praticamente coincidem


@dataclass
class Route:
    team_id: str
    vehicle_type: str
    ucs: List[object] = field(default_factory=list)
    coords: List[Coord] = field(default_factory=list)   # só as PARADAS (UCs visitadas)
    path: List[Coord] = field(default_factory=list)      # geometria completa do trajeto
    total_km: float = 0.0
    total_re: float = 0.0
    total_deb: float = 0.0
    active: bool = True  # False quando a equipe não consegue mais estender a rota

    def add(self, uc, coord: Coord, re: float, deb: float, leg_km: float, leg_path: List[Coord] | None = None) -> None:
        """Adiciona uma nova parada. `leg_path` é a geometria (lista de
        pontos) do trajeto entre a parada anterior e esta — quando fornecida
        (provider de rede viária), é usada para desenhar a rota seguindo as
        ruas reais; senão, cai para o segmento reto entre as duas paradas."""
        if not self.coords:
            self.path.append(coord)
        elif leg_path and len(leg_path) >= 2:
            self.path.extend(leg_path[1:])  # evita duplicar o ponto de partida da perna
        else:
            self.path.append(coord)  # sem geometria detalhada -> segmento reto

        self.ucs.append(uc)
        self.coords.append(coord)
        self.total_km += leg_km
        self.total_re += re
        self.total_deb += deb

    @property
    def n_servicos(self) -> int:
        return len(self.ucs)

    def completude(self, w: int) -> float:
        return min(1.0, self.n_servicos / w) if w > 0 else 0.0


# Uma estratégia de pontuação recebe (re_valor, incremental_km) e devolve um
# score onde MAIOR é MELHOR. O candidato com maior score é escolhido a cada
# passo da construção gulosa (respeitados orçamento de km, capacidade w e a
# restrição de não-cruzamento).
ScoringStrategy = Callable[[float, float], float]


def score_valor_bruto(re_valor: float, incremental_km: float) -> float:
    """Estratégia 'ganancioso em valor': ignora a distância, sempre tenta
    pegar o cliente de maior retorno esperado disponível. Tende a produzir
    rotas de maior valor total, mas corre o risco de esgotar o orçamento de
    km perseguindo clientes distantes e não completar as w visitas."""
    return re_valor


def score_densidade_valor(re_valor: float, incremental_km: float) -> float:
    """Estratégia 'densidade de valor': maximiza retorno esperado por km
    percorrido. Tende a produzir rotas mais compactas/completas."""
    return re_valor / max(incremental_km, EPS_KM)


def score_vizinho_mais_proximo(re_valor: float, incremental_km: float) -> float:
    """Estratégia 'vizinho mais próximo': ignora o valor, sempre pega o
    cliente mais perto. Baseline de máxima completude (mínimo deslocamento),
    útil como extremo de comparação na regra de ponderação (ver
    `selection_rule.py`)."""
    return -incremental_km


STRATEGIES: dict[str, ScoringStrategy] = {
    "valor_bruto": score_valor_bruto,
    "densidade_valor": score_densidade_valor,
    "vizinho_mais_proximo": score_vizinho_mais_proximo,
}
