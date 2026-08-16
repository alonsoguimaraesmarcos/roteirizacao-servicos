"""
Testa `LiveOSMDistanceProvider` (routeopt/distances.py) SEM tocar a rede de
verdade — o ambiente onde este projeto foi desenvolvido não tem saída para
router.project-osrm.org (confirmado via teste manual), então tudo aqui usa
`unittest.mock.patch` sobre `requests.get` e `time.sleep`/`time.monotonic`.

Cobre: desativado por padrão (guarda de segurança), montagem correta de
URL/params/headers para cada serviço do OSRM (route/table), parsing das
respostas (incl. entradas 'None' na tabela e queda para linha reta quando a
geometria falha), o rate limit (`_throttle`), e o limite de coordenadas por
requisição de tabela.
"""
import sys
import os
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
import pytest

from routeopt.config import Config
from routeopt.distances import LiveOSMDistanceProvider, build_distance_provider


def _fake_response(json_data):
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = json_data
    return resp


def test_disabled_by_default_raises_on_any_method():
    p = LiveOSMDistanceProvider()  # enabled=False (default)
    with pytest.raises(RuntimeError):
        p.distance((-7.10, -34.85), (-7.11, -34.86))
    with pytest.raises(RuntimeError):
        p.path_coords((-7.10, -34.85), (-7.11, -34.86))
    with pytest.raises(RuntimeError):
        p.matriz_em_lote_m([(-7.10, -34.85), (-7.11, -34.86)])


def test_distance_zero_for_same_point_without_request():
    p = LiveOSMDistanceProvider(enabled=True)
    with patch("requests.get") as mock_get:
        assert p.distance((-7.10, -34.85), (-7.10, -34.85)) == 0.0
        mock_get.assert_not_called()


def test_distance_parses_response_and_uses_correct_url_and_headers():
    p = LiveOSMDistanceProvider(enabled=True, user_agent="meu-app/1.0 (contato@x.com)")
    a, b = (-7.10, -34.85), (-7.11, -34.86)
    with patch("requests.get", return_value=_fake_response({"routes": [{"distance": 2500.0}]})) as mock_get:
        km = p.distance(a, b)
    assert km == 2.5
    args, kwargs = mock_get.call_args
    url = args[0] if args else kwargs["url"]
    assert url == f"https://router.project-osrm.org/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}"
    assert kwargs["headers"]["User-Agent"] == "meu-app/1.0 (contato@x.com)"


def test_distance_is_cached_after_first_request():
    p = LiveOSMDistanceProvider(enabled=True)
    a, b = (-7.10, -34.85), (-7.11, -34.86)
    with patch("requests.get", return_value=_fake_response({"routes": [{"distance": 1000.0}]})) as mock_get:
        p.distance(a, b)
        p.distance(a, b)
    assert mock_get.call_count == 1


def test_path_coords_parses_geojson_lonlat_to_latlon():
    p = LiveOSMDistanceProvider(enabled=True)
    a, b = (-7.10, -34.85), (-7.11, -34.86)
    geojson = {"routes": [{"geometry": {"coordinates": [[-34.85, -7.10], [-34.855, -7.105], [-34.86, -7.11]]}}]}
    with patch("requests.get", return_value=_fake_response(geojson)):
        caminho = p.path_coords(a, b)
    assert caminho[0] == (-7.10, -34.85)
    assert caminho[-1] == (-7.11, -34.86)
    assert len(caminho) == 3


def test_path_coords_falls_back_to_straight_line_on_failure():
    p = LiveOSMDistanceProvider(enabled=True)
    a, b = (-7.10, -34.85), (-7.11, -34.86)
    with patch("requests.get", side_effect=ConnectionError("sem rede")):
        caminho = p.path_coords(a, b)
    assert caminho == [a, b]


def test_matriz_em_lote_m_builds_correct_url_and_parses_distances():
    p = LiveOSMDistanceProvider(enabled=True)
    pontos = [(-7.10, -34.85), (-7.11, -34.86), (-7.12, -34.87)]
    tabela = {"code": "Ok", "distances": [[0, 1200.4, 3000.0], [1200.4, 0, 2000.0], [3000.0, 2000.0, 0]]}
    with patch("requests.get", return_value=_fake_response(tabela)) as mock_get:
        dist_m = p.matriz_em_lote_m(pontos, y_km=10.0)

    args, kwargs = mock_get.call_args
    url = args[0] if args else kwargs["url"]
    coords_esperado = ";".join(f"{lon},{lat}" for lat, lon in pontos)
    assert url == f"https://router.project-osrm.org/table/v1/driving/{coords_esperado}"
    assert kwargs["params"] == {"annotations": "distance"}
    assert dist_m.shape == (3, 3)
    assert dist_m[0][1] == 1200  # arredondado
    assert dist_m[2][0] == 3000


