import itertools
import subprocess
from collections import Counter
from pathlib import Path

import polars as pl
import pytest
from pydantic import ValidationError

from scripts.lib.experiment import CatnipConfig
from scripts.lib.inference import api
from scripts.lib.inference.method_config import METHOD_TO_CONFIG_CLASS
from scripts.lib.inference.runners import METHOD_TO_RUNNER_CLASS
from scripts.lib.inference.runners.catnip import CatnipRunner, catnip_to_family
from scripts.lib.model.guide_tree import TRUE_TREE
from scripts.lib.model.methods import NetworkInferenceMethod, RunStatus
from scripts.lib.pch import print_quartets_for_catnip
from scripts.lib.types import Quartet

ROOT = Path(__file__).parents[4]
CATNIP_PYTHON = ROOT / "bin" / "catnip" / "bin" / "python"
NEWICK = "((A,(B)#H1),(#H1,C));"
RAW_CSV = (
    "Number of Branches,Signed Quartet Gain,Extended Newick\n"
    f'0,0,"((A,B),C);"\n1,2.5,"{NEWICK}"\n'
)


def _runner() -> CatnipRunner:
    config = CatnipConfig(guide_trees=frozenset({TRUE_TREE}), outgroup_label="OUT")
    (runner,) = config.get_runners()
    assert isinstance(runner, CatnipRunner)
    return runner


def test_catnip_resolves():
    method = NetworkInferenceMethod.CATNIP
    assert METHOD_TO_CONFIG_CLASS[method] is CatnipConfig
    assert METHOD_TO_RUNNER_CLASS[method] is CatnipRunner
    assert _runner().method == method


def test_unsupported_guide_is_rejected():
    with pytest.raises(ValidationError, match="CATNIP requires a rooted binary"):
        CatnipConfig.model_validate({"guide_trees": ["mp"], "outgroup_label": "OUT"})


def test_catnip_to_family_renames_losslessly(tmp_path: Path):
    raw = tmp_path / "d.csv"
    raw.write_text(RAW_CSV)
    assert catnip_to_family(raw).rows() == [
        (0, "((A,B),C);", False, 0.0),
        (1, NEWICK, True, 2.5),
    ]


@pytest.mark.parametrize(
    ("gains", "best_k"),
    [([0, 2, 1], 1), ([0, 2, 2 + 1e-10], 1), ([0, 2, 2.1], 2), ([0], 0)],
)
def test_best_is_the_smallest_k_with_the_largest_gain(
    tmp_path: Path, gains: list[float], best_k: int
):
    raw = tmp_path / "d.csv"
    rows = "".join(f'{k},{g!r},"(A,B);"\n' for k, g in enumerate(gains))
    raw.write_text(RAW_CSV.splitlines()[0] + "\n" + rows)
    family = catnip_to_family(raw)
    assert family.filter("is_best")["edges_added"].to_list() == [best_k]


@pytest.mark.parametrize("returncode", [0, 1])
def test_infer_writes_the_estimates_only_on_success(
    quartet_input: Path, monkeypatch: pytest.MonkeyPatch, returncode: int
):
    out = quartet_input.parent
    family = CatnipRunner.get_group_estimate_path(out, "d.true_tree")

    def fake_run(argv: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        assert argv[1] == "scripts/sh/runCATNIP.sh"
        family.parent.mkdir(parents=True, exist_ok=True)
        family.with_name("d.true_tree.csv").write_text(RAW_CSV)
        return subprocess.CompletedProcess(argv, returncode)

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = api.infer(quartet_input, out, _runner())
    assert family.exists() == (returncode == 0)
    assert (result.status is RunStatus.OK) == (returncode == 0)
    if returncode == 0:
        assert result.point_estimate_newick == NEWICK
        assert result.group_estimate_path == str(family)


@pytest.mark.skipif(not CATNIP_PYTHON.exists(), reason="needs `make install-catnip`")
def test_catnip_accepts_missing_quartet_sets(tmp_path: Path):
    """The stock command rejects a missing 4-taxon set; ours finds the B-C event."""
    quartets = Counter(
        {
            Quartet(("A", "B", "C", "D")): 6,
            Quartet(("B", "C", "A", "D")): 4,
            Quartet(("A", "B", "C", "E")): 6,
            Quartet(("B", "C", "A", "E")): 4,
            Quartet(("A", "B", "D", "E")): 5,
        }
    )
    n_sets = len({frozenset(q.taxon_set) for q in quartets})
    assert n_sets < len(
        list(itertools.combinations(["A", "B", "C", "D", "E", "OUT"], 4))
    )
    counts, guide = tmp_path / "counts.csv", tmp_path / "guide.nwk"
    with counts.open("w") as f:
        print_quartets_for_catnip(quartets, f)
    guide.write_text("((((A,B),C),(D,E)),OUT);\n")
    subprocess.run(
        [CATNIP_PYTHON, ROOT / "scripts/py/run_catnip.py", "--counts", counts]
        + ["--guide", guide, "--prefix", tmp_path / "d"],
        check=True,
        capture_output=True,
        env={"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
    )
    family = catnip_to_family(tmp_path / "d.csv")
    assert family["edges_added"].to_list() == list(range(family.height))
    assert family.height > 1
    gain = family["signed_quartet_gain"]
    assert (gain.diff().drop_nulls() > 0).all()
    assert (
        family.filter(pl.col("edges_added") == 1)["network_newick"][0].count("#H1") == 2
    )
