"""
routeopt
========

Pacote de roteirização simultânea multi-equipe para operações de suspensão
(corte) de energia por inadimplência.

Módulos principais:

- config          : parâmetros do modelo (todos parametrizáveis)
- data            : carga/validação da base de UCs e gerador de dados sintéticos
- distances       : provedores de distância (haversine, rede viária via PBF, OSM ao vivo)
- seeds           : seleção das UCs candidatas a serem início de roteiro
- geometry        : detecção de cruzamento geométrico entre rotas
- routing         : construção heurística de uma rota individual (orienteering)
- multi_team      : orquestração simultânea de N equipes com restrições cruzadas
- selection_rule  : regra de ponderação "completude vs. valor" (20%)
- evaluation      : métricas, custo por km e comparação de cenários
- viz             : mapas e gráficos de conferência
- optimizer       : classe de fachada que amarra o pipeline ponta-a-ponta
"""

__version__ = "0.1.0"
