# Documentação técnica — Roteirização de Equipes de Corte por Inadimplência

> **Este é o documento técnico aprofundado** (decisões de arquitetura,
> premissas assumidas, limitações conhecidas, justificativa do custo/km,
> etc.). Para instalar e rodar o projeto rapidamente, comece pelo
> [README.md](../README.md) na raiz do repositório — ele cobre quick start,
> estrutura de pastas e os comandos essenciais. Volte aqui quando quiser
> entender o *porquê* de cada decisão, não só o *como* rodar.

Protótipo funcional de roteirização simultânea multi-equipe para operações de
suspensão de energia, com seleção de UCs-semente, restrição de não-cruzamento
entre equipes de mesma natureza, orçamento de km e capacidade de serviços por
equipe, e uma regra de negócio para decidir entre um roteiro de maior valor
(mas incompleto) e um roteiro mais completo (mas de valor um pouco menor).

A base de UCs padrão do demo é **`data/ia_gen_imoveis_joao_pessoa_1000_linhas.xlsx`**,
uma planilha com 1000 casos simulados sobre coordenadas reais da área urbana
de João Pessoa/PB (ver `routeopt.data.load_clients_excel`). O gerador
sintético antigo (`generate_synthetic_clients`, base maior e cobrindo a
cidade inteira) continua disponível em `routeopt/data.py` como alternativa —
ver comentário no topo de `run_demo.py`.

## 1. Estrutura do projeto

```
routeopt/
  config.py               Config: todos os parâmetros do modelo (w, x, y, custo/km, OR-Tools, ...)
  data.py                  Carga/validação da planilha real (.xlsx/.csv) + gerador sintético (João Pessoa)
  distances.py             Provedores de distância: Haversine, rede viária (PBF — padrão do
                             run_demo.py), OSM ao vivo (OSRM, alternativa — ver seção 4.2)
  synthetic_road_grid.py    Malha viária SINTÉTICA (grade) usada só nos testes/validação — ver seção 4
  seeds.py                  Seleção de UCs-semente: DBSCAN (padrão) ou amostra aleatória — ver seção 2.1
  geometry.py               Detecção de cruzamento geométrico entre rotas (Shapely)
  routing.py                 Estrutura de rota (Route: paradas + geometria do trajeto)
  or_route_generation.py      MOTOR PADRÃO — Fase 1: gera rotas candidatas com o solver de
                                roteamento do OR-Tools (maximiza RE - custo*km, sujeito a w e y)
  or_mosaic_selection.py       MOTOR PADRÃO — Fase 2: escolhe (via CP-SAT) o "mosaico" de rotas
                                candidatas sem UC repetida nem cruzamento de mesma natureza
  evaluation.py               Métricas, custo, formatação do resultado final
  viz.py                       Mapa estático (matplotlib) e mapa interativo (folium) — ver seção 2.1
  optimizer.py                 Fachada: RoteirizadorCorte.rodar(df) (OR-Tools) — ver seção 2
  multi_team.py, selection_rule.py   MOTOR LEGADO (heurística gulosa) — não é mais o padrão,
                                mantido só como referência/comparação — ver seção 2.2
tests/                         82 testes automatizados (pytest) cobrindo cada peça acima
                                  (nenhum faz requisição de rede real — APIs externas são mockadas)
data/                           ia_gen_imoveis_joao_pessoa_1000_linhas.xlsx (base padrão do demo,
                                  1000 UCs) — coloque aqui também o seu .osm.pbf (ver abaixo)
output/                          Saída do demo: mapas, CSV de rotas, resumo.json (vazio no zip —
                                  só é preenchido quando você roda run_demo.py com seu próprio PBF)
run_demo.py                       Script ponta-a-ponta (planilha real + PBF real via conda/Miniforge)
requirements.txt                    Dependências do núcleo (sem PBF real) — versões travadas
requirements-pbf.txt                 Dependências extras para ler .osm.pbf real (pip) — versões travadas
environment-pbf.yml                   Idem, via conda/mamba — RECOMENDADO no Windows (ver abaixo)
```

### Como rodar

O `run_demo.py` atual carrega a planilha real (`data/ia_gen_imoveis_joao_pessoa_1000_linhas.xlsx`,
já incluída neste zip) e roteiriza sobre a malha viária REAL lida de um
arquivo `.osm.pbf` (ex.: extrato do estado da Paraíba, baixado do
Geofabrik) — **você precisa baixar e fornecer esse arquivo PBF**, ver passo
3 abaixo. Com o deslocamento de cada equipe limitado a **10 km**
(`max_km_por_equipe=10`) e o raio de densidade de semente em **4 km**
(`raio_semente_km=4`).

```bash
# 1) Instale as dependências (2 caminhos — escolha um, não misture):

# 1a) Linux/macOS, ou Windows com "Microsoft C++ Build Tools" já instaladas:
pip install -r requirements.txt -r requirements-pbf.txt

# 1b) Windows SEM compilador instalado (RECOMENDADO — evita baixar/instalar
#     as Build Tools, que passam de 1 GB):
conda env create -f environment-pbf.yml
conda activate routeopt-pbf

# 2) Rode a suíte de testes (não precisa do PBF real — usa malha sintética):
python3 -m pytest tests/ -v

# 3) Baixe um extrato .osm.pbf em
#    https://download.geofabrik.de/south-america/brazil.html (o extrato do
#    ESTADO, ex. "paraiba-latest.osm.pbf", é suficiente e bem mais rápido
#    que o do Nordeste inteiro) e salve em data/. Depois:
python3 run_demo.py
```

A suíte de testes NÃO precisa do PBF real nem faz nenhuma requisição de
rede (usa malha sintética via `RoadNetworkDistanceProvider.from_graph` e
mocks para a API ao vivo — ver `tests/test_live_osm.py`). Só `run_demo.py`
exige o arquivo PBF (levanta um `FileNotFoundError` com instruções claras
se ele não estiver em `data/`).

