"""
Demo ponta-a-ponta: carrega a base de UCs de uma planilha real/simulada já
pronta (`data/ia_gen_imoveis_joao_pessoa_1000_linhas.xlsx`, 1000 casos), roda
a roteirização com o motor padrão (OR-Tools, 2 fases — ver
`routeopt/or_route_generation.py` e `routeopt/or_mosaic_selection.py`) sobre
a malha viária REAL lida de um arquivo `.osm.pbf` e produz:

    output/rotas_<estrategia>.png     -> mapa estático por cenário avaliado
                                          (TODAS as UCs disponíveis em cinza,
                                          as roteirizadas em destaque com
                                          linha tracejada)
    output/mapa_escolhido.html        -> mapa interativo do cenário final (folium)
    output/relatorio_rotas.csv        -> métricas por equipe do cenário final
    output/resumo.json                -> resumo executivo + comparação de cenários

Rode com:  python3 run_demo.py

-----------------------------------------------------------------------------
Sobre a base de UCs
-----------------------------------------------------------------------------
`load_clients_excel` carrega `PLANILHA_UCS` (ver constante abaixo) e descarta
automaticamente linhas com `DEB` negativo (ruído já observado nessa base
simulada — dívida não pode ser negativa; a remoção é reportada no console,
não é silenciosa). Para usar outra planilha, troque `PLANILHA_UCS` pelo
caminho do seu arquivo (mesmo schema: UC, DEB, RE, LONG, LAT, CLASS, GR) ou
use `routeopt.data.generate_synthetic_clients` para voltar à base sintética.

-----------------------------------------------------------------------------
Sobre a malha viária (PBF real, via conda/Miniforge no Windows)
-----------------------------------------------------------------------------
Este demo usa `RoadNetworkDistanceProvider` com um arquivo `.osm.pbf` REAL
(não a malha sintética, não a API ao vivo) — ver `PBF_PATH` abaixo. Passos:

    1. Baixe um extrato .osm.pbf em
       https://download.geofabrik.de/south-america/brazil.html — o extrato
       do ESTADO (ex. "paraiba-latest.osm.pbf") é suficiente e bem mais
       rápido que o do Nordeste inteiro.
    2. Coloque o arquivo baixado em `data/` (ou ajuste `PBF_PATH` abaixo
       para o caminho onde você salvou).
    3. No Windows, instale o suporte a PBF via conda/Miniforge (evita
       precisar de compilador C/C++ — ver README seção "Instalação"):
           conda env create -f environment-pbf.yml
           conda activate routeopt-pbf
       (Linux/macOS, ou Windows com Build Tools já instaladas: basta
       `pip install -r requirements.txt -r requirements-pbf.txt`.)

**MUITO IMPORTANTE — sempre passe `bounding_box=`** (via `bbox_from_center`,
usado abaixo): sem isso, o `pyrosm` carrega o extrato INTEIRO (todo o
estado, ou pior, toda a região Nordeste) na memória de uma vez antes de
qualquer filtro geográfico — o que já causou `MemoryError` num uso real
deste projeto, mesmo com um extrato "só" de um estado, porque a área
realmente usada aqui (raio de poucos km ao redor do centro dos dados) é uma
fração mínima do extrato inteiro. A bounding box abaixo é calculada a
partir do centro/raio REAL dos dados carregados (não um valor fixo de outra
região) — ver seção 4 do README para mais detalhes e alternativas
(malha sintética, API OSM ao vivo).
"""
from __future__ import annotations

import json
import os

from routeopt.config import Config, VehicleType
from routeopt.data import load_clients_excel
from routeopt.distances import RoadNetworkDistanceProvider, bbox_from_center, HaversineDistanceProvider
from routeopt.optimizer import RoteirizadorCorte
from routeopt.viz import plot_scenario_static, build_folium_map

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

PLANILHA_UCS = os.path.join(DATA_DIR, "ia_gen_imoveis_joao_pessoa_1000_linhas.xlsx")
PBF_PATH = os.path.join(DATA_DIR, "paraiba-latest.osm.pbf")

