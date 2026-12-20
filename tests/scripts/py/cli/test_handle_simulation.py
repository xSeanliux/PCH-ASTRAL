from pathlib import Path

import polars as pl
import pytest
from pydantic import ValidationError

from scripts.lib.experiment import (
    ExperimentConfig,
    ExperimentSimulationConfig,
    SimulationParamSetting,
)
from scripts.lib.types import Polymorphism
from scripts.py.cli import handle_simulation as hs
from scripts.py.cli.handle_simulation import copy_model_graphs, stable_hash_dict
from scripts.py.cli.schemata import (
    CONFIG_REGISTRY_SCHEMA,
    MODEL_GRAPH_REGISTRY,
    SIMULATED_DATA_REGISTRY_SCHEMA,
)

TREES = [
    "((t1:0.1,t2:0.2):0.3,(t3:0.1,t4:0.2):0.3);",
    "((t1:0.2,t3:0.2):0.3,(t2:0.1,t4:0.2):0.3);",
]
# Network line 1 has no terminator; the last line has no newline.
NETWORK = "((t1:0.1,t2:0.2):0.3,(t3:0.1,t4:0.2):0.3)\nt1;(t3:0.1,t4:0.2);0.35;0.19"


def _config(
    tmp_path: Path, horizontal_edges: list[int], outgroup_label: str | None
) -> ExperimentSimulationConfig:
    trees = tmp_path / "trees.txt"
    trees.write_text("\n".join(TREES) + "\n")
    networks = tmp_path / "nets"
    networks.mkdir()
    for i in (1, 2):
        (networks / f"net1-{i}.txt").write_text(NETWORK)
    return ExperimentSimulationConfig(
        n_horizontal_edges=horizontal_edges,
        n_trees=2,
        n_replicas=1,
        n_taxa=4,
        outgroup_label=outgroup_label,
        base_config_dir=tmp_path / "configs",
        base_trees_file=trees,
        base_networks_dir=networks,
        simulation_params=[],
    )


def test_without_an_outgroup_the_copies_are_byte_identical(tmp_path: Path):
    out = tmp_path / "sim"
    out.mkdir()
    rows = copy_model_graphs(_config(tmp_path, [0, 1], None), out)

    assert (out / "model_tree_1.txt").read_text() == TREES[0] + "\n"
    assert (out / "model_networks" / "net1-1.txt").read_text() == NETWORK
    assert all(r["outgroup_label"] is None and r["outgroup_seed"] is None for r in rows)


def test_the_registry_points_at_the_copies(tmp_path: Path):
    # The simulator reads the registered path, so a registered source would
    # leave the graft out of every network dataset.
    out = tmp_path / "sim"
    out.mkdir()
    rows = copy_model_graphs(_config(tmp_path, [0, 1], "OUT"), out)

    assert {Path(r["path"]).parent for r in rows} == {out, out / "model_networks"}
    assert all("OUT" in Path(r["path"]).read_text() for r in rows)


def test_base_trees_are_written_even_when_only_networks_are_simulated(tmp_path: Path):
    out = tmp_path / "sim"
    out.mkdir()
    rows = copy_model_graphs(_config(tmp_path, [1], "OUT"), out)
    assert sorted((r["horizontal_edges"], r["model_tree"]) for r in rows) == [
        (0, 1),
        (0, 2),
        (1, 1),
        (1, 2),
    ]


def test_a_base_tree_keeps_one_graft_across_horizontal_edges(tmp_path: Path):
    out = tmp_path / "sim"
    out.mkdir()
    rows = copy_model_graphs(_config(tmp_path, [0, 1], "OUT"), out)
    grafts = {
        (r["horizontal_edges"], r["model_tree"]): (
            r["outgroup_seed"],
            r["ingroup_stem_length"],
            r["outgroup_branch_length"],
        )
        for r in rows
    }
    assert grafts[(0, 1)] == grafts[(1, 1)]
    assert grafts[(0, 1)] != grafts[(0, 2)]

    # The tree and the network built on it carry the same grafted base tree.
    tree = (out / "model_tree_1.txt").read_text().strip().rstrip(";")
    network_tree = (out / "model_networks" / "net1-1.txt").read_text().splitlines()[0]
    assert tree == network_tree


def test_contact_times_shift_by_the_recorded_stem(tmp_path: Path):
    out = tmp_path / "sim"
    out.mkdir()
    rows = copy_model_graphs(_config(tmp_path, [1], "OUT"), out)
    row = next(r for r in rows if (r["horizontal_edges"], r["model_tree"]) == (1, 1))
    stem = row["ingroup_stem_length"]
    assert stem is not None

    contact = Path(row["path"]).read_text().splitlines()[1]
    clade_a, clade_b, time, strength = contact.split(";")
    assert (clade_a, clade_b, strength) == ("t1", "(t3:0.1,t4:0.2)", "0.19")
    assert float(time) == pytest.approx(0.35 + stem)


