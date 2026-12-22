"""CATNIP (CAMUS-LQW) on a quartet count table that may miss 4-taxon sets.

Runs in CATNIP's own venv (`bin/catnip/bin/python`): imports `catnip`, never `scripts`.

The stock `catnip` command rejects input unless every 4-taxon set has a quartet; PCH
quartets rarely do. This makes the same calls as `catnip.infer.worker` without that
check. A missing set is no evidence, as in CAMUS.
"""

import argparse
import subprocess
import tempfile
from pathlib import Path

from catnip.evidence import write_evidence  # ty: ignore[unresolved-import]
from catnip.infer import DEFAULT_BIN_DIR, DEFAULT_MODEL  # ty: ignore[unresolved-import]
from catnip.io import load_model  # ty: ignore[unresolved-import]
from catnip.iterate import anchored_tree  # ty: ignore[unresolved-import]


def run_catnip(counts: Path, guide: Path, prefix: Path) -> None:
    """Weight the quartets with the bundled model, then search for networks.

    :param counts: Count table, as `print_quartets_for_catnip` writes it.
    :param guide: Rooted binary guide tree.
    :param prefix: Output prefix; networks go to `<prefix>.csv`, one row per k.
    """
    tree = anchored_tree(guide.read_text(), anchor_outgroup=False)
    with tempfile.TemporaryDirectory(dir=counts.parent) as tmp:
        plain_guide, evidence = Path(tmp) / "guide.nwk", Path(tmp) / "evidence.csv"
        plain_guide.write_text(tree.newick() + "\n")
        n = write_evidence(
            counts, evidence, load_model(DEFAULT_MODEL), "lqw", tree.tips
        )
        print(f"{n} 4-taxon sets with quartets, {len(tree.tips)} taxa", flush=True)
        # The flags `catnip --method lqw` passes.
        subprocess.run(
            [
                DEFAULT_BIN_DIR / "camus-native",
                *("-n", "1", "-q", "0", "-quartet-weights", "-signed-weights"),
                *("-signed-max-reticulations", "-1", "-signed-stop-on-plateau=true"),
                *("-o", prefix, plain_guide, evidence),
            ],
            check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counts", type=Path, required=True)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--prefix", type=Path, required=True)
    args = parser.parse_args()
    run_catnip(args.counts, args.guide, args.prefix)
