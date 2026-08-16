import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.data import generate_synthetic_clients, validate_clients, REQUIRED_COLUMNS


def test_generated_data_has_required_columns():
    df = generate_synthetic_clients(n=100, seed=1)
    for col in REQUIRED_COLUMNS:
        assert col in df.columns


def test_generated_coords_are_in_joao_pessoa_bbox():
    df = generate_synthetic_clients(n=300, seed=1)
    assert df["LAT"].between(-7.35, -6.95).all()
    assert df["LONG"].between(-34.95, -34.70).all()


def test_re_never_exceeds_deb():
    df = generate_synthetic_clients(n=300, seed=1)
    assert (df["RE"] <= df["DEB"] + 1e-6).all()


def test_uc_is_unique():
    df = generate_synthetic_clients(n=300, seed=1)
    assert df["UC"].is_unique


def test_validate_clients_rejects_negative_values():
    df = generate_synthetic_clients(n=10, seed=1)
    df.loc[0, "DEB"] = -1
    raised = False
    try:
        validate_clients(df)
    except ValueError:
        raised = True
    assert raised