def test_rows_fit_the_registry_schema(tmp_path: Path):
    out = tmp_path / "sim"
    out.mkdir()
    rows = copy_model_graphs(_config(tmp_path, [0, 1], "OUT"), out)
    df = pl.DataFrame(data=rows, schema=MODEL_GRAPH_REGISTRY)
    assert df.height == 4
    assert df["outgroup_label"].to_list() == ["OUT"] * 4


def _params(strength: float | None) -> SimulationParamSetting:
    return SimulationParamSetting(
        poly=Polymorphism.HIGH,
        homoplasy_factor=0.0,
        tree_height=2,
        n_chars=1280,
        borrowing_strength=strength,
    )


@pytest.mark.parametrize("strengths", [[None, 0.9], [0.9, None]])
def test_strengths_get_own_data_but_share_seeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strengths: list[float | None]
):
    calls: list[list[str]] = []
    monkeypatch.setattr(hs.subprocess, "run", lambda args: calls.append(args))
    simulation = _config(tmp_path, [0, 1], None).model_copy(
        update={
            "base_config_dir": Path("data/base_configs"),
            "simulation_params": [_params(s) for s in strengths],
        }
    )
    hs.handle_simulation(
        ExperimentConfig.model_construct(
            experiment_folder=tmp_path, simulation=simulation
        )
    )

    def arg(call: list[str], flag: str) -> str:
        return call[call.index(flag) + 1]

    # (condition, dataset) -> (config file, its alpha row, seed)
    runs = {}
    for call in calls:
        out = Path(arg(call, "--sim-output-file"))
        config = Path(arg(call, "--sim-params-file"))
        alpha = next(
            line for line in config.read_text().splitlines() if "alpha_trm" in line
        )
        runs[out.parent.name, out.name] = (config.name, alpha, arg(call, "--seed"))
    assert len(runs) == len(calls) == 8

    base, strong = "high_0.0_2_1280", "high_0.0_2_1280_b0.9"
    none = "alpha_trm_site" + ",-1" * 14
    for dataset in ("sim_0_1_1.csv", "sim_0_2_1.csv"):
        assert runs[base, dataset][:2] == (f"{base}_noborrowing.csv", none)
        assert runs[strong, dataset][:2] == (f"{strong}_noborrowing.csv", none)
    for dataset in ("sim_1_1_1.csv", "sim_1_2_1.csv"):
        assert runs[base, dataset][:2] == (
            f"{base}_borrowing.csv",
            "alpha_trm_site,-1,-1" + ",10" * 12,
        )
        assert runs[strong, dataset][:2] == (
            f"{strong}_borrowing.csv",
            "alpha_trm_site,-1,-1" + ",27" * 12,
        )
    for condition, dataset in runs:
        assert runs[condition, dataset][2] == runs[base, dataset][2]
    # The seed existing specs have always had.
    assert runs[base, "sim_1_1_1.csv"][2] == str(
        stable_hash_dict(
            {
                "poly_level": "high",
                "character_count": 1280,
                "min_tree_height": 2,
                "homoplasy_factor": 0.0,
                "horizontal_edges": 1,
                "model_tree": 1,
                "replica": 1,
            }
        )
    )

    sim_folder = tmp_path / "simulation_data"
    for name, schema in (
        ("simulated_data_registry.csv", SIMULATED_DATA_REGISTRY_SCHEMA),
        ("config_registry.csv", CONFIG_REGISTRY_SCHEMA),
    ):
        header = (sim_folder / name).read_text().splitlines()[0]
        assert header.split(",")[-1] == "borrowing_strength"
        df = pl.read_csv(sim_folder / name, schema=schema)
        assert df["path"].n_unique() == df.height
        for row in df.iter_rows(named=True):
            assert row["borrowing_strength"] == (
                0.9 if "_b0.9" in row["path"] else None
            )


@pytest.mark.parametrize("strength", [-0.1, 1, 1.5, float("nan")])
def test_borrowing_strength_bounds(strength: float):
    with pytest.raises(ValidationError):
        _params(strength)


def test_unknown_simulation_param_is_rejected():
    with pytest.raises(ValidationError, match="borowing_strength"):
        SimulationParamSetting.model_validate(
            _params(None).model_dump() | {"borowing_strength": 0.9}
        )


@pytest.mark.parametrize(
    "schema", [SIMULATED_DATA_REGISTRY_SCHEMA, CONFIG_REGISTRY_SCHEMA]
)
def test_registries_without_borrowing_strength_still_load(
    tmp_path: Path, schema: pl.Schema
):
    path = tmp_path / "old.csv"
    old = {c: t for c, t in schema.items() if c != "borrowing_strength"}
    pl.DataFrame([dict.fromkeys(old)] * 2, schema=old).with_columns(
        path=pl.lit("a.csv")
    ).write_csv(path)
    df = pl.read_csv(path, schema=schema)
    assert df["path"].to_list() == ["a.csv"] * 2
    assert df["borrowing_strength"].to_list() == [None, None]
