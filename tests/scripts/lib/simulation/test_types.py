from scripts.lib.simulation.types import SimulationConfigFactory, CONFIG_SCHEMA_T
from scripts.lib.types import Polymorphism
import pytest
import os
from pathlib import Path
from polars.testing import assert_series_equal
import polars as pl


SIMULATION = Path(__file__).parent


def test_sim_factory_bad_dir():
    with pytest.raises(AssertionError) as e:
        _ = SimulationConfigFactory(base_config_path=Path("does_not_exist"))
    assert "Expected base_configs to be a directory" in str(e.value)


def test_out_file_name(tmp_path: Path):
    tmp_dir = tmp_path / "tmp_base_config"
    os.mkdir(tmp_dir)
    scf = SimulationConfigFactory(
        base_config_path=tmp_dir,
        poly_level=Polymorphism.VERYHIGH,
        homoplasy_factor=123,
        min_tree_height=44,
        character_count=320,
    )
    assert scf._get_out_file_name() == "veryhigh_123_44_320_noborrowing.csv"


def test_update_params_keeps_falsy_values(tmp_path: Path):
    scf = SimulationConfigFactory(base_config_path=tmp_path, do_borrowing=True)
    scf.update_params(homoplasy_factor=0.0, do_borrowing=False)
    assert scf.homoplasy_factor == 0.0
    assert scf.do_borrowing is False


def test_update_params_none_keeps_current(tmp_path: Path):
    scf = SimulationConfigFactory(base_config_path=tmp_path, homoplasy_factor=0.3)
    scf.update_params()
    assert scf.homoplasy_factor == 0.3


def test_base_config_does_not_exist():
    scf = SimulationConfigFactory(base_config_path=SIMULATION / "sample_base_config")
    with pytest.raises(AssertionError) as e:
        scf._to_polars_df()

    assert "Could not find file at" in str(e.value)


def test_to_polars_df_raise_invalid_chr_count():
    scf = SimulationConfigFactory(
        base_config_path=SIMULATION / "sample_base_config",
        poly_level=Polymorphism.LOW,
        character_count=321,
    )
    with pytest.raises(AssertionError) as e:
        scf._to_polars_df()

    assert "Invalid character count" in str(e.value)


def test_to_polars_df_raise_invalid_tree_height():
    scf = SimulationConfigFactory(
        base_config_path=SIMULATION / "sample_base_config",
        poly_level=Polymorphism.LOW,
        min_tree_height=4,
    )
    with pytest.raises(AssertionError) as e:
        scf._to_polars_df()

    assert "Invalid min_tree_height" in str(e.value)


def test_to_polars_valid():
    scf = SimulationConfigFactory(
        base_config_path=SIMULATION / "sample_base_config",
        poly_level=Polymorphism.LOW,
        min_tree_height=6,
        homoplasy_factor=7122,
        character_count=640,
    )
    df = scf._to_polars_df()

    transposed = df.transpose(include_header=True, column_names="").cast(
        CONFIG_SCHEMA_T
    )
    assert transposed.select(pl.col("nchar")).sum().item() == 640
    assert_series_equal(
        transposed["h_factor"], pl.Series([7122.0] * len(transposed)), check_names=False
    )
    assert_series_equal(
        transposed["h_root"], pl.Series([7122.0] * len(transposed)), check_names=False
    )
    assert transposed.select(pl.col("height_factor")).min().item() == 6


BASE_CONFIGS = Path("data/base_configs")


def _read_beta(
    tmp_path: Path, strength: float | None, do_borrowing: bool = True
) -> tuple[list[str], list[str]]:
    """The written (alpha, beta) rows, as text."""
    path = SimulationConfigFactory(
        base_config_path=BASE_CONFIGS,
        do_borrowing=do_borrowing,
        borrowing_strength=strength,
    ).to_csv(tmp_path)
    rows = {
        line.split(",")[0]: line.split(",")[1:]
        for line in path.read_text().splitlines()
    }
    return rows["alpha_trm_site"], rows["beta_trm_site"]


@pytest.mark.parametrize(
    "strength, alpha, beta",
    [
        (None, "10", "20"),
        (0.0, "-1", "-1"),
        (0.25, "7.5", "22.5"),
        (0.7, "21", "9"),  # 30 * (1 - 0.7) = 9.000000000000002
        (0.9, "27", "3"),
    ],
)
def test_borrowing_strength_sets_only_borrowing_classes(
    tmp_path: Path, strength: float | None, alpha: str, beta: str
):
    # The first two classes carry the -1 sentinel.
    assert _read_beta(tmp_path, strength) == (
        ["-1"] * 2 + [alpha] * 12,
        ["-1"] * 2 + [beta] * 12,
    )


def test_borrowing_strength_leaves_noborrowing_config_alone(tmp_path: Path):
    assert _read_beta(tmp_path, 0.9, do_borrowing=False) == (["-1"] * 14, ["-1"] * 14)


def test_every_config_gets_its_own_file_name():
    names = [
        SimulationConfigFactory(
            base_config_path=BASE_CONFIGS,
            min_tree_height=2,
            character_count=1280,
            homoplasy_factor=0.0,
            do_borrowing=do_borrowing,
            borrowing_strength=strength,
        )._get_out_file_name()
        for strength in (None, 0.0, 0.9)
        for do_borrowing in (True, False)
    ]
    assert names == [
        "high_0.0_2_1280_borrowing.csv",
        "high_0.0_2_1280_noborrowing.csv",
        "high_0.0_2_1280_b0.0_borrowing.csv",
        "high_0.0_2_1280_b0.0_noborrowing.csv",
        "high_0.0_2_1280_b0.9_borrowing.csv",
        "high_0.0_2_1280_b0.9_noborrowing.csv",
    ]