# margem de segurança (km) somada ao raio real dos dados carregados, para a
# bounding box do PBF não cortar rente à borda da área de roteirização
MARGEM_BBOX_KM = 2.0


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    print(f"1) Carregando base de UCs de {PLANILHA_UCS}...")
    df = load_clients_excel(PLANILHA_UCS)
    print(f"   {len(df)} UCs válidas carregadas")

    centro = (df["LAT"].mean(), df["LONG"].mean())
    haversine = HaversineDistanceProvider()
    # maior distância (linha reta) de qualquer UC até o centro dos dados —
    # define o raio real da bounding box do PBF (ver docstring acima)
    dist_max_km = max(haversine.distance(centro, (row.LAT, row.LONG)) for row in df.itertuples())
    raio_regiao_km = round(dist_max_km + MARGEM_BBOX_KM, 1)
    print(f"   centro: {centro}, raio até a UC mais distante: {dist_max_km:.2f} km "
          f"(+ {MARGEM_BBOX_KM} km de margem = bounding box de {raio_regiao_km} km)")

    if not os.path.exists(PBF_PATH):
        raise FileNotFoundError(
            f"Arquivo PBF não encontrado em '{PBF_PATH}'. Baixe um extrato "
            "em https://download.geofabrik.de/south-america/brazil.html "
            "(recomendado: o extrato do ESTADO, ex. 'paraiba-latest.osm.pbf') "
            f"e salve em '{DATA_DIR}', ou ajuste a constante PBF_PATH no "
            "topo deste arquivo para o caminho onde você salvou o seu. "
            "Ver a docstring deste arquivo e a seção 4 do README para mais "
            "detalhes (incluindo alternativas: malha sintética, API OSM ao vivo)."
        )

    print(f"2) Carregando malha viária real de {PBF_PATH} (bounding box: {raio_regiao_km} km)...")
    provider = RoadNetworkDistanceProvider(
        PBF_PATH,
        bounding_box=bbox_from_center(centro, raio_regiao_km),
    )
    print(f"   grafo com {provider.graph.number_of_nodes()} nós / {provider.graph.number_of_edges()} arestas")

    cfg = Config(
        max_servicos_por_equipe=10,        # w
        max_km_por_equipe=10.0,            # y
        raio_semente_km=4.0,               # x (usado só na seleção de sementes)
        amostra_sementes=40,
        custo_por_km=15.0,
        threshold_completude_pct=0.20,
        equipes=[
            ("EQ-01-CARRO", VehicleType.CARRO),
            ("EQ-02-CARRO", VehicleType.CARRO),
            ("EQ-03-MOTO", VehicleType.MOTO),
        ],
        n_rotas_candidatas=15,
        or_tools_tempo_limite_seg=3.0,
        or_tools_max_candidatos_por_semente=100,
    )

    print("3) Rodando roteirização com o motor OR-Tools (Fase 1: gerar candidatas / Fase 2: escolher mosaico)...")
    roteirizador = RoteirizadorCorte(cfg, distance_provider=provider)
    resultado = roteirizador.rodar(df)

    print("\n=== Resumo do cenário escolhido ===")
    for k, v in resultado.resumo.items():
        if k != "comparativo_cenarios":
            print(f"  {k}: {v}")
    print("  comparativo_cenarios:")
    for nome, info in resultado.resumo["comparativo_cenarios"].items():
        print(f"    - {nome}: {info}")

    print("\n=== Métricas por equipe (cenário escolhido) ===")
    print(resultado.metrics.drop(columns=["ucs"]).to_string(index=False))

    metrics_path = os.path.join(OUTPUT_DIR, "relatorio_rotas.csv")
    resultado.metrics.to_csv(metrics_path, index=False)

    resumo_path = os.path.join(OUTPUT_DIR, "resumo.json")
    with open(resumo_path, "w", encoding="utf-8") as f:
        json.dump(resultado.resumo, f, ensure_ascii=False, indent=2)

    print("\n4) Gerando mapas de conferência (todas as UCs disponíveis + rotas em destaque)...")
    for nome, cenario in resultado.todos_cenarios.items():
        png_path = os.path.join(OUTPUT_DIR, f"rotas_{nome}.png")
        plot_scenario_static(cenario, titulo=f"Cenário: {nome}", path_png=png_path, df_disponiveis=df)
        print(f"   {png_path}")

    html_path = os.path.join(OUTPUT_DIR, "mapa_escolhido.html")
    build_folium_map(resultado.cenario_escolhido, html_path, df_disponiveis=df)
    print(f"   {html_path}")

    print("\nOK — arquivos gerados em ./output")


if __name__ == "__main__":
    main()
