"""
Provedores de distância — interface comum para que o restante do pipeline
(seleção de sementes, roteirização, avaliação de custo) seja agnóstico a
qual fonte de distância está sendo usada.

Implementações:

- HaversineDistanceProvider   : linha reta (grande círculo), sem dependências
                                 externas. Bom para prototipagem rápida.
- RoadNetworkDistanceProvider : distância real de percurso, lida a partir de
                                 um arquivo .osm.pbf (ex.: extrato do
                                 Geofabrik para o Nordeste) via `pyrosm` +
                                 `networkx` (Dijkstra sobre o grafo viário).
- LiveOSMDistanceProvider     : chama a API pública de roteirização do OSM
                                 (OSRM demo server) em tempo real.
                                 **DESATIVADA por padrão** — ver
                                 `Config.habilitar_osm_live_api`. Existe aqui
                                 apenas a interface pronta para ligar quando
                                 fizer sentido (ex.: cenário em tempo real).

Todas retornam distância em **quilômetros**.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from functools import lru_cache
from typing import Dict, Iterable, Sequence, Tuple

import numpy as np

Point = Tuple[float, float]  # (lat, lon)


class DistanceProvider(ABC):
    """Interface comum. `id_a`/`id_b` são os UCs (ou "SEMENTE" etc.), usados
    só para cache; o cálculo em si usa as coordenadas."""

    @abstractmethod
    def distance(self, a: Point, b: Point) -> float:
        """Distância a->b em km."""

    def path_coords(self, a: Point, b: Point) -> list[Point]:
        """Geometria do trajeto a->b, como lista ordenada de (lat, lon),
        incluindo os extremos. Usada para DESENHAR a rota no mapa "sobreposta"
        à malha real (ao invés de uma linha reta ligando só os pontos de
        parada). O default (usado pelo Haversine) é a linha reta entre os
        dois pontos; `RoadNetworkDistanceProvider` sobrescreve isso com o
        caminho real (sequência de nós) obtido via Dijkstra na malha viária."""
        return [a, b]

    def matrix(self, points: Sequence[Point]) -> np.ndarray:
        """Matriz de distâncias NxN (fallback genérico — providers com
        grafo/roteador podem sobrescrever com algo mais eficiente)."""
        n = len(points)
        mat = np.zeros((n, n))
        for i in range(n):
            for j in range(i + 1, n):
                d = self.distance(points[i], points[j])
                mat[i, j] = d
                mat[j, i] = d
        return mat


class HaversineDistanceProvider(DistanceProvider):
    """Distância em linha reta (grande círculo). Sem custo de infraestrutura,
    ideal como baseline e para os testes automatizados do projeto."""

    EARTH_RADIUS_KM = 6371.0088

    def distance(self, a: Point, b: Point) -> float:
        lat1, lon1 = a
        lat2, lon2 = b
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lon2 - lon1)
        h = (
            math.sin(dphi / 2) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
        )
        return 2 * self.EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


class _LazyPaths:
    """Dict-like que reconstrói, SOB DEMANDA, o caminho (lista de node_ids)
    da origem de um `single_source` até um nó de destino específico, a
    partir do array de predecessores devolvido pelo
    `scipy.sparse.csgraph.dijkstra`. Isso evita pagar o custo de
    reconstruir o caminho de TODOS os nós alcançáveis (que pode ser a
    maioria do grafo, com um raio de corte amplo) quando o chamador só vai
    consultar uns poucos — o caso comum (uma rota tem no máximo `w`
    paradas)."""

    def __init__(self, provider: "RoadNetworkDistanceProvider", predecessors: np.ndarray, idx_origem: int):
        self._provider = provider
        self._pred = predecessors
        self._idx_origem = idx_origem

    def __getitem__(self, node_id):
        idx = self._provider._idx_by_node[node_id]
        caminho_idx = [idx]
        cur = idx
        while cur != self._idx_origem:
            prox = int(self._pred[cur])
            if prox < 0:  # -9999: sem predecessor (nó inalcançável a partir daqui)
                break
            cur = prox
            caminho_idx.append(cur)
        caminho_idx.reverse()
        return [self._provider._node_ids[i] for i in caminho_idx]

    def __contains__(self, node_id) -> bool:
        idx = self._provider._idx_by_node.get(node_id)
        if idx is None:
            return False
        return idx == self._idx_origem or int(self._pred[idx]) >= 0


def bbox_from_center(center: Point, raio_km: float, margem_km: float = 1.0) -> list:
    """Constrói uma bounding box `[min_lon, min_lat, max_lon, max_lat]`
    (formato aceito por `pyrosm.OSM(..., bounding_box=...)`) cobrindo um
    círculo de `raio_km` ao redor de `center` (lat, lon), com uma margem de
    segurança `margem_km` (default 1 km, para não cortar rente à borda da
    área de roteirização).

    Existe para ser usada com `RoadNetworkDistanceProvider(pbf_path,
    bounding_box=...)`: ler um extrato de ESTADO (ou maior) inteiro sem
    bounding box carrega TODOS os nós/vias do arquivo na memória de uma vez
    — para uma área operacional pequena (ex.: raio de 10 km ao redor de um
    bairro) isso pode facilmente estourar a RAM disponível (`MemoryError`)
    sem necessidade nenhuma, já que só uma fração mínima do arquivo é
    realmente usada. Passar essa bounding box faz o `pyrosm` filtrar os
    dados NA LEITURA do PBF, então só a região de interesse é carregada."""
    lat, lon = center
    raio_total_km = raio_km + margem_km
    km_por_grau_lat = 111.32
    cos_lat = math.cos(math.radians(lat))
    km_por_grau_lon = km_por_grau_lat * cos_lat if abs(cos_lat) > 1e-6 else km_por_grau_lat
    dlat = raio_total_km / km_por_grau_lat
    dlon = raio_total_km / km_por_grau_lon
    return [lon - dlon, lat - dlat, lon + dlon, lat + dlat]


class RoadNetworkDistanceProvider(DistanceProvider):
    """Distância real de percurso usando a malha viária extraída de um
    arquivo .osm.pbf local (ex.: baixado em https://download.geofabrik.de,
    região Nordeste ou um estado específico, como Paraíba, para arquivos
    menores/mais rápidos de processar).

    Uso:
        provider = RoadNetworkDistanceProvider(
            pbf_path="data/paraiba-latest.osm.pbf",
            network_type="driving",
            # opcional, mas MUITO recomendado quando a área operacional é
            # pequena frente ao extrato inteiro (ver `bbox_from_center`):
            bounding_box=bbox_from_center(center=(-7.1739, -34.8631), raio_km=10.0),
        )
        km = provider.distance((-7.115, -34.863), (-7.147, -34.797))

    Implementação:
        1. `pyrosm.OSM(pbf_path, bounding_box=...).get_network(network_type=...)`
           extrai nós e arestas da malha viária como GeoDataFrames — já
           filtrados pela bounding box, se informada (ver abaixo).
        2. Constrói um `networkx.MultiDiGraph` ponderado pelo comprimento
           (metros) de cada aresta.
        3. Pontos arbitrários (lat/lon de cada UC) são "encaixados" (snap) ao
           nó mais próximo do grafo via KD-Tree (scipy).
        4. A distância entre duas UCs é o caminho mínimo (Dijkstra, via
           `scipy.sparse.csgraph`) entre os nós encaixados, em km.
        5. Resultados são cacheados em memória (par de nós já resolvido não
           é recalculado).

    Observação de engenharia / MEMÓRIA: para uma área como "Nordeste"
    inteiro (ou até um estado, dependendo da RAM disponível) o grafo pode
    ter dezenas de milhões de nós, e `pyrosm` monta esses arrays na memória
    ANTES de qualquer filtro geográfico se nenhuma bounding box for
    passada — o que pode estourar `MemoryError` mesmo numa máquina comum,
    mesmo quando a área realmente usada na roteirização é minúscula frente
    ao extrato inteiro. Sempre que a área operacional for pequena (um
    bairro, um raio de poucos km), passe `bounding_box=` (ver
    `bbox_from_center`, acima) — o pyrosm filtra os dados NA LEITURA do
    PBF, então só a região de interesse é carregada. Alternativa
    equivalente: recortar o PBF pela bounding box da cidade com `osmium
    extract` ANTES de carregar aqui (útil se você for reusar o mesmo
    recorte em várias rodadas, para não repetir o filtro toda vez). O
    caminho do arquivo é 100% parametrizável via `Config.pbf_path` /
    `Config.pbf_bounding_box`.
    """

    def __init__(self, pbf_path: str, network_type: str = "driving", bounding_box=None):
        try:
            from pyrosm import OSM
        except ImportError as e:  # pragma: no cover
            raise ImportError(
                "RoadNetworkDistanceProvider requer o pacote 'pyrosm' "
                "(pip install pyrosm)."
            ) from e
        import networkx as nx

        self.pbf_path = pbf_path
        self.network_type = network_type
        self.bounding_box = bounding_box

        osm = OSM(pbf_path, bounding_box=bounding_box)
        nodes, edges = osm.get_network(network_type=network_type, nodes=True)
        if nodes is None or edges is None or len(edges) == 0:
            raise ValueError(
                f"Nenhuma via '{network_type}' encontrada em {pbf_path} "
                f"(bounding_box={bounding_box}). Verifique se o extrato/a "
                "bounding box cobre a área desejada."
            )

        graph = nx.MultiDiGraph()
        for _, row in nodes.iterrows():
            graph.add_node(row["id"], x=row.geometry.x, y=row.geometry.y)

        oneway_col = "oneway" if "oneway" in edges.columns else None
        for _, row in edges.iterrows():
            length_m = row.geometry.length * 111_320  # aprox. graus->metros
            if "length" in edges.columns and row.get("length"):
                length_m = row["length"]
            u, v = row["u"], row["v"]
            graph.add_edge(u, v, weight=length_m)
            is_oneway = str(row.get(oneway_col, "no")).lower() in ("yes", "true", "1")
            if not is_oneway:
                graph.add_edge(v, u, weight=length_m)

        self._init_from_graph(graph, nx)

    @classmethod
    def from_graph(cls, graph, node_xy_attrs: Tuple[str, str] = ("x", "y")):
        """Ponto de entrada alternativo, usado principalmente em testes:
        constrói o provider a partir de um `networkx.Graph`/`MultiDiGraph`
        já pronto (nós com atributos de coordenada `x` (lon) e `y` (lat) e
        arestas com peso `weight` em metros), sem precisar de um arquivo
        .osm.pbf real. A lógica de roteirização/snap é idêntica à usada
        com um grafo carregado de um PBF de verdade."""
        import networkx as nx

        self = cls.__new__(cls)
        self.pbf_path = None
        self.network_type = "custom"
        self._init_from_graph(graph, nx)
        return self

    def _init_from_graph(self, graph, nx_module) -> None:
        from scipy.spatial import cKDTree
        from scipy.sparse import csr_matrix

        self._nx = nx_module
        self.graph = graph
        node_ids = list(self.graph.nodes)
        coords = np.array([[self.graph.nodes[n]["y"], self.graph.nodes[n]["x"]] for n in node_ids])
        self._node_ids = node_ids
        self._idx_by_node: Dict = {node_id: i for i, node_id in enumerate(node_ids)}
        self._kdtree = cKDTree(coords)
        self._snap_cache: Dict[Point, int] = {}
        self._dist_cache: Dict[Tuple[int, int], Tuple[float, list]] = {}

        # Matriz esparsa (CSR) da malha, para rodar o Dijkstra com
        # `scipy.sparse.csgraph` em vez de `networkx` puro-Python. Isso é o
        # que torna `single_source` (chamado repetidamente — uma vez por
        # UC-semente/candidata durante a geração de rotas) viável em grafos
        # de milhares de nós com raio de busca amplo; a implementação de
        # Dijkstra do networkx é pura Python e não escala para esse volume
        # de chamadas (ver histórico: sem isso, o demo com ~15 mil nós e
        # raio de 10km não terminava em 2 minutos). Em caso de arestas
        # paralelas (MultiDiGraph) entre o mesmo par de nós, mantemos a de
        # menor peso — igual o Dijkstra escolheria de qualquer forma.
        n = len(node_ids)
        menor_peso: Dict[Tuple[int, int], float] = {}
        for u, v, data in self.graph.edges(data=True):
            w = float(data.get("weight", 1.0))
            key = (self._idx_by_node[u], self._idx_by_node[v])
            atual = menor_peso.get(key)
            if atual is None or w < atual:
                menor_peso[key] = w

        if menor_peso:
            rows = np.fromiter((k[0] for k in menor_peso), dtype=np.int32, count=len(menor_peso))
            cols = np.fromiter((k[1] for k in menor_peso), dtype=np.int32, count=len(menor_peso))
            pesos = np.fromiter((menor_peso[k] for k in menor_peso), dtype=np.float64, count=len(menor_peso))
        else:
            rows = np.array([], dtype=np.int32)
            cols = np.array([], dtype=np.int32)
            pesos = np.array([], dtype=np.float64)
        self._adj = csr_matrix((pesos, (rows, cols)), shape=(n, n))

    def _snap(self, p: Point) -> int:
        if p not in self._snap_cache:
            _, idx = self._kdtree.query([p[0], p[1]])
            self._snap_cache[p] = self._node_ids[idx]
        return self._snap_cache[p]

    def snap(self, p: Point) -> int:
        """Versão pública de `_snap` — id do nó da malha mais próximo de um
        ponto (lat, lon). Útil para quem quer pré-calcular os nós de um lote
        de candidatos uma única vez (ver `single_source`)."""
        return self._snap(p)

    def single_source(self, origem: Point, cutoff_km: float | None = None):
        """Um único Dijkstra (via `scipy.sparse.csgraph`, ver `_init_from_graph`)
        a partir de `origem` para TODOS os nós alcançáveis dentro de
        `cutoff_km` (ou sem limite, se None), retornando
        `(dist_por_no_m, caminho_por_no)` — mesmo formato de antes
        (`caminho_por_no[node_id]` -> lista de node_ids do caminho), agora
        com o caminho reconstruído sob demanda (`_LazyPaths`) a partir do
        array de predecessores, em vez de materializado por completo.

        Isso existe por performance: ao avaliar "qual é a melhor próxima UC"
        dentre um pool de N candidatos (ver `multi_team.py`,
        `or_route_generation.py`), rodar um Dijkstra por candidato (N
        chamadas a `distance`) é caro. Rodando UM Dijkstra de origem
        limitado pelo orçamento de km restante da equipe, e depois só
        fazendo lookup O(1) por candidato no dicionário resultante, o custo
        cai de O(N) buscas em grafo para 1."""
        from scipy.sparse.csgraph import dijkstra

        no_origem = self._snap(origem)
        idx_origem = self._idx_by_node[no_origem]
        limite = cutoff_km * 1000 if cutoff_km is not None else np.inf

        dist_arr, predecessors = dijkstra(
            self._adj, directed=True, indices=idx_origem, limit=limite, return_predecessors=True,
        )

        dist_m: Dict = {}
        for i, d in enumerate(dist_arr):
            if np.isfinite(d):
                dist_m[self._node_ids[i]] = float(d)

        caminho = _LazyPaths(self, predecessors, idx_origem)
        return dist_m, caminho

    def node_coord(self, node_id) -> Point:
        n = self.graph.nodes[node_id]
        return (n["y"], n["x"])

    def _shortest(self, na, nb) -> tuple[float, list]:
        """Retorna (comprimento_m, lista_de_nós) do caminho mínimo entre dois
        nós já "encaixados" na malha, com cache. Usa o mesmo motor
        (`scipy.sparse.csgraph.dijkstra`) de `single_source`, para não manter
        duas implementações de Dijkstra distintas."""
        key = (na, nb)
        if key in self._dist_cache:
            return self._dist_cache[key]
        from scipy.sparse.csgraph import dijkstra

        idx_a, idx_b = self._idx_by_node[na], self._idx_by_node[nb]
        dist_arr, predecessors = dijkstra(
            self._adj, directed=True, indices=idx_a, return_predecessors=True,
        )
        d = dist_arr[idx_b]
        if not np.isfinite(d):
            # sem caminho na malha viária carregada -> cai para haversine
            # como aproximação segura (evita quebrar o pipeline); a
            # geometria também cai para uma linha reta entre os 2 pontos.
            a = (self.graph.nodes[na]["y"], self.graph.nodes[na]["x"])
            b = (self.graph.nodes[nb]["y"], self.graph.nodes[nb]["x"])
            length_m = HaversineDistanceProvider().distance(a, b) * 1000
            node_path = [na, nb]
        else:
            length_m = float(d)
            caminho_idx = [idx_b]
            cur = idx_b
            while cur != idx_a:
                cur = int(predecessors[cur])
                caminho_idx.append(cur)
            caminho_idx.reverse()
            node_path = [self._node_ids[i] for i in caminho_idx]
        self._dist_cache[key] = (length_m, node_path)
        return length_m, node_path

    def distance(self, a: Point, b: Point) -> float:
        na, nb = self._snap(a), self._snap(b)
        if na == nb:
            return 0.0
        length_m, _ = self._shortest(na, nb)
        return length_m / 1000.0

    def path_coords(self, a: Point, b: Point) -> list[Point]:
        """Geometria real do trajeto a->b seguindo a malha viária (lista de
        (lat, lon) de cada nó no caminho mínimo) — é isso que permite
        desenhar a rota "sobreposta" ao mapa real em vez de uma linha reta."""
        na, nb = self._snap(a), self._snap(b)
        if na == nb:
            return [a, b]
        _, node_path = self._shortest(na, nb)
        return [(self.graph.nodes[n]["y"], self.graph.nodes[n]["x"]) for n in node_path]


class LiveOSMDistanceProvider(DistanceProvider):
    """Integração com a API pública de roteirização baseada em OSM (OSRM),
    hospedada em router.project-osrm.org (servidor de demonstração mantido
    pela comunidade/FOSSGIS) — consulta distância e geometria de rota em
    tempo real, sem precisar de um arquivo .osm.pbf local.

    **Mantida desligada por padrão** — só faz requisições se `enabled=True`
    (via `Config.habilitar_osm_live_api=True` E
    `Config.distancia_metodo="osm_live"`). Habilite conscientemente: é um
    serviço PÚBLICO, GRATUITO, DE DEMONSTRAÇÃO — não um serviço de produção.

    **Política de uso do servidor público** (ver
    https://github.com/Project-OSRM/osrm-backend/wiki/API%20Usage%20Policy):
      - limite de **~1 requisição/segundo** — este provider respeita isso
        automaticamente via `min_intervalo_seg` (default 1.1s, uma pequena
        margem de segurança sobre o limite documentado);
      - **uso "pesado"/scraping é proibido** — os mantenedores já afirmaram
        publicamente que mesmo 1 requisição a cada 3-5s de forma contínua
        conta como uso pesado; isto aqui é pensado para prototipagem/testes
        pontuais, não para uma rodada de produção com milhares de UCs;
      - **User-Agent identificando sua aplicação de verdade é obrigatório**
        — um valor genérico ou copiado de outro app pode te deixar
        bloqueado. Configure `Config.osm_live_user_agent` com o nome do seu
        projeto e um contato antes de ir além de testes pontuais;
      - **atribuição obrigatória** a "© OpenStreetMap contributors" (ODbL) e
        ao projeto OSRM sempre que os dados/rotas forem exibidos a usuários
        finais (ex.: no rodapé do mapa);
      - **não há garantia de disponibilidade** — o servidor pode ficar fora
        do ar ou ficar mais lento sem aviso. Trate erros de rede como
        esperados, não excepcionais.
      - Para volume real de produção, a recomendação oficial do projeto é
        hospedar seu próprio `osrm-backend` (mesmo motor, sobre seu próprio
        PBF — é literalmente o mesmo software que `RoadNetworkDistanceProvider`
        já sabe consumir a malha de, só que via HTTP em vez de em processo)
        ou usar um provedor comercial de roteirização.

    **Sobre o volume de requisições da Fase 1 do OR-Tools**: gerar uma rota
    candidata para 1 semente normalmente precisaria de uma matriz de
    distância NxN entre a semente e suas candidatas — N² requisições de
    rota individuais estourariam a política de uso quase instantaneamente.
    Por isso este provider usa o serviço de TABELA do OSRM
    (`/table/v1/...`, ver `matriz_em_lote_m`), que resolve a matriz inteira
    numa ÚNICA requisição — o servidor público limita isso a
    `max_coords_tabela` (default 100) coordenadas por requisição. Mesmo
    assim, o tempo total de uma rodada ainda escala com
    `n_rotas_candidatas` (1 requisição de tabela por semente, mais 1
    requisição de rota por "perna" aceita na rota final, todas espaçadas
    pelo rate limit) — reduza `n_rotas_candidatas` e
    `or_tools_max_candidatos_por_semente` no `Config` para uma rodada mais
    rápida e mais respeitosa da política de uso (ver README).
    """

    def __init__(
        self,
        base_url: str = "https://router.project-osrm.org",
        enabled: bool = False,
        user_agent: str = "routeopt-corte-inadimplencia/1.0 (uso de teste)",
        min_intervalo_seg: float = 1.1,
        max_coords_tabela: int = 100,
    ):
        self.base_url = base_url.rstrip("/")
        self.enabled = enabled
        self.user_agent = user_agent
        self.min_intervalo_seg = min_intervalo_seg
        self.max_coords_tabela = max_coords_tabela
        self._ultima_requisicao_ts: Optional[float] = None
        self._dist_cache: Dict[Tuple[Point, Point], float] = {}
        self._path_cache: Dict[Tuple[Point, Point], list] = {}

    def _checar_habilitado(self) -> None:
        if not self.enabled:
            raise RuntimeError(
                "LiveOSMDistanceProvider está desativado. Defina "
                "Config.habilitar_osm_live_api=True e "
                "Config.distancia_metodo='osm_live' conscientemente para "
                "usar a API pública do OSM (OSRM) em tempo real — leia a "
                "política de uso na docstring desta classe antes de "
                "habilitar."
            )

    def _throttle(self) -> None:
        """Garante pelo menos `min_intervalo_seg` entre requisições
        consecutivas a este servidor — é o que faz este provider respeitar
        o limite de ~1 req/s da política de uso do OSRM público."""
        import time

        if self._ultima_requisicao_ts is not None:
            decorrido = time.monotonic() - self._ultima_requisicao_ts
            espera = self.min_intervalo_seg - decorrido
            if espera > 0:
                time.sleep(espera)
        self._ultima_requisicao_ts = time.monotonic()

    def _get(self, url: str, params: dict) -> dict:
        import requests  # import tardio: só é dependência se isso for usado

        self._throttle()
        resp = requests.get(
            url, params=params, headers={"User-Agent": self.user_agent}, timeout=15
        )
        resp.raise_for_status()
        return resp.json()

    def distance(self, a: Point, b: Point) -> float:
        self._checar_habilitado()
        if a == b:
            return 0.0
        key = (a, b)
        if key in self._dist_cache:
            return self._dist_cache[key]

        url = f"{self.base_url}/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}"
        data = self._get(url, params={"overview": "false"})
        km = data["routes"][0]["distance"] / 1000.0
        self._dist_cache[key] = km
        return km

    def path_coords(self, a: Point, b: Point) -> list[Point]:
        """Geometria real do trajeto a->b consultada ao OSRM
        (`overview=full&geometries=geojson`). Se a requisição falhar por
        qualquer motivo (rede, servidor fora do ar, sem rota encontrada),
        cai para a linha reta entre os 2 pontos — nunca deixa a falta de
        geometria quebrar o pipeline (mesmo padrão de resiliência do
        `RoadNetworkDistanceProvider` quando não acha caminho na malha)."""
        self._checar_habilitado()
        if a == b:
            return [a, b]
        key = (a, b)
        if key in self._path_cache:
            return self._path_cache[key]

        url = f"{self.base_url}/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}"
        try:
            data = self._get(url, params={"overview": "full", "geometries": "geojson"})
            coords_lonlat = data["routes"][0]["geometry"]["coordinates"]
            caminho = [(lat, lon) for lon, lat in coords_lonlat]
        except Exception:
            caminho = [a, b]
        self._path_cache[key] = caminho
        return caminho

    def matriz_em_lote_m(self, pontos: Sequence[Point], y_km: float | None = None) -> np.ndarray:
        """Matriz de distância (metros, inteiro) entre TODOS os pares de
        `pontos`, resolvida numa ÚNICA requisição via o serviço de TABELA
        do OSRM (`/table/v1/...`) — em vez de uma requisição de rota por
        PAR (o que estouraria a política de uso quase na hora: N²
        requisições para N pontos). Chamado por
        `or_route_generation._matriz_distancias_m`, que detecta este método
        via duck-typing (mesmo padrão de `single_source`/`snap` do
        `RoadNetworkDistanceProvider`).

        O servidor público limita coordenadas por requisição de tabela a
        `max_coords_tabela` (default 100, ver política de uso na docstring
        da classe) — se `pontos` exceder isso, levanta erro claro (em vez
        de fatiar silenciosamente a matriz, o que mudaria o resultado sem
        avisar) apontando qual parâmetro do `Config` reduzir."""
        self._checar_habilitado()
        n = len(pontos)
        if n > self.max_coords_tabela:
            raise ValueError(
                f"matriz_em_lote_m: {n} pontos excede o limite de "
                f"{self.max_coords_tabela} coordenadas por requisição de "
                "tabela do servidor OSRM público. Reduza "
                "'or_tools_max_candidatos_por_semente' no Config para no "
                f"máximo {self.max_coords_tabela - 1} (a própria semente "
                "ocupa 1 posição a mais nessa janela)."
            )
        if n <= 1:
            return np.zeros((n, n), dtype=np.int64)

        coords_str = ";".join(f"{lon},{lat}" for lat, lon in pontos)
        url = f"{self.base_url}/table/v1/driving/{coords_str}"
        data = self._get(url, params={"annotations": "distance"})

        distancias = data.get("distances")
        if distancias is None:
            raise ValueError(
                "Resposta do OSRM /table sem campo 'distances' (código "
                f"{data.get('code', '?')}, mensagem: {data.get('message', '?')}). "
                "Verifique se os pontos estão dentro da área coberta pelo "
                "servidor de roteirização."
            )

        sem_caminho_m = int(y_km * 1000) + 1 if y_km is not None else 2**31 - 1
        return np.array(
            [[sem_caminho_m if v is None else int(round(v)) for v in linha] for linha in distancias],
            dtype=np.int64,
        )


def build_distance_provider(config) -> DistanceProvider:
    """Factory a partir de um `routeopt.config.Config`."""
    if config.distancia_metodo == "haversine":
        return HaversineDistanceProvider()
    if config.distancia_metodo == "road_network":
        return RoadNetworkDistanceProvider(
            config.pbf_path,
            config.road_network_type,
            bounding_box=getattr(config, "pbf_bounding_box", None),
        )
    if config.distancia_metodo == "osm_live":
        return LiveOSMDistanceProvider(
            base_url=config.osm_live_base_url,
            enabled=config.habilitar_osm_live_api,
            user_agent=config.osm_live_user_agent,
            min_intervalo_seg=config.osm_live_min_intervalo_seg,
            max_coords_tabela=config.osm_live_max_coords_tabela,
        )
    raise ValueError(f"Método de distância desconhecido: {config.distancia_metodo}")