O motivo de existirem 2 caminhos de instalação: `pyrosm` (usado só para ler
o PBF) depende de `cykhash`, que não publica wheel pré-compilada para
Windows no PyPI — só via conda-forge. Detalhes completos na seção 4.

**Alternativas ao PBF real** (sem precisar baixar nenhum arquivo): a malha
viária sintética (usada pelos testes) ou a API pública do OSM/OSRM em tempo
real (`distancia_metodo="osm_live"`, ver seção 4.2 — política de uso
restrita, rodada mais lenta por causa do rate limit). Para usar qualquer
uma delas em vez do PBF, troque o bloco que monta o `provider` em
`run_demo.py`.

## 2. Como o modelo funciona (motor padrão: OR-Tools, 2 fases)

`RoteirizadorCorte.rodar(df)` resolve o problema em duas fases, cada uma com
o solver do OR-Tools mais adequado a ela:

**Fase 1 — geração de rotas candidatas** (`or_route_generation.py`, solver de
roteamento `ortools.constraint_solver.routing`):

1. Seleciona as UCs-semente (`seeds.py`) — por padrão via **DBSCAN**
   (`metodo_sementes="dbscan"`), que varre a base inteira em busca de
   pontos com pelo menos `w` vizinhas num raio de `x` km
   (`raio_semente_km`) — região densa o bastante para "encher" uma equipe
   — priorizando as regiões (clusters) de maior RE total. Ver seção 2.1
   para os detalhes e para a alternativa legada (amostragem aleatória).
   Esse raio `x` é usado **só** para essa validação de densidade da
   semente; não é uma restrição adicional sobre a rota em si (a única
   restrição de distância dentro da rota é o orçamento `y`).
2. Para cada uma das `n_rotas_candidatas` sementes mais densas (default 50),
   resolve — de forma **independente**, uma por semente — o problema:

   > maximizar `RE_total - custo_por_km * km_percorridos`,
   > sujeito a no máximo `w` paradas e no máximo `y` km percorridos.

   Isso é modelado como um problema de "orienteering"/prize-collecting VRP:
   cada UC candidata (menos a própria semente, que é sempre visitada) é
   OPCIONAL — o OR-Tools decide visitá-la ou não, "pagando" como penalidade
   o RE dela caso opte por não visitar (`RoutingModel.AddDisjunction`). A
   rota é ABERTA (não volta à semente), modelada com um nó virtual de
   "fim de rota" de custo zero.
3. Resultado: um **pool** de até 50 rotas candidatas, cada uma já
   individualmente otimizada — mas possivelmente competindo pela mesma UC de
   alto valor, ou (se vierem a ser atribuídas a 2 equipes de mesma natureza)
   se cruzando geometricamente, já que cada uma foi resolvida sem saber da
   existência das outras.

**Fase 2 — seleção do "mosaico"** (`or_mosaic_selection.py`, CP-SAT):

4. Das rotas candidatas geradas, escolhe a combinação — uma por vaga de
   equipe (`config.equipes`) — que:
   - nunca repete uma UC entre rotas selecionadas;
   - nunca cruza geometricamente 2 rotas atribuídas ao MESMO tipo de veículo
     (carro-carro / moto-moto — carro-moto pode cruzar livremente);
   - maximiza o valor total (soma de RE) das rotas escolhidas.
   É modelado como um problema de "conjunto independente de peso máximo"
   (cada rota é um nó; um conflito de UC ou de cruzamento vira uma aresta
   proibindo as duas pontas juntas), resolvido de forma exata com CP-SAT.

O resultado final (`ResultadoRoteirizacao`) usa exatamente a mesma estrutura
de dados (`Route`, métricas, mapas) de antes — então tudo em `viz.py` e
`evaluation.py` funciona sem alteração, independente do motor usado.

### 2.1 Seleção de sementes: DBSCAN (padrão) vs. amostragem aleatória (legado)

