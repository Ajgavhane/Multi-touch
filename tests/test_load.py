from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import pytest

from mta.generator import OUTPUT_FILES, generate
from mta.generator.settings import load_settings
from mta.load import LoadError, load_synthetic

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def synthetic_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("synthetic")
    generate(load_settings(ROOT / "config" / "generator.yml"), out)
    return out


def _rows(path: Path) -> int:
    with path.open(encoding="utf-8", newline="") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def test_load_counts_match_csv_and_are_idempotent(synthetic_dir: Path, tmp_path: Path) -> None:
    warehouse = tmp_path / "w.duckdb"
    first = load_synthetic(synthetic_dir, warehouse)
    second = load_synthetic(synthetic_dir, warehouse)
    assert first == second
    for name in OUTPUT_FILES:
        assert first[name] == _rows(synthetic_dir / f"{name}.csv")
    with duckdb.connect(str(warehouse), read_only=True) as con:
        types = con.execute(
            "select distinct data_type from information_schema.columns "
            "where table_schema = 'raw_synthetic'"
        ).fetchall()
    assert types == [("VARCHAR",)]


def test_missing_files_are_reported(tmp_path: Path) -> None:
    with pytest.raises(LoadError, match="missing accounts.csv"):
        load_synthetic(tmp_path, tmp_path / "w.duckdb")


def test_wrong_columns_are_refused(synthetic_dir: Path, tmp_path: Path) -> None:
    broken = tmp_path / "broken"
    broken.mkdir()
    for name in OUTPUT_FILES:
        (broken / f"{name}.csv").write_bytes((synthetic_dir / f"{name}.csv").read_bytes())
    (broken / "accounts.csv").write_text("account_id,website\nx,y.com\n", encoding="utf-8")
    with pytest.raises(LoadError, match="accounts.csv has columns"):
        load_synthetic(broken, tmp_path / "w.duckdb")
