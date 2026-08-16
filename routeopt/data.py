"""
Carga e validação da base de UCs, e gerador de dados sintéticos.

Schema esperado (nomes de coluna fixos — ajuste os `RENAME_MAP` abaixo se a
sua base usar nomes diferentes):

    UC     : identificador único do cliente/unidade consumidora (str/int)
    DEB    : valor da dívida (R$)
    RE     : valor do retorno esperado (R$) = DEB * probabilidade de pagamento
    LONG   : longitude (graus decimais, WGS84)
    LAT    : latitude  (graus decimais, WGS84)
    CLASS  : classe de leitura (ex.: RESIDENCIAL, COMERCIAL, INDUSTRIAL, RURAL)
    GR     : grupo de leitura (ciclo de leitura/faturamento)
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = ["UC", "DEB", "RE", "LONG", "LAT", "CLASS", "GR"]

# Se a base real vier com outros nomes de coluna, mapeie aqui antes de validar.
RENAME_MAP = {
    # "id_cliente": "UC",
    # "vl_debito": "DEB",
}


def load_clients(csv_path: str, sep: str = ",") -> pd.DataFrame:
    """Carrega e valida a base de UCs a partir de um CSV."""
    df = pd.read_csv(csv_path, sep=sep)
    if RENAME_MAP:
        df = df.rename(columns=RENAME_MAP)
    validate_clients(df)
    return df


def load_clients_excel(xlsx_path: str, sheet_name=0, limpar_deb_negativo: bool = True) -> pd.DataFrame:
    """Carrega e valida a base de UCs a partir de um arquivo Excel (.xlsx) —
    para quando a base já vem pronta (real ou simulada), em vez de usar o
    gerador sintético (`generate_synthetic_clients`) ou um CSV
    (`load_clients`). Mesmo schema obrigatório (ver `REQUIRED_COLUMNS`);
    colunas extras na planilha (ex.: `BAIRRO_REF`) são mantidas sem
    problema, só não são validadas.

    `limpar_deb_negativo` (default True): bases simuladas por IA já vieram
    com uma pequena fração de linhas com `DEB` (e, por consequência, `RE`)
    negativo — o que não tem sentido de negócio (dívida não pode ser
    negativa) e faria `validate_clients` rejeitar a base inteira. Por
    padrão, essas linhas são DESCARTADAS (não zeradas — uma UC com dívida
    zerada ainda apareceria na base como candidata sem razão de negócio) e
    a quantidade removida é reportada. Defina `limpar_deb_negativo=False`
    para desligar essa limpeza e deixar `validate_clients` levantar o erro
    normalmente caso haja negativos (ex.: se você já limpou a planilha por
    fora e quer a validação estrita de volta)."""
    df = pd.read_excel(xlsx_path, sheet_name=sheet_name)
    if RENAME_MAP:
        df = df.rename(columns=RENAME_MAP)

    if limpar_deb_negativo and "DEB" in df.columns:
        invalidas = df["DEB"] < 0
        n_invalidas = int(invalidas.sum())
        if n_invalidas:
            ucs_exemplo = df.loc[invalidas, "UC"].tolist()[:10]
            print(
                f"[load_clients_excel] Removendo {n_invalidas} linha(s) com "
                f"DEB negativo (ruído da base — dívida não pode ser "
                f"negativa). UCs removidas (até 10 exemplos): {ucs_exemplo}"
                + (", ..." if n_invalidas > 10 else "")
            )
            df = df[~invalidas].reset_index(drop=True)

    validate_clients(df)
    return df


def validate_clients(df: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Colunas obrigatórias ausentes na base: {missing}")
    if df["UC"].duplicated().any():
        n = int(df["UC"].duplicated().sum())
        raise ValueError(f"Existem {n} UC(s) duplicada(s) na base.")
    for col in ("DEB", "RE", "LONG", "LAT"):
        if not pd.api.types.is_numeric_dtype(df[col]):
            raise ValueError(f"Coluna '{col}' deveria ser numérica.")
    if (df["DEB"] < 0).any() or (df["RE"] < 0).any():
        raise ValueError("DEB e RE não podem ser negativos.")
    if (df["LAT"].abs() > 90).any() or (df["LONG"].abs() > 180).any():
        raise ValueError("LAT/LONG fora do intervalo geográfico válido.")


# ---------------------------------------------------------------------------
# Gerador de dados sintéticos — área urbana de João Pessoa/PB
# ---------------------------------------------------------------------------

# Centros aproximados de alguns bairros de João Pessoa (lat, lon), usados
# apenas para dar realismo espacial (clusters) à base sintética. Não são
# limites oficiais de bairro, só pontos de referência para o gerador.
_BAIRROS_JP = {
    "Manaira":          (-7.0857, -34.8305),
    "Tambau":           (-7.1000, -34.8280),
    "Bessa":            (-7.0700, -34.8345),
    "Cabo Branco":      (-7.1470, -34.7970),
    "Centro":           (-7.1195, -34.8628),
    "Mangabeira":       (-7.1725, -34.8390),
    "Bancarios":        (-7.1470, -34.8460),
    "Valentina":        (-7.2100, -34.8380),
    "Cristo Redentor":  (-7.1350, -34.8580),
    "Jaguaribe":        (-7.1150, -34.8720),
    "Torre":            (-7.1280, -34.8570),
    "Agua Fria":        (-7.0900, -34.8600),
    "Grotao":           (-7.1600, -34.8600),
    "Gramame":          (-7.2350, -34.8250),
    "Funcionarios":     (-7.1550, -34.8180),
}

_CLASSES = ["RESIDENCIAL", "COMERCIAL", "INDUSTRIAL", "RURAL"]
_CLASS_WEIGHTS = [0.72, 0.20, 0.05, 0.03]


def generate_synthetic_clients(
    n: int = 600,
    seed: Optional[int] = 42,
    cluster_std_km: float = 0.9,
    n_grupos_leitura: int = 12,
    high_value_outlier_frac: float = 0.03,
) -> pd.DataFrame:
    """Gera uma base sintética de UCs plausível para a área urbana de
    João Pessoa/PB, distribuída em clusters ao redor de bairros reais.

    - LAT/LONG: coordenadas reais da cidade (por bairro, com espalhamento
      gaussiano em km convertido para graus).
    - DEB: dívida em R$, log-normal, com uma pequena fração de outliers de
      alto valor (para exercitar a regra de ponderação de 20%).
    - RE: retorno esperado = DEB * probabilidade de pagamento (Beta, com
      leve dependência da classe de leitura).
    """
    rng = np.random.default_rng(seed)

    bairros = list(_BAIRROS_JP.items())
    # nº de pontos por bairro proporcional a pesos aleatórios (bairros
    # "maiores" concentram mais UCs, como em uma cidade real). Usamos uma
    # multinomial para garantir contagens não-negativas que somam
    # exatamente n, mesmo quando n é pequeno (< nº de bairros).
    pesos = rng.dirichlet(np.ones(len(bairros)) * 2.0)
    contagens = rng.multinomial(n, pesos)

    km_per_deg_lat = 110.574
    rows = []
    uc_counter = 700_000_000

    for (nome_bairro, (lat0, lon0)), qtd in zip(bairros, contagens):
        km_per_deg_lon = 111.320 * np.cos(np.radians(lat0))
        lat_std = cluster_std_km / km_per_deg_lat
        lon_std = cluster_std_km / km_per_deg_lon

        lats = rng.normal(lat0, lat_std, qtd)
        lons = rng.normal(lon0, lon_std, qtd)

        classes = rng.choice(_CLASSES, size=qtd, p=_CLASS_WEIGHTS)
        grupos = rng.integers(1, n_grupos_leitura + 1, size=qtd)

        # dívida: log-normal (maioria de baixo/médio valor)
        deb = rng.lognormal(mean=5.6, sigma=0.8, size=qtd)  # ~ R$60 a R$1500 tipicamente
        # fração de outliers de altíssimo valor, mais dispersos geograficamente
        n_out = max(0, int(round(qtd * high_value_outlier_frac)))
        if n_out:
            idx_out = rng.choice(qtd, size=n_out, replace=False)
            deb[idx_out] *= rng.uniform(6, 18, size=n_out)
            # espalha mais esses pontos (clientes "de ponta", mais isolados)
            lats[idx_out] = lat0 + rng.normal(0, lat_std * 3.5, n_out)
            lons[idx_out] = lon0 + rng.normal(0, lon_std * 3.5, n_out)

        # probabilidade de pagamento reagindo à cobrança (Beta), levemente
        # maior para RESIDENCIAL/COMERCIAL do que INDUSTRIAL/RURAL
        base_alpha = np.where(np.isin(classes, ["RESIDENCIAL", "COMERCIAL"]), 3.0, 2.2)
        prob_pgto = rng.beta(base_alpha, 3.0, size=qtd)

        re = deb * prob_pgto

        for i in range(qtd):
            uc_counter += 1
            rows.append({
                "UC": uc_counter,
                "DEB": round(float(deb[i]), 2),
                "RE": round(float(re[i]), 2),
                "LONG": round(float(lons[i]), 6),
                "LAT": round(float(lats[i]), 6),
                "CLASS": classes[i],
                "GR": int(grupos[i]),
                "BAIRRO_REF": nome_bairro,  # só informativo, não faz parte do schema obrigatório
            })

    df = pd.DataFrame(rows)
    validate_clients(df)
    return df.sample(frac=1.0, random_state=seed).reset_index(drop=True)


# Centro de referência do bairro de Mangabeira/JP, útil para restringir uma
# execução a uma região específica (ex.: piloto operacional antes de rodar a
# cidade inteira).
MANGABEIRA_CENTER = _BAIRROS_JP["Mangabeira"]


def filter_by_radius(
    df: pd.DataFrame,
    center: tuple[float, float],
    raio_km: float,
) -> pd.DataFrame:
    """Filtra a base para as UCs dentro de `raio_km` (linha reta) de um
    ponto central. Útil para restringir uma execução a um bairro/região
    específica (ex.: `filter_by_radius(df, MANGABEIRA_CENTER, 10)`), sem
    depender de um distance provider específico — usa Haversine, que é
    sempre um limite inferior seguro da distância real de percurso (ver
    `routeopt.distances`)."""
    from .distances import HaversineDistanceProvider

    hav = HaversineDistanceProvider()
    mask = df.apply(lambda r: hav.distance(center, (r["LAT"], r["LONG"])) <= raio_km, axis=1)
    return df[mask].reset_index(drop=True)