`Config.metodo_sementes` escolhe entre 2 formas de resolver a MESMA regra de
negócio ("uma UC só é semente válida se houver pelo menos `w` UCs num raio de
`x` km ao redor dela"):

- **`"dbscan"` (padrão)** — `select_seed_candidates_dbscan` roda
  `sklearn.cluster.DBSCAN` (métrica haversine) sobre **todas** as UCs
  disponíveis, com `eps=raio_semente_km` e `min_samples=max_servicos_por_equipe`.
  A sacada é que essa configuração do DBSCAN é **matematicamente idêntica**
  à regra de negócio: um "ponto-núcleo" do DBSCAN é, por definição, um ponto
  com pelo menos `min_samples` vizinhos dentro de `eps` — exatamente a
  condição de "semente válida". Ou seja, o clustering não é uma heurística
  aproximada aqui, é a MESMA checagem de densidade, só que:
  - **exaustiva**: olha a base inteira, não uma amostra aleatória de até
    `amostra_sementes` pontos — não corre o risco de nunca sortear a UC que
    ficaria no meio da região mais densa;
  - **eficiente**: usa `BallTree`/`ball_tree` internamente (busca em árvore),
    não um laço de força bruta por candidata.

  Priorização das candidatas resultantes: primeiro pelo RE **total do
  cluster** (regiões mais "ricas" primeiro), depois pelo RE somado da
  própria vizinhança de cada ponto-núcleo (desempate por micro-localização
  dentro do cluster). Depois disso, uma etapa de **diversificação espacial**
  gulosa garante que as candidatas devolvidas (até `top_k`, alimentando a
  Fase 1) não fiquem todas amontoadas no mesmo pedacinho do cluster mais
  valioso — só aceita uma nova candidata se ela estiver a pelo menos
  `raio_semente_km` (configurável via o parâmetro interno
  `diversificar_min_sep_km`) de todas as já escolhidas, preenchendo o
  restante sem essa exigência se não houver candidatas diversas o
  suficiente. **Sem essa etapa**, sementes vizinhas geram rotas candidatas
  quase idênticas na Fase 1, competindo pelas mesmas UCs — na prática, isso
  chegou a deixar só 1 de 3 equipes preenchida na Fase 2 antes da correção
  (ver `tests/test_seeds_dbscan.py::test_top_k_diversifies_spatially_instead_of_bunching_up`,
  o teste de regressão desse cenário).
- **`"amostra_aleatoria"` (legado)** — `select_seed_candidates`, o
  comportamento original: sorteia até `amostra_sementes` UCs (seed
  reprodutível via `semente_random_seed`) e testa a densidade de cada uma
  por força bruta (ou via o atalho `single_source`, quando o provider
  oferece — ver abaixo). Mantido por simplicidade/transparência e para
  comparação; tende a perder regiões densas que não caem na amostra em
  bases grandes.

Ambos os métodos são usados igualmente pelos dois motores (`rodar` e
`rodar_heuristica_legado`), já que a seleção de sementes é uma etapa
compartilhada (`RoteirizadorCorte._selecionar_sementes`).

### 2.2 Visualização (`routeopt/viz.py`)

Os dois mapas gerados (`output/rotas_<estrategia>.png` estático e
`output/mapa_escolhido.html` interativo) seguem a mesma convenção visual:

- **Todas as UCs disponíveis nesta rodada** (roteirizadas ou não) aparecem
  como pontinhos cinza-claro — passe `df_disponiveis=df` para
  `plot_scenario_static(...)` / `build_folium_map(...)` (é o que
  `run_demo.py` já faz). Antes, só as UCs que entravam em alguma rota
  apareciam no mapa; agora dá pra ver o "estoque" inteiro de candidatas.
- **As UCs selecionadas** por alguma equipe aparecem com destaque: marcador
  maior, cor da equipe, borda preta — e uma **estrela** na semente (1ª
  parada) de cada rota.
- **As rotas são desenhadas como linha TRACEJADA** (`linestyle="--"` no
  matplotlib; `dash_array="10,8"` no folium) ligando as paradas — e a
  geometria da linha segue `route.path`, que é o **trajeto real na malha
  viária** quando o provider é `RoadNetworkDistanceProvider` (nós
  intermediários do grafo entre uma parada e outra, não só os extremos), ou
  o segmento reto entre paradas quando o provider é o Haversine.
- No mapa interativo (folium), cada equipe é uma camada independente
  (`LayerControl` no canto superior direito) — dá pra ligar/desligar rotas
  individualmente para inspecionar cruzamentos.

**Sobre a rota não seguir as ruas no mapa**: se ao abrir `mapa_escolhido.html`
a linha tracejada aparece cortando quarteirões em vez de seguir as ruas reais
do fundo do mapa (tiles), é porque o cálculo de distância/geometria está
rodando em modo `"haversine"` (linha reta) — troque para
`distancia_metodo="road_network"` com um PBF real, ou injete um
`RoadNetworkDistanceProvider` como no `run_demo.py` (ver seção 4 abaixo:
**é exatamente esse o ponto a alterar**).

### 2.3 Motor legado (heurística gulosa)

A versão anterior deste projeto usava uma heurística gulosa própria
(`multi_team.build_scenario`, acessível via
`RoteirizadorCorte.rodar_heuristica_legado(df)`): construía as rotas de
todas as equipes SIMULTANEAMENTE por rodadas (cada equipe estendia sua rota
em um passo por vez, a UC escolhida saía do pool global na hora), repetia
isso com 3 critérios diferentes de "qual é a melhor próxima UC"
(`valor_bruto`, `densidade_valor`, `vizinho_mais_proximo`), e escolhia entre
os 3 cenários resultantes com a regra de ponderação completude x valor (ver
seção 4). Essa heurística **não é mais o motor padrão** — ela é rápida
(segundos, mesmo em bases grandes) mas não tem garantia de qualidade. No
mesmo cenário de teste (Mangabeira, `w=10`, `y=10km`, 3 equipes, malha
viária sintética, sementes via **DBSCAN** — o padrão atual, usado por ambos
os motores), o motor OR-Tools encontrou **R$ 39.957,59** de valor total
contra **R$ 26.049,97** da heurística (estratégia `densidade_valor`) — cerca
de **53% a mais**, com a mesma completude (100% dos serviços em ambos). O
código da heurística continua no repositório, testado, para quem quiser
comparar as duas abordagens ou usá-la como fallback rápido em bases muito
grandes.

## 3. Parâmetros (todos em `routeopt/config.py`)

| Parâmetro | Significado | Default |
|---|---|---|
| `max_servicos_por_equipe` (w) | nº máx. de cortes por equipe | 12 |
| `max_km_por_equipe` (y) | orçamento de deslocamento por equipe | 25 km |
| `raio_semente_km` (x) | raio de densidade mínima para virar semente | 3 km |
| `metodo_sementes` | `"dbscan"` (padrão, exaustivo/clustering) ou `"amostra_aleatoria"` (legado) — ver seção 2.1 | `"dbscan"` |
| `amostra_sementes` | nº de UCs sorteadas para avaliar como semente (só usado se `metodo_sementes="amostra_aleatoria"`) | 40 |
| `custo_por_km` | custo operacional por km rodado | R$ 15,00 (ver seção 5) |
| `threshold_completude_pct` | tolerância de perda de valor da regra de ponderação | 20% |
| `distancia_metodo` | `"haversine"`, `"road_network"` (PBF) ou `"osm_live"` (API OSRM) | `"haversine"` |
| `pbf_path` | caminho do `.osm.pbf` (Geofabrik) quando `road_network` | `None` |
| `pbf_bounding_box` | `[min_lon,min_lat,max_lon,max_lat]` p/ filtrar o PBF na leitura (ver `bbox_from_center`, seção 4) | `None` |
| `habilitar_osm_live_api` | confirmação consciente p/ ligar a API pública do OSM (OSRM) — ver seção 4.2 | `False` |
| `osm_live_user_agent` | User-Agent enviado ao OSRM — **personalize antes de usar** (política de uso exige identificação) | genérico do projeto |
| `osm_live_min_intervalo_seg` | intervalo mínimo entre requisições ao OSRM (rate limit ~1 req/s) | 1,1 s |
| `osm_live_max_coords_tabela` | nº máx. de coordenadas por requisição de tabela do OSRM (limite do servidor público) | 100 |
| `equipes` | lista `(id, VehicleType.CARRO/MOTO)` | 2 carros + 1 moto |
| `n_rotas_candidatas` | Fase 1: nº de sementes com rota candidata gerada | 50 |
| `or_tools_tempo_limite_seg` | Fase 1: tempo máx. do solver por semente | 5,0 s |
| `or_tools_max_candidatos_por_semente` | Fase 1: nº máx. de UCs no modelo de cada rota candidata | 120 |
| `or_tools_tempo_limite_mosaico_seg` | Fase 2: tempo máx. do CP-SAT (seleção do mosaico) | 15,0 s |

## 4. Premissas assumidas (leia antes de usar em produção)

**Regra dos 20% (completude x valor) — agora só relevante para o motor
legado.** Com o motor OR-Tools, a troca completude-vs-valor já é resolvida
de forma ótima DENTRO de cada rota candidata pela própria função-objetivo da
Fase 1 (o solver só visita uma UC a mais se o RE dela compensar o custo do
desvio — é exatamente esse trade-off que a regra dos 20% tentava aproximar
heuristicamente). A regra continua implementada e testada
(`selection_rule.py`) porque é usada pelo motor legado
(`rodar_heuristica_legado`) para escolher entre as 3 estratégias
heurísticas. O texto original da regra, lido literalmente, compara "o valor
do roteiro incompleto" com "o próximo roteiro... de maior valor e mais
completo" — o que é autocontraditório (se o outro roteiro já tem maior
valor, a comparação seria trivial). A leitura de negócio que implementamos
é:

