from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

import polars as pl

from scripts.lib.inference.runners.base import (
    GuidedNetworkRunner,
    get_quartet_suffix,
    get_quartets_path,
    write_quartets,
)
from scripts.lib.model.methods import NetworkInferenceMethod
from scripts.lib.pch import print_quartets_for_catnip

if TYPE_CHECKING:
    from scripts.lib.experiment import CatnipConfig  # noqa: F401  (used in the quoted base)

# CATNIP's header -> family columns; the newick is kept as written.
CATNIP_TO_COLUMN = {
    "Number of Branches": "edges_added",
    "Extended Newick": "network_newick",
    "Signed Quartet Gain": "signed_quartet_gain",
}

# `catnip.infer.choose`'s tie tolerance.
GAIN_TOLERANCE = 1e-9


def catnip_to_family(path: Path) -> pl.DataFrame:
    """The family of CATNIP's network CSV at `path`, one row per network.

    `is_best` is CATNIP's own output, by the rule of `catnip.infer.choose`: the
    smallest k whose gain is within 1e-9 of the largest.
    """
    df = pl.read_csv(path, columns=list(CATNIP_TO_COLUMN)).rename(CATNIP_TO_COLUMN)
    gain = pl.col("signed_quartet_gain")
    best_k = df.filter(gain >= gain.max() - GAIN_TOLERANCE)["edges_added"].min()
    return df.select(
        "edges_added",
        "network_newick",
        is_best=pl.col("edges_added") == best_k,
        signed_quartet_gain="signed_quartet_gain",
    )


@dataclass(frozen=True)
class CatnipRunner(GuidedNetworkRunner["CatnipConfig"]):
    """CATNIP (CAMUS-LQW): one guide tree in, one network out.

    `config` is the single-guide config.
    """

    @property
    def method(self) -> NetworkInferenceMethod:
        return NetworkInferenceMethod.CATNIP

    @property
    def suffix(self) -> str:
        """The guide, then the quartet strategy unless PCH_W."""
        return ".".join(
            s for s in (str(self.guide), get_quartet_suffix(self.config)) if s
        )

    def build_argv(
        self, runid: str, input_csv: Path, name: str, output_dir: Path
    ) -> list[str]:
        return [
            "bash",
            "scripts/sh/runCATNIP.sh",
            "--runid",
            runid,
            "--input",
            str(input_csv),
            "--name",
            name,
            "--output",
            str(output_dir),
            "--quartets",
            str(get_quartets_path(runid)),
            "--guide-tree",
            str(self.guide),
            "--outgroup",
            self.config.outgroup_label,
        ]

    def execute(
        self, runid: str, input_csv: Path, name: str, output_dir: Path, log_file: TextIO
    ) -> int:
        """Run CATNIP, then write the family CSV and CATNIP's pick from its raw CSV.

        :returns: the exit code; both are written only on 0.
        """
        write_quartets(self.config, input_csv, runid, print_quartets_for_catnip)
        returncode = super().execute(runid, input_csv, name, output_dir, log_file)
        if returncode == 0:
            family = self.get_group_estimate_path(output_dir, name)
            df = catnip_to_family(family.with_name(f"{name}.csv"))
            df.write_csv(family)
            newick = df.filter("is_best")["network_newick"].item()
            self.get_point_estimate_path(output_dir, name).write_text(newick + "\n")
        return returncode

    @staticmethod
    def get_point_estimate_path(output_dir: Path, name: str) -> Path:
        """CATNIP's pick: the family's `is_best` row."""
        return output_dir / "CATNIP" / "networks" / f"{name}.net"

    @staticmethod
    def get_group_estimate_path(output_dir: Path, name: str) -> Path:
        # `execute` converts CATNIP's raw `<name>.csv` to this.
        return output_dir / "CATNIP" / "networks" / f"{name}.family.csv"

    @staticmethod
    def get_log_path(output_dir: Path, name: str) -> Path:
        return output_dir / "CATNIP" / "logs" / f"{name}.log"
