from scripts.lib.types import Polymorphism
from pathlib import Path
import polars as pl
import numpy as np
from polars.datatypes import (
    Int64,
    Float64,
    String,
)

CONFIG_SCHEMA_T: pl.Schema = pl.Schema(
    {
        "nchar": Int64,
        "weight": Int64,
        "sigma_dlc": Float64,
        "sigma_het": Float64,
        "dlc_is_individual": String,
        "height_factor": Int64,
        # Beta(alpha, beta) of the borrowing factor; -1,-1 = never borrows. String
        # keeps the base text verbatim (10, not 10.0) and allows fractions.
        "alpha_trm_site": String,
        "beta_trm_site": String,
        "h_root": Float64,
        "h_factor": Float64,
        "birth_rate": Int64,
        "death_rate": Int64,
        "death_power": Int64,
    }
)

# alpha + beta of every borrowing class in data/base_configs.
BORROWING_CONCENTRATION = 30


def get_borrowing_beta(strength: float) -> tuple[str, str]:
    """(alpha, beta) with mean `strength`; -1,-1 (never borrows) at 0."""
    if strength == 0:
        return "-1", "-1"
    # .10g drops float noise, e.g. 30 * (1 - 0.7) = 9.000000000000002.
    alpha = BORROWING_CONCENTRATION * strength
    beta = BORROWING_CONCENTRATION * (1 - strength)
    return f"{alpha:.10g}", f"{beta:.10g}"


class SimulationConfigFactory:
    poly_level: Polymorphism = Polymorphism.HIGH
    character_count: int
    min_tree_height: int
    homoplasy_factor: float
    do_borrowing: bool
    borrowing_strength: float | None
    base_configs: Path

    def __init__(
        self,
        base_config_path: Path,
        poly_level: Polymorphism = Polymorphism.HIGH,
        character_count: int = 320,
        min_tree_height: int = 4,
        homoplasy_factor: float = 0.1,
        do_borrowing: bool = False,
        borrowing_strength: float | None = None,
    ):
        assert base_config_path.is_dir(), (
            f"Expected base_configs to be a directory. Found {base_config_path=}"
        )
        self.base_configs = base_config_path
        self.poly_level = poly_level
        self.character_count = character_count
        self.min_tree_height = min_tree_height
        self.homoplasy_factor = homoplasy_factor
        self.do_borrowing = do_borrowing
        # Not in update_params: None there means "keep", here "base config's Beta".
        self.borrowing_strength = borrowing_strength

    def update_params(
        self,
        base_config_path: Path | None = None,
        poly_level: Polymorphism | None = None,
        character_count: int | None = None,
        min_tree_height: int | None = None,
        homoplasy_factor: float | None = None,
        do_borrowing: bool | None = None,
    ):
        assert base_config_path is None or base_config_path.is_dir(), (
            f"Expected base_configs to be a directory. Found {base_config_path=}"
        )
        # `is not None`, not `or`: 0.0 and False are real values.
        if base_config_path is not None:
            self.base_configs = base_config_path
        if poly_level is not None:
            self.poly_level = poly_level
        if character_count is not None:
            self.character_count = character_count
        if min_tree_height is not None:
            self.min_tree_height = min_tree_height
        if homoplasy_factor is not None:
            self.homoplasy_factor = homoplasy_factor
        if do_borrowing is not None:
            self.do_borrowing = do_borrowing

    def _get_borrowing_str(self) -> str:
        return "borrowing" if self.do_borrowing else "noborrowing"

    def _to_polars_df(self) -> pl.DataFrame:
        base_config_path = (
            self.base_configs
            / f"{self.poly_level.value}_{self._get_borrowing_str()}.csv"
        )
        assert base_config_path.is_file(), (
            f"Could not find file at {str(base_config_path)}"
        )
        base_df = pl.read_csv(base_config_path)
        transposed = base_df.transpose(include_header=True, column_names="").cast(
            CONFIG_SCHEMA_T
        )

        # character transform
        base_chrs_gcd = np.gcd.reduce(transposed.select(pl.col("nchar")))
        base_chr_count = transposed.select(pl.col("nchar")).sum().item()
        assert (self.character_count * base_chrs_gcd) % base_chr_count == 0, (
            f"Invalid character count: {self.character_count}."
            f"Base config: {base_chrs_gcd=}, {base_chr_count=}"
            f"Would have to multiply nchar of every character class by {self.character_count // base_chrs_gcd} / {base_chr_count // base_chrs_gcd}."
        )
        tree_height_gcd = np.gcd.reduce(transposed.select(pl.col("height_factor")))
        base_min_tree_height = transposed.select(pl.col("height_factor")).min().item()
        # will multiply everything by self.min_tree_height / base_min_tree_height
        assert (self.min_tree_height * tree_height_gcd % base_min_tree_height) == 0, (
            f"Invalid min_tree_height: {self.min_tree_height}, {tree_height_gcd=}, {base_min_tree_height=}"
        )
        transposed = transposed.with_columns(
            ((pl.col("nchar") * self.character_count) // base_chr_count).alias("nchar"),
            (
                (pl.col("height_factor") * self.min_tree_height) // base_min_tree_height
            ).alias("height_factor"),
            pl.lit(self.homoplasy_factor).alias("h_factor"),
            pl.lit(self.homoplasy_factor).alias("h_root"),
            pl.col("column").alias("character_class"),
        ).drop(["column"])
        if self.borrowing_strength is not None:
            alpha, beta = get_borrowing_beta(self.borrowing_strength)
            is_borrowing = pl.col("alpha_trm_site").cast(Float64) > 0
            transposed = transposed.with_columns(
                pl.when(is_borrowing)
                .then(pl.lit(value))
                .otherwise(pl.col(column))
                .alias(column)
                for column, value in (
                    ("alpha_trm_site", alpha),
                    ("beta_trm_site", beta),
                )
            )
        reconstructed = transposed.transpose(include_header=True)
        reconstructed = reconstructed.rename(reconstructed.to_dicts()[-1]).rename(
            {"character_class": ""}
        )
        reconstructed = reconstructed[:-1]

        return reconstructed

    def _get_out_file_name(self) -> str:
        name = f"{self.poly_level.value}_{self.homoplasy_factor}_{self.min_tree_height}_{self.character_count}"
        if self.borrowing_strength is not None:
            name += f"_b{self.borrowing_strength}"
        return f"{name}_{self._get_borrowing_str()}.csv"

    def to_csv(self, out_dir: Path) -> Path:
        assert out_dir.is_dir, f"{str(out_dir)} is not a directory"
        df = self._to_polars_df()
        out_path = out_dir / self._get_out_file_name()
        df.write_csv(
            out_path, quote_style="never"
        )  # never is necessary because first column name is empty string.
        return out_path