> Por padrão vence o roteiro de **maior valor agregado**. Mas se existir uma
> alternativa **mais completa** cujo valor total seja **no máximo 20% menor**
> que o do roteiro de maior valor, a alternativa mais completa vence mesmo
> tendo valor um pouco menor. Só quando a perda ao optar pela mais completa
> ultrapassa 20% é que o roteiro de maior valor (ainda que incompleto)
> prevalece. Com mais de duas opções, a comparação é encadeada da mais
> completa para a menos completa ("e assim por diante").

Isso está coberto por 6 testes em `tests/test_selection_rule.py` com números
de exemplo. **Recomendo validar essa leitura com quem escreveu a regra
original antes de colocar em produção** — é a única parte do enunciado onde
havia ambiguidade real de interpretação.

**Rota aberta, sem retorno a um depósito** — conforme combinado, a equipe
começa na UC-semente e encadeia as próximas paradas; o orçamento `y` é a soma
das pernas percorridas, sem exigir volta a um ponto de origem.

**Dados sintéticos** — gerados com `routeopt.data.generate_synthetic_clients`,
distribuídos em clusters ao redor de ~15 bairros reais de João Pessoa/PB
(Manaíra, Tambaú, Bessa, Cabo Branco, Centro, Mangabeira, Bancários,
Valentina, Cristo Redentor, Jaguaribe, Torre, Água Fria, Grotão, Gramame,
Funcionários), com dívida log-normal e ~3% de UCs "outlier" de dívida muito
alta e mais dispersas geograficamente — propositalmente incluídas para
exercitar a regra da seção anterior.

**Malha viária via PBF (Geofabrik) — método PADRÃO de `run_demo.py`, mas não
testada ponta-a-ponta com um arquivo PBF real neste ambiente de
desenvolvimento** (ver por quê logo abaixo — validada com malha sintética
equivalente). `RoadNetworkDistanceProvider` já lê qualquer extrato
`.osm.pbf` (via `pyrosm` + `networkx` para montar o grafo, com snap por
KD-Tree e o Dijkstra propriamente dito resolvido via
`scipy.sparse.csgraph.dijkstra` — implementação em C, necessária para não
travar com grafos de milhares de nós quando `single_source` é chamado
repetidamente, uma vez por semente/candidata, durante a geração de rotas;
o `networkx.single_source_dijkstra` puro-Python original chegava a levar
minutos no cenário do demo — expõe `path_coords(a, b)`, a geometria
real do trajeto, usada para desenhar a rota "sobreposta" ao mapa e para a
checagem de cruzamento seguir as ruas de verdade, não uma linha reta) e é
100% intercambiável com o provider Haversine — nenhuma outra parte do
código muda ao trocar um pelo outro. Porém, **o ambiente onde este código
foi desenvolvido não tem saída de rede para download.geofabrik.de** (só
para repositórios de pacotes — testei também Nominatim/OSRM/Overpass, todos
bloqueados), então não foi possível baixar um extrato real (nem o do
Nordeste, nem um estado menor como Paraíba) para testar com dados reais
aqui. A lógica de grafo/roteirização foi validada com grafos sintéticos em
grade (`tests/test_road_network.py`, `tests/test_path_coords.py`,
`tests/test_synthetic_road_grid.py`), que exercitam exatamente o mesmo
caminho de código.

**Instalação no Windows (leitura de PBF real)** — `pyrosm` depende de
`cykhash` (usado internamente para os índices de nós/vias), que só publica
código-fonte (`sdist`) para Windows no PyPI, não wheel pré-compilada. Um
`pip install -r requirements-pbf.txt` puro no Windows falha com
`error: Microsoft Visual C++ 14.0 or greater is required` a menos que você
já tenha um compilador C/C++ instalado. Duas saídas (confirmadas: testei a
resolução de dependências de cada uma nesse ambiente antes de recomendar):

