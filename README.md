# Roteirização de Equipes de Corte por Inadimplência

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/release/python-3110/)
[![Tests](https://github.com/SEU_USUARIO/SEU_REPOSITORIO/actions/workflows/tests.yml/badge.svg)](https://github.com/SEU_USUARIO/SEU_REPOSITORIO/actions/workflows/tests.yml)

Protótipo funcional de roteirização simultânea multi-equipe para operações de
suspensão de energia por inadimplência. A partir de uma base de unidades
consumidoras (UCs) com dívida e coordenadas, o motor seleciona pontos de
partida promissores (sementes), gera rotas candidatas respeitando um
orçamento de km e uma capacidade de serviços por equipe, e escolhe a
combinação de rotas sem UC repetida nem cruzamento entre equipes de mesma
natureza (carro x carro, moto x moto) — priorizando o maior valor total
recuperável.

> Documentação técnica completa (decisões de arquitetura, premissas
> assumidas, limitações conhecidas, justificativa do custo por km e mais):
> [docs/DOCUMENTACAO_TECNICA.md](docs/DOCUMENTACAO_TECNICA.md).

## Como funciona, em uma frase por etapa

1. **Seleção de sementes** (`routeopt/seeds.py`) — DBSCAN identifica as UCs
   com densidade de vizinhança suficiente para "encher" uma equipe.
2. **Geração de rotas candidatas** (`routeopt/or_route_generation.py`) — para
   cada semente, o solver de roteamento do OR-Tools monta a melhor rota
   possível a partir dela, sujeita ao orçamento de km e à capacidade de
   serviços.
3. **Seleção do mosaico final** (`routeopt/or_mosaic_selection.py`) — o
   CP-SAT escolhe, entre todas as rotas candidatas, o subconjunto que
   maximiza o valor total sem UC repetida nem cruzamento entre equipes de
   mesma natureza.
4. **Distância e geometria** (`routeopt/distances.py`) — por padrão sobre uma
   malha viária REAL lida de um arquivo `.osm.pbf` (ex.: extrato do
   Geofabrik); Haversine (linha reta) e a API pública do OSM/OSRM em tempo
   real também estão disponíveis como alternativas.

## Instalação rápida

Duas dependências que leem arquivos `.osm.pbf` (`pyrosm`/`cykhash`) exigem
compilador C/C++ no Windows — por isso há dois caminhos de instalação;
escolha um (não misture os dois no mesmo ambiente):

```bash
# Linux/macOS, ou Windows com "Microsoft C++ Build Tools" já instaladas:
pip install -r requirements.txt -r requirements-pbf.txt

# Windows sem compilador instalado (RECOMENDADO — evita baixar/instalar as
# Build Tools, que passam de 1 GB):
conda env create -f environment-pbf.yml
conda activate routeopt-pbf
```

## Rodando o demo

```bash
python3 run_demo.py
```

Isso carrega a planilha de exemplo (`data/ia_gen_imoveis_joao_pessoa_1000_linhas.xlsx`,
1000 UCs simuladas) e roteiriza sobre a malha viária real. **Você precisa
baixar e fornecer o seu próprio arquivo `.osm.pbf`** (ex.:
`paraiba-latest.osm.pbf` em
[download.geofabrik.de](https://download.geofabrik.de/south-america/brazil.html))
e salvá-lo em `data/` — sem ele, o script para com uma mensagem explicando
o que fazer. Detalhes completos, incluindo alternativas sem PBF, na
[documentação técnica](docs/DOCUMENTACAO_TECNICA.md#4-premissas-assumidas-leia-antes-de-usar-em-produção).

Saída gerada em `output/`: mapas estáticos por cenário avaliado, um mapa
interativo (folium) do cenário escolhido, um CSV com métricas por equipe e
um resumo executivo em JSON.

## Rodando os testes

```bash
python3 -m pytest tests/ -v
```

82 testes cobrindo cada peça do pipeline — nenhum faz requisição de rede
real nem depende de um arquivo `.osm.pbf` (usam uma malha viária sintética
equivalente). Roda automaticamente a cada push/PR via GitHub Actions (ver
`.github/workflows/tests.yml`).

## Estrutura do projeto

```
routeopt/            Pacote principal (config, dados, distâncias, sementes,
                      geração de rotas, seleção de mosaico, visualização)
tests/                82 testes automatizados (pytest)
data/                  Base de exemplo (.xlsx) — seu .osm.pbf também vai aqui
output/                 Saída do demo (gerada a cada rodada, não versionada)
docs/                    Documentação técnica aprofundada
run_demo.py                Script ponta-a-ponta
requirements.txt              Dependências do núcleo (pip)
requirements-pbf.txt           Dependências extras p/ ler .osm.pbf (pip)
environment-pbf.yml              Idem, via conda — recomendado no Windows
```

## Contribuindo

Veja [CONTRIBUTING.md](CONTRIBUTING.md) para como rodar os testes localmente,
o padrão de commits usado e como propor mudanças.

## Licença

Distribuído sob a licença MIT — veja [LICENSE](LICENSE) para o texto
completo.
