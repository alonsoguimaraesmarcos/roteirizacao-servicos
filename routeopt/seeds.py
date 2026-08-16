"""
Seleção de UCs-semente: o ponto de partida de cada roteiro.

Duas implementações, mesma regra de negócio de base ("uma candidata só é
semente válida se houver pelo menos `w` UCs num raio de `x` km ao redor
dela"), duas formas de chegar lá:

    - `select_seed_candidates` (método legado, amostragem aleatória):
      sorteia até `amostra` UCs e checa a densidade de cada uma por força
      bruta (ou com o atalho `single_source` do provider de rede viária).
      Simples, mas só enxerga a densidade num subconjunto aleatório da
      base — pode deixar passar a melhor região se ela não caiu na amostra.

    - `select_seed_candidates_dbscan` (método padrão): usa DBSCAN
      (`sklearn.cluster.DBSCAN`, métrica haversine) para encontrar TODOS os
      "pontos-núcleo" da base inteira de uma vez — um ponto-núcleo é,
      por definição do próprio DBSCAN com `eps=raio_semente_km` e
      `min_samples=w`, exatamente uma UC com >= w vizinhas no raio x. Ou
      seja, o algoritmo de clustering resolve a MESMA checagem de
      densidade, só que de forma exaustiva (todas as UCs, não uma amostra)
      e eficiente (árvore de busca, não O(n²)). Os clusters resultantes são
      então ordenados pelo RE total acumulado (clusters "mais ricos"
      primeiro), e dentro de cada cluster as sementes candidatas são
      ordenadas pelo RE somado da própria vizinhança (desempate que
      prioriza também a micro-localização mais valiosa dentro do cluster).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

import numpy as np
import pandas as pd

from .distances import DistanceProvider, HaversineDistanceProvider

EARTH_RADIUS_KM = 6371.0088


@dataclass
class SeedCandidate:
    uc: object
    idx: int  # índice posicional no DataFrame de UCs disponíveis
    n_vizinhos: int  # quantas UCs (incl. a própria) há no raio x
    valor_local: float = 0.0   # soma do RE das UCs no raio x (desempate por valor)
    cluster_id: int = -1       # id do cluster DBSCAN de origem (-1 = não aplicável)
    valor_cluster: float = 0.0  # soma do RE de todo o cluster (prioridade principal no método DBSCAN)


def select_seed_candidates(
    df_disponivel: pd.DataFrame,
    distance_provider: DistanceProvider,
    raio_km: float,
    min_servicos: int,
    amostra: int = 40,
    random_seed: int | None = 42,
) -> List[SeedCandidate]:
    """Retorna a lista de candidatas a semente que atendem à densidade
    mínima, ordenada da mais densa (mais vizinhos) para a menos densa —
    critério de desempate simples e transparente para priorizar áreas mais
    "ricas" em serviços."""
    if len(df_disponivel) == 0:
        return []

    rng = np.random.default_rng(random_seed)
    n_amostra = min(amostra, len(df_disponivel))
    amostra_idx = rng.choice(df_disponivel.index.to_numpy(), size=n_amostra, replace=False)

    coords_all = list(zip(df_disponivel["LAT"], df_disponivel["LONG"]))
    idx_pos = {idx: pos for pos, idx in enumerate(df_disponivel.index)}

    haversine = HaversineDistanceProvider()
    is_road_provider = not isinstance(distance_provider, HaversineDistanceProvider)
    tem_single_source = hasattr(distance_provider, "single_source") and hasattr(distance_provider, "snap")

    candidatos: List[SeedCandidate] = []

    if is_road_provider and tem_single_source:
        # Caminho rápido: 1 Dijkstra (limitado por raio_km) por candidata a
        # semente, em vez de 1 Dijkstra por PAR (candidata, vizinho em
        # potencial) — essencial para não travar em bases grandes com
        # `RoadNetworkDistanceProvider` (ver `single_source`).
        node_counts: dict = {}
        for q in coords_all:
            node = distance_provider.snap(q)
            node_counts[node] = node_counts.get(node, 0) + 1

        for idx in amostra_idx:
            pos = idx_pos[idx]
            p = coords_all[pos]
            dist_m, _ = distance_provider.single_source(p, cutoff_km=raio_km)
            n_viz = sum(cnt for node, cnt in node_counts.items() if node in dist_m)
            if n_viz >= min_servicos:
                candidatos.append(SeedCandidate(uc=df_disponivel.loc[idx, "UC"], idx=idx, n_vizinhos=n_viz))
    else:
        # Filtro de "fase ampla" (broad phase) sempre em linha reta: como a
        # distância haversine é sempre <= à distância real de percurso, todo
        # ponto que está a <= raio_km por estrada também está a <= raio_km em
        # linha reta. Isso permite usar o Haversine (barato) para descartar a
        # maioria dos pares antes de chamar o provider "de verdade".
        for idx in amostra_idx:
            pos = idx_pos[idx]
            p = coords_all[pos]
            n_viz = 0
            for q in coords_all:
                d_hav = haversine.distance(p, q)
                if d_hav > raio_km:
                    continue  # não pode estar dentro do raio real também
                d = distance_provider.distance(p, q) if is_road_provider else d_hav
                if d <= raio_km:
                    n_viz += 1
            if n_viz >= min_servicos:
                candidatos.append(SeedCandidate(uc=df_disponivel.loc[idx, "UC"], idx=idx, n_vizinhos=n_viz))

    candidatos.sort(key=lambda c: c.n_vizinhos, reverse=True)
    return candidatos


def select_seed_candidates_dbscan(
    df_disponivel: pd.DataFrame,
    raio_km: float,
    min_servicos: int,
    top_k: Optional[int] = None,
    diversificar_min_sep_km: Optional[float] = None,
) -> List[SeedCandidate]:
    """Método padrão de seleção de sementes: DBSCAN sobre TODAS as UCs
    disponíveis (não uma amostra), com `eps=raio_km` e `min_samples=w`, para
    identificar as regiões com densidade suficiente para "encher" uma
    equipe — exatamente a mesma regra de negócio de antes, só que resolvida
    de forma exaustiva e eficiente via clustering em vez de amostragem +
    força bruta.

    Priorização: clusters com maior RE total primeiro; dentro de cada
    cluster, as UCs-núcleo (as elegíveis a semente) são ordenadas pelo RE
    somado da própria vizinhança no raio x.

    **Diversificação espacial**: um cluster grande e valioso pode ter
    centenas de pontos-núcleo praticamente colados uns nos outros — sem
    diversificação, as `top_k` primeiras candidatas ficariam todas
    amontoadas no mesmo pedacinho do cluster mais rico (boas candidatas
    individualmente, mas quase idênticas entre si), o que é ruim para a
    Fase 1 do OR-Tools: as rotas geradas a partir delas brigam pelas MESMAS
    UCs, sobrando pouca coisa pra Fase 2 combinar em equipes sem
    sobreposição. Por isso, após ordenar por prioridade (cluster ->
    vizinhança), aplicamos uma varredura gulosa que só aceita uma nova
    candidata se ela estiver a pelo menos `diversificar_min_sep_km` (default:
    o próprio `raio_km`) de TODAS as já aceitas — preenchendo o restante das
    vagas (se sobrar) sem essa exigência, para nunca devolver menos
    candidatas do que o necessário só por causa da diversificação.

    `top_k`, se informado, é o número máximo de candidatas devolvidas (ex.:
    para alimentar as `n_rotas_candidatas` da Fase 1 do OR-Tools).
    """
    from sklearn.cluster import DBSCAN
    from sklearn.neighbors import BallTree

    n = len(df_disponivel)
    if n == 0:
        return []

    lat = df_disponivel["LAT"].to_numpy()
    lon = df_disponivel["LONG"].to_numpy()
    re = df_disponivel["RE"].to_numpy()
    ucs = df_disponivel["UC"].to_numpy()
    idxs = df_disponivel.index.to_numpy()

    coords_rad = np.radians(np.column_stack([lat, lon]))
    eps_rad = raio_km / EARTH_RADIUS_KM

    # min_samples inclui o próprio ponto (mesma convenção de "n_vizinhos
    # incluindo a própria candidata" usada em select_seed_candidates)
    db = DBSCAN(eps=eps_rad, min_samples=min_servicos, metric="haversine", algorithm="ball_tree")
    labels = db.fit_predict(coords_rad)

    core_mask = np.zeros(n, dtype=bool)
    if len(db.core_sample_indices_) > 0:
        core_mask[db.core_sample_indices_] = True

    core_positions = np.where(core_mask & (labels != -1))[0]
    if len(core_positions) == 0:
        return []

    # valor total (RE) de cada cluster -> prioridade principal
    valor_por_cluster: dict = {}
    for pos in np.where(labels != -1)[0]:
        c = int(labels[pos])
        valor_por_cluster[c] = valor_por_cluster.get(c, 0.0) + float(re[pos])

    # densidade local ponderada por RE (vizinhança real no raio x, para
    # cada ponto-núcleo) -> desempate dentro do cluster
    tree = BallTree(coords_rad, metric="haversine")
    vizinhos_por_pos = tree.query_radius(coords_rad[core_positions], r=eps_rad)

    candidatos: List[SeedCandidate] = []
    for pos, vizinhos in zip(core_positions, vizinhos_por_pos):
        n_viz = len(vizinhos)
        valor_local = float(re[vizinhos].sum())
        cluster_id = int(labels[pos])
        candidatos.append(SeedCandidate(
            uc=ucs[pos], idx=idxs[pos], n_vizinhos=n_viz,
            valor_local=valor_local, cluster_id=cluster_id,
            valor_cluster=valor_por_cluster[cluster_id],
        ))

    candidatos.sort(key=lambda c: (c.valor_cluster, c.valor_local), reverse=True)

    if top_k is None or len(candidatos) <= top_k:
        return candidatos

    min_sep_inicial = raio_km if diversificar_min_sep_km is None else diversificar_min_sep_km
    coord_por_idx = {idxs[pos]: (lat[pos], lon[pos]) for pos in range(n)}
    haversine = HaversineDistanceProvider()

    # Relaxamento progressivo: numa base operacional PEQUENA/densa (ex.: uma
    # planilha real cobrindo só 2-3 bairros, poucos km de raio), pedir que
    # `top_k` sementes fiquem todas a `min_sep_inicial` umas das outras pode
    # ser fisicamente impossível — a área toda é menor que isso. A versão
    # anterior desistia de vez da diversificação para TODAS as vagas
    # restantes assim que a exigência inicial não era mais satisfazível, o
    # que na prática deixava a maioria das sementes escolhidas coladas
    # umas nas outras mesmo quando dava pra espalhar um pouco mais (só não
    # ao ponto pedido) — isso já causou rotas candidatas quase idênticas
    # brigando pela mesma UC, e no caso real de uma base pequena chegou a
    # deixar uma das equipes sem rota (2 carros não-cruzantes não cabiam
    # nas candidatas geradas a partir de sementes praticamente coincidentes).
    # Em vez de um único corte abrupto, vamos reduzindo a exigência pela
    # metade e tentando de novo até preencher `top_k` — isso maximiza a
    # dispersão que COUBER no espaço disponível, em vez de abandonar a
    # diversificação inteira na primeira vez que ela não couber.
    escolhidos: List[SeedCandidate] = []
    escolhidos_ids = set()
    min_sep = min_sep_inicial
    while len(escolhidos) < top_k and min_sep > 1e-6:
        for c in candidatos:
            if len(escolhidos) >= top_k:
                break
            if c.idx in escolhidos_ids:
                continue
            p = coord_por_idx[c.idx]
            if all(haversine.distance(p, coord_por_idx[e.idx]) >= min_sep for e in escolhidos):
                escolhidos.append(c)
                escolhidos_ids.add(c.idx)
        min_sep /= 2.0

    # Último recurso (não deveria faltar candidatos aqui — já garantimos
    # len(candidatos) > top_k acima — mas por segurança nunca retornamos
    # menos que o pedido só por causa da diversificação):
    if len(escolhidos) < top_k:
        for c in candidatos:
            if len(escolhidos) >= top_k:
                break
            if c.idx not in escolhidos_ids:
                escolhidos.append(c)
                escolhidos_ids.add(c.idx)

    return escolhidos
