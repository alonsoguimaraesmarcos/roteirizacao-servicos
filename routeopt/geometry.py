"""
Detecção de cruzamento geométrico entre rotas.

Regra de negócio:
    - Equipes de MESMA natureza (carro-carro, moto-moto) não podem ter
      trajetos que se cruzem no espaço.
    - Equipes de naturezas DISTINTAS (carro-moto) podem se cruzar
      livremente.

Implementação: cada rota é representada como uma polilinha (sequência
ordenada de coordenadas lat/lon visitadas). Duas rotas "se cruzam" se algum
segmento de uma intersecta algum segmento da outra (Shapely cuida da
geometria exata, incluindo pontos de interseção parciais).

Observação: pontos de INÍCIO/FIM coincidentes por si só (ex.: duas equipes
"encostando" no mesmo cliente) também contam como cruzamento — na prática
isso não deveria acontecer, pois uma UC é alocada a no máximo uma equipe
(ver `multi_team.py`), mas a checagem cobre o caso de segmentos que se
tocam/tangenciam.
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

from shapely.geometry import LineString, Point

Coord = Tuple[float, float]  # (lat, lon)


def route_to_linestring(coords: Sequence[Coord]) -> LineString | None:
    """Converte uma sequência de (lat, lon) em uma LineString (lon, lat —
    Shapely usa ordem x,y = lon,lat). Retorna None se não houver pelo menos
    2 pontos (não é possível haver "cruzamento" de um único ponto)."""
    if len(coords) < 2:
        return None
    return LineString([(lon, lat) for lat, lon in coords])


def routes_cross(coords_a: Sequence[Coord], coords_b: Sequence[Coord]) -> bool:
    """True se as polilinhas das duas rotas se interceptam em algum ponto."""
    la = route_to_linestring(coords_a)
    lb = route_to_linestring(coords_b)
    if la is None or lb is None:
        return False
    # intersects() já cobre o caso de crosses() (interseção "própria") e
    # também touches() (segmentos que só se tocam) — tratamos ambos como
    # cruzamento para fins desta restrição.
    return la.intersects(lb)


def new_edge_crosses_existing(
    new_edge: Sequence[Coord],
    other_route_coords: Sequence[Coord],
) -> bool:
    """Checa se um NOVO trecho (candidato a ser adicionado ao fim da rota da
    equipe corrente) cruzaria alguma aresta já percorrida por uma rota de
    equipe de mesma natureza. Usado durante a construção incremental da rota
    (ver `multi_team.py`), para não precisar recomputar a rota inteira a
    cada passo.

    `new_edge` pode ser só os 2 extremos (segmento reto — modo Haversine) ou
    a geometria completa do trajeto (vários pontos seguindo a malha viária —
    modo `road_network`), o que torna a checagem de cruzamento fiel às ruas
    reais em vez de uma aproximação em linha reta."""
    edge_line = route_to_linestring(new_edge)
    if edge_line is None or len(other_route_coords) < 2:
        return False
    other_line = route_to_linestring(other_route_coords)
    return edge_line.intersects(other_line)
