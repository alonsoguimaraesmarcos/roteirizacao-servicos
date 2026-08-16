"""
Parâmetros do modelo de roteirização.

Todos os valores abaixo são os "defaults" de exemplo — a ideia é que o
Config seja instanciado (ou carregado de um .yaml/.json/.env) por execução,
sem precisar tocar em código para recalibrar o modelo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class VehicleType(str, Enum):
    """Natureza da equipe. Equipes de mesma natureza não podem ter rotas que
    se cruzem geometricamente; equipes de naturezas distintas podem."""

    CARRO = "carro"   # dupla
    MOTO = "moto"     # individual


@dataclass
class Config:
    # ------------------------------------------------------------------
    # Capacidade e orçamento de cada equipe
    # ------------------------------------------------------------------
    max_servicos_por_equipe: int = 12          # "w" — nº máx. de cortes por equipe
    max_km_por_equipe: float = 25.0            # "y" — orçamento de deslocamento (km)

    # ------------------------------------------------------------------
    # Seleção de UCs-semente (ponto de início de um roteiro)
    # ------------------------------------------------------------------
    raio_semente_km: float = 3.0               # "x" — raio de busca ao redor da semente
    # "dbscan" (padrão): clustering por densidade (sklearn.cluster.DBSCAN,
    #     eps=raio_semente_km, min_samples=w) sobre TODA a base, priorizando
    #     clusters de maior RE total — ver routeopt.seeds.select_seed_candidates_dbscan
    # "amostra_aleatoria" (legado): sorteia até `amostra_sementes` UCs e
    #     checa a densidade uma a uma — ver routeopt.seeds.select_seed_candidates
    metodo_sementes: str = "dbscan"
    amostra_sementes: int = 40                 # só usado se metodo_sementes="amostra_aleatoria"
    semente_random_seed: Optional[int] = 42    # seed do sorteio (reprodutibilidade, método legado)

    # ------------------------------------------------------------------
    # Custos
    # ------------------------------------------------------------------
    custo_por_km: float = 15.0                 # R$/km rodado (ver README p/ sanity-check)

    # ------------------------------------------------------------------
    # Regra de ponderação completude x valor (ver routeopt.selection_rule)
    # ------------------------------------------------------------------
    threshold_completude_pct: float = 0.20     # "até 20% menor"

    # ------------------------------------------------------------------
    # Distâncias / mapas
    # ------------------------------------------------------------------
    # "haversine"    -> linha reta (sem dependências externas, default seguro)
    # "road_network" -> rede viária real lida de um arquivo .osm.pbf (Geofabrik)
    # "osm_live"     -> API pública do OSRM em tempo real (ver bloco abaixo
    #     e routeopt.distances.LiveOSMDistanceProvider — desativada por
    #     padrão, requer habilitar_osm_live_api=True conscientemente)
    distancia_metodo: str = "haversine"
    pbf_path: Optional[str] = None             # ex.: "data/paraiba-latest.osm.pbf"
    road_network_type: str = "driving"         # ver pyrosm.OSM.get_network(network_type=...)
    # [min_lon, min_lat, max_lon, max_lat] opcional — filtra o PBF na leitura
    # para só a região de interesse (ver routeopt.distances.bbox_from_center).
    # MUITO recomendado sempre que o extrato cobrir uma área bem maior que a
    # operacional (ex.: PBF do estado, roteirização de um bairro só) — sem
    # isso, o pyrosm carrega o arquivo INTEIRO na memória antes de qualquer
    # filtro, o que pode estourar MemoryError sem necessidade.
    pbf_bounding_box: Optional[list] = None

    # Acesso à API pública do OpenStreetMap/OSRM (router.project-osrm.org) em
    # tempo real. Mantido DESATIVADO por padrão — é um servidor de TESTE,
    # gratuito, mantido pela comunidade, com política de uso restrita (ver
    # docstring de LiveOSMDistanceProvider em routeopt/distances.py: ~1
    # requisição/segundo, proibido uso "pesado"/scraping, exige User-Agent
    # identificando sua aplicação de verdade, e exige atribuição a
    # "© OpenStreetMap contributors" + OSRM). Habilite conscientemente com
    # habilitar_osm_live_api=True (E distancia_metodo="osm_live") só depois
    # de ler essa política.
    habilitar_osm_live_api: bool = False
    osm_live_base_url: str = "https://router.project-osrm.org"  # só usado se habilitado
    # IMPORTANTE: personalize com o nome do seu projeto + um contato real
    # antes de usar além de testes pontuais — um User-Agent genérico/copiado
    # de outra aplicação viola a política de uso e pode ser bloqueado.
    osm_live_user_agent: str = "routeopt-corte-inadimplencia/1.0 (uso de teste)"
    # intervalo mínimo (segundos) entre requisições consecutivas ao OSRM —
    # 1.1s por padrão para respeitar com folga o limite de ~1 req/s da
    # política de uso do servidor público.
    osm_live_min_intervalo_seg: float = 1.1
    # nº máx. de coordenadas por requisição ao serviço de TABELA do OSRM
    # (/table/v1/...), usado para resolver a matriz de distância de uma
    # semente inteira numa única requisição em vez de uma por par. O
    # servidor público limita isso a ~100 coordenadas.
    osm_live_max_coords_tabela: int = 100

    # ------------------------------------------------------------------
    # Equipes desta execução: lista de (id_equipe, tipo_veiculo)
    # ------------------------------------------------------------------
    equipes: list = field(default_factory=lambda: [
        ("EQ-01", VehicleType.CARRO),
        ("EQ-02", VehicleType.CARRO),
        ("EQ-03", VehicleType.MOTO),
    ])

    # ------------------------------------------------------------------
    # Cruzamento de rotas
    # ------------------------------------------------------------------
    permitir_cruzamento_tipos_distintos: bool = True   # carro x moto pode cruzar
    proibir_cruzamento_mesmo_tipo: bool = True         # carro x carro / moto x moto não

    # ------------------------------------------------------------------
    # Motor de otimização: OR-Tools (2 fases) — ver routeopt/or_route_generation.py
    # e routeopt/or_mosaic_selection.py. É o motor padrão/único usado por
    # `RoteirizadorCorte`; a heurística gulosa antiga (routing.py /
    # multi_team.py) foi descontinuada como motor padrão e fica só como
    # referência/legado (ver README).
    # ------------------------------------------------------------------
    # Fase 1 (geração de candidatas): quantas UCs-semente (das mais densas)
    # viram uma rota candidata individual, cada uma resolvida de forma
    # independente maximizando RE - custo_por_km*km sujeito a w e y.
    n_rotas_candidatas: int = 50
    # tempo máximo (segundos) que o solver de roteamento gasta POR SEMENTE
    # na fase 1. Total ~ n_rotas_candidatas * or_tools_tempo_limite_seg no
    # pior caso (as soluções costumam ser encontradas bem antes do limite).
    or_tools_tempo_limite_seg: float = 5.0
    # limita quantas UCs entram no modelo de cada rota candidata (as mais
    # próximas da semente, dentro do orçamento y) — necessário para manter
    # o solver rápido em bases densas; não há perda de qualidade relevante
    # porque UCs fora do orçamento y nunca poderiam entrar na rota de
    # qualquer forma.
    or_tools_max_candidatos_por_semente: int = 120
    # tempo máximo (segundos) do solver CP-SAT na fase 2 (seleção do mosaico
    # de rotas sem sobreposição) — geralmente resolve em bem menos que isso.
    or_tools_tempo_limite_mosaico_seg: float = 15.0

    def validar(self) -> None:
        assert self.max_servicos_por_equipe > 0
        assert self.max_km_por_equipe > 0
        assert self.raio_semente_km > 0
        assert self.amostra_sementes > 0
        assert 0 <= self.threshold_completude_pct <= 1
        assert self.distancia_metodo in ("haversine", "road_network", "osm_live")
        assert self.metodo_sementes in ("dbscan", "amostra_aleatoria")
        assert self.n_rotas_candidatas > 0
        assert self.or_tools_tempo_limite_seg > 0
        assert self.or_tools_max_candidatos_por_semente > 0
        assert self.osm_live_min_intervalo_seg > 0
        assert self.osm_live_max_coords_tabela > 1
        if self.distancia_metodo == "road_network" and not self.pbf_path:
            raise ValueError(
                "distancia_metodo='road_network' requer 'pbf_path' apontando "
                "para um extrato .osm.pbf baixado do Geofabrik."
            )
        if self.distancia_metodo == "osm_live" and not self.habilitar_osm_live_api:
            raise ValueError(
                "distancia_metodo='osm_live' requer 'habilitar_osm_live_api=True' "
                "— confirmação consciente de que você leu a política de uso da "
                "API pública do OSRM (ver docstring de LiveOSMDistanceProvider "
                "em routeopt/distances.py) antes de fazer requisições reais."
            )
        # a janela de candidatos por semente (+1 pela própria semente) tem
        # que caber numa única requisição de tabela do OSRM
        if self.distancia_metodo == "osm_live" and (
            self.or_tools_max_candidatos_por_semente + 1 > self.osm_live_max_coords_tabela
        ):
            raise ValueError(
                "Com distancia_metodo='osm_live', "
                "'or_tools_max_candidatos_por_semente' + 1 (a própria semente) "
                f"não pode passar de 'osm_live_max_coords_tabela' "
                f"({self.osm_live_max_coords_tabela}) — o serviço de tabela do "
                "OSRM resolve a matriz de uma semente inteira numa única "
                "requisição, mas o servidor público limita quantas coordenadas "
                f"cabem nela. Reduza 'or_tools_max_candidatos_por_semente' para "
                f"no máximo {self.osm_live_max_coords_tabela - 1}."
            )