def test_matriz_em_lote_m_uses_sentinel_for_unreachable_pairs():
    p = LiveOSMDistanceProvider(enabled=True)
    pontos = [(-7.10, -34.85), (-7.11, -34.86)]
    tabela = {"code": "Ok", "distances": [[0, None], [None, 0]]}
    with patch("requests.get", return_value=_fake_response(tabela)):
        dist_m = p.matriz_em_lote_m(pontos, y_km=10.0)
    assert dist_m[0][1] == int(10.0 * 1000) + 1
    assert dist_m[1][0] == int(10.0 * 1000) + 1


def test_matriz_em_lote_m_raises_clear_error_when_over_coordinate_limit():
    p = LiveOSMDistanceProvider(enabled=True, max_coords_tabela=5)
    pontos = [(-7.10 - 0.001 * i, -34.85) for i in range(6)]
    with patch("requests.get") as mock_get:
        with pytest.raises(ValueError, match="5 coordenadas"):
            p.matriz_em_lote_m(pontos)
    mock_get.assert_not_called()


def test_matriz_em_lote_m_raises_clear_error_when_distances_field_missing():
    p = LiveOSMDistanceProvider(enabled=True)
    pontos = [(-7.10, -34.85), (-7.11, -34.86)]
    with patch("requests.get", return_value=_fake_response({"code": "NoRoute", "message": "sem rota"})):
        with pytest.raises(ValueError, match="NoRoute"):
            p.matriz_em_lote_m(pontos)


def test_throttle_sleeps_to_respect_min_interval():
    p = LiveOSMDistanceProvider(enabled=True, min_intervalo_seg=1.1)
    a, b = (-7.10, -34.85), (-7.11, -34.86)
    # _throttle() chama time.monotonic() até 2x por requisição (checar o
    # decorrido + registrar o novo timestamp) — 3 valores cobrem as 2
    # chamadas a distance() (1ª: só registra; 2ª: checa decorrido + registra).
    tempos = iter([100.0, 100.2, 100.2])  # 0.2s decorridos entre as 2 chamadas -> falta ~0.9s
    with patch("requests.get", return_value=_fake_response({"routes": [{"distance": 100.0}]})), \
         patch("time.monotonic", side_effect=lambda: next(tempos)), \
         patch("time.sleep") as mock_sleep:
        p.distance(a, b)
        p.distance((a[0] + 0.01, a[1]), b)  # ponto diferente -> não pega cache
    mock_sleep.assert_called_once()
    (espera,), _ = mock_sleep.call_args
    assert 0.85 < espera < 0.95


def test_build_distance_provider_wires_osm_live_config():
    cfg = Config(
        distancia_metodo="osm_live",
        habilitar_osm_live_api=True,
        osm_live_user_agent="teste/1.0",
        osm_live_min_intervalo_seg=2.0,
        osm_live_max_coords_tabela=50,
    )
    provider = build_distance_provider(cfg)
    assert isinstance(provider, LiveOSMDistanceProvider)
    assert provider.enabled is True
    assert provider.user_agent == "teste/1.0"
    assert provider.min_intervalo_seg == 2.0
    assert provider.max_coords_tabela == 50


def test_config_requires_habilitar_osm_live_api_for_osm_live_method():
    cfg = Config(distancia_metodo="osm_live", habilitar_osm_live_api=False)
    with pytest.raises(ValueError, match="habilitar_osm_live_api"):
        cfg.validar()


def test_config_requires_candidate_window_to_fit_table_limit():
    cfg = Config(
        distancia_metodo="osm_live",
        habilitar_osm_live_api=True,
        or_tools_max_candidatos_por_semente=120,
        osm_live_max_coords_tabela=100,
    )
    with pytest.raises(ValueError, match="or_tools_max_candidatos_por_semente"):
        cfg.validar()
