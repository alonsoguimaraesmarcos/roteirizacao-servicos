import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.data import generate_synthetic_clients, filter_by_radius, MANGABEIRA_CENTER


def test_filter_by_radius_keeps_only_nearby_points():
    df = generate_synthetic_clients(n=800, seed=5)
    filtrado = filter_by_radius(df, MANGABEIRA_CENTER, 10.0)
    assert len(filtrado) > 0
    assert len(filtrado) <= len(df)

    from routeopt.distances import HaversineDistanceProvider
    hav = HaversineDistanceProvider()
    for _, row in filtrado.iterrows():
        d = hav.distance(MANGABEIRA_CENTER, (row["LAT"], row["LONG"]))
        assert d <= 10.0 + 1e-6


def test_filter_by_radius_smaller_radius_yields_fewer_or_equal_points():
    df = generate_synthetic_clients(n=800, seed=5)
    grande = filter_by_radius(df, MANGABEIRA_CENTER, 15.0)
    pequeno = filter_by_radius(df, MANGABEIRA_CENTER, 3.0)
    assert len(pequeno) <= len(grande)
