"""
Fachada de alto nível: amarra todo o pipeline.

Motor padrão (`rodar`): OR-Tools em 2 fases —
    Fase 1 (`or_route_generation`): gera um pool de rotas candidatas, uma
        por UC-semente (as mais densas primeiro), cada uma resolvida com o
        solver de roteamento do OR-Tools maximizando
        RE_total - custo_por_km*km, sujeita a w (paradas) e y (km).
    Fase 2 (`or_mosaic_selection`): escolhe, via CP-SAT, a combinação
        ("mosaico") de rotas candidatas que preenche as vagas de equipe sem
        repetir UC e sem cruzar geometricamente duas rotas de mesma
        natureza, maximizando o valor total selecionado.

A heurística gulosa anterior (3 estratégias + regra dos 20%,
`multi_team.build_scenario`) foi descontinuada como motor padrão — fica
disponível só como referência/comparação em `rodar_heuristica_legado`.
"""
from __future__ import annotations

from typing import List, Optional

import pandas as pd

from .config import Config
from .distances import build_distance_provider
from .evaluation import ResultadoRoteirizacao, montar_resultado
from .multi_team import Scenario, build_scenario
from .or_mosaic_selection import selecionar_mosaico
from .or_route_generation import gerar_pool_de_rotas
from .routing import STRATEGIES
from .seeds import select_seed_candidates, select_seed_candidates_dbscan


class RoteirizadorCorte:
    def __init__(self, config: Config, distance_provider=None):
        """`distance_provider`, se informado, sobrescreve a fábrica padrão
        baseada em `config.distancia_metodo` — útil para injetar um provider
        já construído (ex.: `RoadNetworkDistanceProvider.from_graph(...)`
        com uma malha em memória, como no demo, ou um provider mockado em
        testes) sem precisar de um arquivo .osm.pbf em disco."""
        config.validar()
        self.config = config
        self.distance_provider = distance_provider or build_distance_provider(config)

    def _selecionar_sementes(self, df_clientes: pd.DataFrame):
        # garante candidatas suficientes para alimentar as n_rotas_candidatas da Fase 1
        top_k = max(self.config.amostra_sementes, self.config.n_rotas_candidatas)

        if self.config.metodo_sementes == "dbscan":
            seed_candidates = select_seed_candidates_dbscan(
                df_disponivel=df_clientes,
                raio_km=self.config.raio_semente_km,
                min_servicos=self.config.max_servicos_por_equipe,
                top_k=top_k,
            )
            dica = (
                "o DBSCAN não encontrou nenhum cluster denso o suficiente "
                f"(nenhuma UC tem >= {self.config.max_servicos_por_equipe} "
                f"vizinhas dentro de {self.config.raio_semente_km} km). "
                "Aumente 'raio_semente_km', reduza 'max_servicos_por_equipe' "
                "ou verifique a densidade da base."
            )
        else:
            seed_candidates = select_seed_candidates(
                df_disponivel=df_clientes,
                distance_provider=self.distance_provider,
                raio_km=self.config.raio_semente_km,
                min_servicos=self.config.max_servicos_por_equipe,
                amostra=top_k,
                random_seed=self.config.semente_random_seed,
            )
            dica = (
                "nenhuma UC amostrada tem pelo menos "
                f"{self.config.max_servicos_por_equipe} vizinhos dentro de "
                f"{self.config.raio_semente_km} km. Ajuste os parâmetros "
                "(raio_semente_km, amostra_sementes) ou verifique a densidade da base."
            )

        if not seed_candidates:
            raise ValueError(f"Nenhuma UC-semente válida encontrada: {dica}")
        return seed_candidates

    def rodar(self, df_clientes: pd.DataFrame) -> ResultadoRoteirizacao:
        """Motor padrão: OR-Tools (Fase 1 geração de candidatas + Fase 2
        seleção do mosaico sem sobreposição). Ver docstring do módulo."""
        seed_candidates = self._selecionar_sementes(df_clientes)

        pool_candidatas = gerar_pool_de_rotas(
            df_disponivel=df_clientes,
            seed_candidates=seed_candidates,
            distance_provider=self.distance_provider,
            config=self.config,
        )

        rotas_finais = selecionar_mosaico(pool_candidatas, self.config)
        if not rotas_finais:
            raise ValueError(
                "Nenhuma equipe pôde ser preenchida sem sobreposição de UC/"
                "cruzamento entre as rotas candidatas geradas. Aumente "
                "'n_rotas_candidatas' ou revise os parâmetros."
            )

        cenario = Scenario(estrategia="or_tools", routes=rotas_finais)
        return montar_resultado([cenario], self.config)

    # ------------------------------------------------------------------
    # Motor legado (heurística gulosa) — mantido só para referência/
    # comparação, não é mais o caminho padrão.
    # ------------------------------------------------------------------
    def rodar_heuristica_legado(
        self,
        df_clientes: pd.DataFrame,
        estrategias: Optional[List[str]] = None,
    ) -> ResultadoRoteirizacao:
        estrategias = estrategias or list(STRATEGIES.keys())
        seed_candidates = self._selecionar_sementes(df_clientes)

        cenarios = [
            build_scenario(
                df_disponivel=df_clientes,
                config=self.config,
                distance_provider=self.distance_provider,
                seed_candidates=seed_candidates,
                estrategia=nome,
            )
            for nome in estrategias
        ]
        return montar_resultado(cenarios, self.config)