1. **Recomendado — conda/mamba com o canal conda-forge**, que já publica
   `cykhash`, `pyrosm` e `geopandas` pré-compilados para Windows (win-64):
   ```bash
   conda env create -f environment-pbf.yml
   conda activate routeopt-pbf
   ```
   Sem precisar instalar nenhum compilador. Se ainda não tem conda/mamba,
   o instalador mais leve é o [Miniforge](https://github.com/conda-forge/miniforge)
   (já vem configurado com o canal conda-forge por padrão).
2. **Alternativa — instalar as "Microsoft C++ Build Tools"** e usar pip
   normalmente:
   ```
   https://visualstudio.microsoft.com/visual-cpp-build-tools/
   ```
   (workload "Desktop development with C++"; download de alguns GB) e então
   `pip install -r requirements.txt -r requirements-pbf.txt` — o `cykhash`
   é um pacote pequeno, compila rápido depois que o compilador está
   disponível.

Em Linux/macOS nenhum desses dois passos é necessário — `cykhash` publica
wheel pré-compilada normalmente nesses sistemas, então
`pip install -r requirements.txt -r requirements-pbf.txt` já resolve tudo.

**Como `run_demo.py` já usa a malha real** (nada a alterar no código — só
fornecer o arquivo):

1. Baixe um extrato `.osm.pbf` em
   https://download.geofabrik.de/south-america/brazil.html — para uma
   operação municipal/estadual, prefira o extrato do **estado** (ex.:
   `paraiba-latest.osm.pbf`, poucos MB) em vez do Nordeste inteiro (pode
   passar de 1 GB); para ainda mais rápido, recorte pela bounding box da
   cidade com `osmium extract` antes de carregar.
2. Salve o arquivo em `data/paraiba-latest.osm.pbf` (ou ajuste a constante
   `PBF_PATH` no topo de `run_demo.py` para o caminho onde você salvou).
   `run_demo.py` já monta o provider assim:

   ```python
   from routeopt.distances import RoadNetworkDistanceProvider, bbox_from_center
   # centro/raio calculados a partir da extensão real da planilha carregada
   # (não um valor fixo) — ver `centro`/`raio_regiao_km` em run_demo.py
   provider = RoadNetworkDistanceProvider(
       PBF_PATH,
       bounding_box=bbox_from_center(centro, raio_regiao_km),
   )
   roteirizador = RoteirizadorCorte(cfg, distance_provider=provider)
   ```

   (alternativa equivalente, sem passar `distance_provider=` explicitamente:
   defina `cfg.distancia_metodo="road_network"`, `cfg.pbf_path=PBF_PATH`
   e `cfg.pbf_bounding_box=bbox_from_center(...)`, e deixe `RoteirizadorCorte(cfg)`
   construir o provider sozinho via a fábrica em
   `distances.build_distance_provider`.)

   Se o arquivo não estiver em `data/`, `run_demo.py` levanta um
   `FileNotFoundError` com instruções (não falha silenciosamente nem cai
   para outro método).

Com isso, tanto o cálculo de distância/orçamento de km quanto o desenho das
rotas no mapa (`viz.py`, via `route.path`) e a checagem de cruzamento
(`geometry.py`, via `route.path` de cada equipe) passam a usar a malha
viária real automaticamente — é a mesma interface (`DistanceProvider`) em
todos os casos.

**Erro comum: `MemoryError` ao carregar o PBF.** Sem passar
`bounding_box=`, o `pyrosm` monta na memória os arrays de TODOS os nós/vias
do arquivo inteiro antes de aplicar qualquer filtro geográfico — mesmo o
extrato de um único estado pode ter nós suficientes para estourar a RAM
disponível numa máquina comum, especialmente quando a área realmente
roteirizada (ex.: raio de 10 km ao redor de um bairro) é uma fração mínima
do estado inteiro. `bbox_from_center(center, raio_km)` (`distances.py`)
constrói a bounding box `[min_lon, min_lat, max_lon, max_lat]` que o
`pyrosm` usa para filtrar NA LEITURA do arquivo — só a região de interesse
é carregada, o que reduz o uso de memória drasticamente. Alternativa
equivalente (útil se for rodar várias vezes sobre a mesma região): recortar
o PBF uma vez com `osmium extract -b <min_lon>,<min_lat>,<max_lon>,<max_lat> entrada.osm.pbf -o recorte.osm.pbf`
e apontar `pbf_path` para o recorte já pronto.

### 4.2 API pública do OSM ao vivo (OSRM) — `distancia_metodo="osm_live"` (ALTERNATIVA, não é o padrão atual)

`run_demo.py` usa PBF real por padrão (seção 4.1) — este método é uma
**alternativa** para quem não quer baixar/manter um arquivo `.osm.pbf`: em
vez de carregar qualquer arquivo, `LiveOSMDistanceProvider` consulta
distância e geometria de rota em tempo real em
https://router.project-osrm.org, o servidor de demonstração público mantido
pela comunidade OSM/FOSSGIS. Para usar, troque o bloco que monta o
`provider` em `run_demo.py` para construir um `LiveOSMDistanceProvider` (ver
`routeopt/distances.py`) em vez do `RoadNetworkDistanceProvider`.

**Desativado por padrão** — só faz requisições se
`Config.habilitar_osm_live_api=True` (é uma confirmação consciente de que
você leu a política de uso abaixo; `Config.validar()` recusa
`distancia_metodo="osm_live"` sem isso).

**Política de uso do servidor público** (ver
https://github.com/Project-OSRM/osrm-backend/wiki/API%20Usage%20Policy):

- **limite de ~1 requisição/segundo** — respeitado automaticamente por
  `osm_live_min_intervalo_seg` (default 1,1s, uma margem de segurança sobre
  o limite documentado) — `LiveOSMDistanceProvider._throttle()` espera o
  tempo necessário antes de cada requisição, então uma rodada inteira
  naturalmente demora minutos, não segundos;
- **uso "pesado"/scraping é proibido** — os mantenedores já afirmaram
  publicamente que mesmo 1 requisição a cada 3-5s de forma contínua já
  conta como uso pesado. Isto aqui é pensado para prototipagem/testes
  pontuais (como o demo), **não para uma rodada de produção real** com
  milhares de UCs e execuções frequentes;
- **`User-Agent` identificando sua aplicação de verdade é obrigatório** —
  `Config.osm_live_user_agent` vem com um valor genérico só para o teste do
  demo; **personalize com o nome do seu projeto + um contato real** antes
  de ir além de testes pontuais (um User-Agent genérico/copiado de outro
  app pode te deixar bloqueado);
- **atribuição obrigatória** a "© OpenStreetMap contributors" (licença
  ODbL) e ao projeto OSRM sempre que os dados/rotas forem exibidos a
  usuários finais (ex.: rodapé do mapa);
- **sem garantia de disponibilidade** — é um servidor de demonstração, sem
  SLA; trate falhas de rede como esperadas (`path_coords` já cai para a
  linha reta entre os pontos se a requisição de rota falhar por qualquer
  motivo, para nunca quebrar o pipeline);
- para volume real de produção, a recomendação oficial do próprio projeto
  OSRM é hospedar seu próprio `osrm-backend` (o mesmo motor, sobre o seu
  próprio PBF) ou usar um provedor comercial de roteirização.

**Evitando N² requisições (o problema real de usar uma API por HTTP para
roteirização em lote):** gerar a matriz de distância de 1 semente
candidata para o OR-Tools normalmente precisaria de uma requisição de rota
POR PAR de pontos — para 60 candidatas isso seriam ~3.600 requisições só
para 1 semente, inviável sob rate limit. Por isso
`LiveOSMDistanceProvider.matriz_em_lote_m` usa o serviço de **TABELA** do
OSRM (`/table/v1/...`), que resolve a matriz NxN inteira numa **única
requisição** — o servidor público limita isso a `osm_live_max_coords_tabela`
(default 100) coordenadas por requisição, o que `Config.validar()` já
confere contra `or_tools_max_candidatos_por_semente` (a janela de
candidatos por semente, +1 pela própria semente) para nunca deixar você
descobrir isso só em tempo de execução. `or_route_generation._matriz_distancias_m`
detecta esse método via duck-typing e o prefere sobre o atalho
`single_source` do `RoadNetworkDistanceProvider` quando ambos existem — ver
`routeopt/or_route_generation.py`.

Mesmo com a matriz resolvida em 1 requisição por semente, o total de uma
rodada ainda inclui 1 requisição de rota (`/route/v1/...`, para a geometria
real da "perna") por parada aceita em cada rota candidata final — se você
adotar esse método em vez do PBF, vale reduzir `n_rotas_candidatas` e
`or_tools_max_candidatos_por_semente` (os valores usados por `run_demo.py`
com PBF local, 15 e 100, geram muito mais requisições do que o rate limit
do servidor público aguenta numa rodada rápida) para uma rodada mais rápida
e mais respeitosa da política de uso. Isso não foi validado ponta-a-ponta
neste ambiente de desenvolvimento (sem saída de rede para
router.project-osrm.org, confirmado via teste manual) — a lógica está
coberta por 18 testes com `requests.get` mockado (`tests/test_live_osm.py`),
mas rode você mesmo numa máquina com acesso à internet antes de confiar no
resultado.

**Recorte geográfico da rodada.** `run_demo.py` calcula o centro e o raio da
bounding box do PBF diretamente da extensão real da planilha carregada
(distância até a UC mais distante do centro, `centro`/`raio_regiao_km` no
script) — não é um valor fixo de bairro. `cfg.max_km_por_equipe = 10.0`
limita o deslocamento de cada equipe independentemente disso. Para rodar
outra planilha/região, basta trocar `PLANILHA_UCS`; o cálculo de
centro/raio se ajusta sozinho, e todo o resto do pipeline (sementes, rotas,
cruzamento, escolha de cenário) já funciona igual para qualquer subconjunto
de UCs.

## 5. O custo de R$ 15/km faz sentido?

Fiz um levantamento rápido de referências de mercado (agosto/2026) para
custo total de frota leve no Brasil:

- Preço médio da gasolina no Brasil, primeira semana de agosto/2026: **R$ 6,55/L**
  ([Petrobras](https://precos.petrobras.com.br/precos-gasolina)).
- Simulações de custo total de frota leve (combustível + manutenção/pneus +
  depreciação + seguro/IPVA/licenciamento + rastreamento) apontam algo entre
  **R$ 1,00 e R$ 1,80/km** para carros de passeio/utilitários leves em
  2024/2025, com um exemplo detalhado fechando em R$ 1,15/km
  ([Edenred Mobilidade](https://blog.edenredmobilidade.com.br/gestao-de-frotas/custo-por-km-rodado/)).
- Tabelas de reembolso por km rodado no Brasil também decompõem o valor em
  combustível, depreciação, manutenção preventiva, seguro/impostos e limpeza
  ([Contele](https://blog.conteleteams.com.br/quanto-cobrar-por-km-rodado/)).

Ou seja: **R$ 15/km é ~8 a 15x maior** do que o custo de posse+operação de um
veículo leve típico no Brasil hoje. Isso não significa necessariamente que
está errado — só que provavelmente **não é só o custo do veículo**. Hipóteses
prováveis, em ordem de plausibilidade:

1. **O valor já embute o custo da mão de obra** (dupla de técnicos, ou
   motociclista) prorateado por km, não só o veículo. Nesse caso faz sentido
   ser bem mais alto que o custo puramente automotivo — mas aí a unidade
   "R$/km" mistura dois fenômenos com dinâmicas diferentes: custo de
   deslocamento (proporcional à distância) e custo de mão de obra (mais
   proporcional ao *tempo*, que inclui o tempo de execução do corte em campo,
   não só o trajeto).
2. **Custo de oportunidade / margem de segurança**: um valor "redondo e alto"
   usado deliberadamente para penalizar deslocamentos longos e priorizar
   densidade geográfica (o que, na prática, é exatamente o que a estratégia
   `densidade_valor` já faz na função-objetivo).
3. **Valor herdado de outra área/processo** (ex.: tabela de reembolso de
   viagens a serviço, frete, etc.) sem recálculo específico para esta
   operação.

**Recomendação**: separar o custo em componentes explícitos —
`custo_km_veiculo` (combustível + manutenção + depreciação + seguro, hoje na
faixa de R$1,00–1,80/km) e `custo_hora_equipe` (salário/encargos da dupla ou
do motociclista, aplicado ao tempo total do turno — deslocamento + execução
do serviço em campo, não só km) — e calibrar cada um com os dados reais de
frota e folha da empresa. Isso também deixa a função de custo mais correta
para comparar carro (dupla, mais caro por hora, mas atende mais serviços por
tempo?) com moto (individual, mais barata por km e por hora). O `Config`
já está preparado para essa evolução (é só trocar `custo_por_km` por dois
parâmetros e ajustar `evaluation.route_metrics`).

## 6. Limitações conhecidas do modelo atual (motor OR-Tools, 2 fases)

- **A decomposição em 2 fases não é um ótimo global conjunto.** A Fase 1
  resolve cada rota candidata de forma ÓTIMA para aquela semente
  isoladamente, e a Fase 2 escolhe de forma ÓTIMA (CP-SAT, exato) a melhor
  combinação DENTRE as candidatas geradas — mas isso não é matematicamente
  equivalente a resolver o problema conjunto (todas as equipes, todas as
  sementes possíveis, simultaneamente) em um único modelo. Na prática, isso
  significa que a qualidade da solução final depende de `n_rotas_candidatas`
  cobrir sementes "suficientemente boas" — poucas candidatas podem deixar
  valor na mesa; é um dial de qualidade x tempo de execução (mais candidatas
  = melhor mosaico possível, mais lento).
- **Cada rota candidata da Fase 1 "não sabe" que outras existem.** Duas
  sementes próximas tendem a gerar candidatas parecidas, competindo pelas
  mesmas UCs de alto valor — a Fase 2 resolve esse conflito escolhendo só
  uma das duas, mas o tempo gasto gerando a candidata descartada foi
  "desperdiçado". **Mitigado (parcialmente) desde a seleção de sementes via
  DBSCAN** (seção 2.1): a etapa de diversificação espacial já evita que as
  `n_rotas_candidatas` sementes fiquem todas amontoadas no mesmo pedacinho
  do cluster mais valioso, o que reduz bastante a sobreposição antes mesmo
  do solver da Fase 1 rodar. A limitação estrutural continua existindo
  (as candidatas ainda são resolvidas de forma independente, sem uma sobrar
  ciente da outra), só a causa mais comum de desperdício (sementes vizinhas
  demais) é que foi endereçada.
- **Tempo de execução escala com `n_rotas_candidatas × or_tools_tempo_limite_seg`**
  (Fase 1 resolve cada candidata de forma independente e sequencial). Para o
  cenário do demo (planilha real, ~1000 UCs, `n_rotas_candidatas=15`,
  `or_tools_tempo_limite_seg=3s`) a rodada completa leva cerca de 1 minuto;
  em produção, com valores maiores (`n_rotas_candidatas=50`,
  `or_tools_tempo_limite_seg=5s`), o tempo pode passar de 4 minutos —
  paralelizável (cada semente é independente), mas isso não está
  implementado ainda (ver seção 7).
- **A capacidade `w` conta a semente como 1 parada.** Isso é intencional
  (a semente também é uma UC sendo atendida), mas vale confirmar que é essa
  a intenção operacional (alternativa: `w` UCs *além* da semente).
- **Motor legado disponível como comparação/fallback**: em bases muito
  grandes onde mesmo `n_rotas_candidatas` pequeno não termina a tempo, a
  heurística gulosa (`rodar_heuristica_legado`) continua sendo uma opção
  rápida — ver seção 2.2 para o trade-off de qualidade observado.

## 7. Perguntas de avanço

### A ferramenta pode aprender a produtividade média da equipe com o tempo?

Sim, e é uma extensão natural. Hoje `w` (serviços/equipe) e `y` (km/equipe)
são parâmetros fixos definidos a priori. Com histórico real de execução
(quantos serviços cada equipe de fato completou, quanto tempo/km gastou, taxa
de sucesso do corte, taxa de pagamento pós-cobrança por classe/bairro), dá
para:

- Calcular `w` e `y` "realizados" por equipe/dia/região e comparar com o
  planejado, sinalizando quando os parâmetros globais estão desalinhados com
  a realidade de campo (ex.: equipes de moto em bairro X sistematicamente
  fazem 8 serviços, não os 12 configurados — sugerir baixar `w` só para
  aquele contexto).
- Modelar produtividade como função de covariáveis (bairro, classe de
  leitura, hora do dia, dupla específica) com um modelo simples de
  regressão/GBM, alimentando os parâmetros do próprio `Config` por
  segmento em vez de um valor único global.
- Tratar como um problema de otimização de parâmetros ao longo do tempo
  (ex.: um bandit contextual que testa pequenas variações de `w`/`raio_x` e
  aprende qual combinação maximiza valor líquido por equipe-dia).

O ponto-chave de engenharia: já registrar, desde a v1, um log estruturado de
"planejado vs. realizado" por rota (o `evaluation.route_metrics` já é o
formato certo para isso) — sem esse histórico, não há o que aprender depois.

### É possível integrar com dados em tempo real?

Sim. A arquitetura já favorece isso porque a lógica de roteirização é
desacoplada da fonte de distância (`DistanceProvider`) e da fonte de dados
(`DataFrame` de UCs disponíveis). Para tempo real seria necessário:

- Fonte de posição das equipes (GPS do app de campo) substituindo a "última
  coordenada da rota planejada" pela posição real, a cada evento relevante
  (serviço concluído, recusa, equipe parada).
- Reotimização **incremental**, não do zero: quando um serviço é concluído
  ou um cliente não é encontrado, remover essa UC do pool e rodar de novo só
  a Fase 1 (`or_route_generation.gerar_rota_candidata`) a partir da posição
  atual da equipe, com o `y` e o `w` já descontados do que foi consumido —
  é um solve pequeno (poucas dezenas/centenas de UCs no entorno, alguns
  segundos), não a rodada inteira do dia. Isso é uma mudança de "rodar uma
  vez, gerar CSV" para "expor um serviço" (fila de eventos + um endpoint
  "próxima parada sugerida").
- `LiveOSMDistanceProvider` (já implementado, disponível como alternativa —
  ver seção 4.2) para distância/geometria real sem depender de um PBF
  local. Para o cenário de "sugestão pontual" abaixo, a política
  de uso do servidor público (~1 req/s) já é suficiente — é bem menos
  requisições que uma rodada de roteirização em lote inteira. Para volume
  maior/produção, a mesma classe funciona apontando `base_url` para um
  `osrm-backend`/`Valhalla` self-hosted (mesma API, sem os limites do
  servidor de demonstração), considerando trânsito em tempo real se o
  roteador escolhido suportar isso.

### Nesse cenário em tempo real, a ferramenta pode sugerir pontos no entorno para cortar?

Sim — é uma extensão direta do mesmo mecanismo da Fase 1, só que disparado
por um evento em vez de rodar em lote: quando uma equipe termina um serviço
(ou o cliente está ausente/a residência está fechada), reconsulta-se o pool
de UCs *ainda não atendidas* dentro de um raio de "desvio aceitável" a
partir da posição atual da equipe, e roda-se de novo
`gerar_rota_candidata` com a semente = posição atual e `w`/`y` = o que
sobrou de capacidade/orçamento — o solver decide, com o mesmo objetivo de
sempre (maximizar RE - custo), qual é a melhor próxima UC (ou sequência de
UCs) a sugerir. O componente novo necessário é apenas: (1) uma API que
recebe "equipe X está em (lat,lon), sobrou Z km de orçamento e N serviços,
sugira a próxima parada", e (2) manter o pool de UCs disponíveis
sincronizado em tempo real (removendo UCs já atendidas por qualquer
equipe).

### Crítica geral ao modelo e pontos de melhoria

Resumo consolidado (parte já detalhada na seção 6):

1. **O motor OR-Tools (2 fases) é bem mais forte que a heurística gulosa
   (~53% mais valor no cenário de teste, seção 2.3), mas ainda não é um
   ótimo global comprovado** — é "ótimo por partes" (cada candidata é ótima
   para sua semente; a combinação final é ótima dentre as candidatas geradas), não
   um único modelo conjunto resolvendo todas as sementes e equipes ao mesmo
   tempo. Dá para chegar mais perto do ótimo teórico aumentando
   `n_rotas_candidatas`, ao custo de tempo de execução — ou paralelizando a
   Fase 1 (cada semente é 100% independente das outras, roda muito bem em
   `multiprocessing`/threads ou distribuído; não implementado ainda por
   simplicidade, mas é a otimização mais óbvia para produção).
2. **O custo de R$/km deveria ser decomposto** (veículo vs. mão de obra vs.
   tempo), conforme seção 5 — hoje ele funciona mais como um "peso" na
   função objetivo do que como um custo contábil real, o que é aceitável
   para a otimização em si, mas problemático se for usado também para
   reportar lucratividade da operação.
3. **A probabilidade de pagamento (que forma o RE) é o coração do modelo e
   está fora do escopo deste código** — ela vem de algum modelo preditivo
   anterior. Vale investir tanto ou mais nessa modelagem quanto na
   roteirização: um RE mal calibrado faz a rota "ótima" otimizar a métrica
   errada. Recomendo monitorar RE previsto vs. pagamento realizado por
   rota/UC para recalibrar esse modelo periodicamente — ele se conecta
   diretamente com a pergunta de "aprendizado com o tempo" acima.
4. **Definição de "cruzamento" pode ser refinada.** Hoje qualquer
   interseção geométrica entre os trajetos (mesmo tangenciar um ponto) é
   proibida entre equipes de mesma natureza. Vale checar com o time de
   campo se a intenção é evitar sobreposição de *território* (ex.: usar
   um buffer/corredor em vez de uma linha, ou comparar cascos convexos das
   áreas de atuação) em vez de estritamente a linha do trajeto — pode ser
   mais robusto a pequenas variações de rota no mundo real (trânsito,
   desvios).
5. **~~Sementes por amostragem aleatória~~ — implementado: seleção via
   DBSCAN é o padrão desde esta versão.** A sugestão original (pré-clustering
   ponderado por RE para propor sementes com base na densidade real dos
   dados, em vez de amostragem aleatória + filtro) foi implementada em
   `select_seed_candidates_dbscan` (`metodo_sementes="dbscan"`, ver seção
   2.1) — o método antigo continua disponível como
   `metodo_sementes="amostra_aleatoria"` para comparação/fallback. Próximo
   passo natural nessa frente: expor `eps`/`min_samples` do DBSCAN como
   parâmetros independentes de `raio_semente_km`/`max_servicos_por_equipe`
   (hoje acoplados 1:1 à regra de negócio original), para quem quiser
   sintonizar a densidade dos clusters sem mudar as restrições operacionais
   da rota.
6. **Equidade entre equipes não é considerada.** O modelo maximiza valor
   agregado total, mas pode gerar rotas muito desiguais (uma equipe com
   valor líquido de R$ 16 mil, outra com R$ 6 mil, como no demo). Se isso
   for um problema operacional (remuneração por produtividade, percepção de
   justiça), vale adicionar um termo de penalização por desigualdade
   (ex.: minimizar a variância do valor líquido entre equipes, com um peso
   configurável contra o valor total).

## Fontes usadas para o sanity-check de custo

- [Preço médio da gasolina no Brasil — Petrobras](https://precos.petrobras.com.br/precos-gasolina)
- [Custo por km rodado: como calcular corretamente — Edenred Mobilidade](https://blog.edenredmobilidade.com.br/gestao-de-frotas/custo-por-km-rodado/)
- [Quanto Cobrar por KM Rodado em 2026 — Contele](https://blog.conteleteams.com.br/quanto-cobrar-por-km-rodado/)
