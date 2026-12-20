## Experiments

We would like to move towards a more config-driven method of running experiments. Please see `sample_experiment/experiment_specification.yaml`. For now only the simulation of datasets according to a set of base trees & configs are supported, although we are working incorporating inference as well. 

All artifacts of the experiment will be placed in `experiment_folder`. 

### Simulation 

A sample simulation config is specified in `sample_experiment/experiment_specification.yaml` - hopefully it is self-descripting. All simulation artifacts are located under `$experiment_folder/simulation_data`. This also requires three base files from which trees & base configs are derived: 

- `base_config_dir`: a folder containing CSV files which are base configs. Base configs have the file name `$polymorphism_{,no}borrowing`. Other parameters will be derived off of that file. 
- `base_trees_file`: a file containing trees in Newick format.
- `base_networks_dir`: a directory containing networks in `net$A-$B.txt` format, where `$A` is the number of reticulation edges and `$B` is the base tree number (the `$B`-th line in `base_trees_file`). 

#### Borrowing strength

At each contact edge, a character borrows with probability

`P(borrow) = per-character factor x edge strength`

| Part | Default | Set it with |
|---|---|---|
| Factor, one draw per character | Beta(10, 20), mean 1/3 | `borrowing_strength` in `simulation_params` |
| Edge strength | 0.11-0.67, mean 0.32 | 4th `;`-separated field of each contact line in `base_networks_dir` |

```yaml
simulation:
  base_networks_dir: data/base_networks_strength_1 # every edge strength 1.0
  simulation_params:
    - poly: high
      homoplasy_factor: 0.0
      tree_height: 2
      n_chars: 1280
      borrowing_strength: 0.9 # omit for the base config's Beta(10, 20)
```

- `borrowing_strength` is the factor's mean `x`, `0 <= x < 1`: Beta(30x, 30(1-x)). `0` = never borrow.
- Classes with `alpha_trm_site = -1` (`mh`, `mnh`) never borrow, whatever the setting.
- Alone, it gives under 3x the default borrowing, since the mean rises from 1/3 to below 1. To go higher, raise the edge strengths too: the example averages 0.9, against about 0.11 by default.
- It cannot affect trees (`n_horizontal_edges: 0`).
- When set, dataset folders and config files gain `_b{x}`: `simulated_data/high_0.0_2_1280_b0.9/`, `configs/high_0.0_2_1280_b0.9_borrowing.csv`.
- It is not in the seed, so datasets differing only in strength share one.
- Unknown keys in `simulation_params` are rejected.

**Network datasets are not reproducible from their seed.** The simulator seeds the factor's Beta draw from the clock, not `--seed` (`RandomWrapper.java`). Keep the CSVs. Tree datasets are reproducible.

`network_1280_strong` is the example above with 1-3 contact edges; `network_1280` is its default-strength counterpart and `h = 0` baseline.

To run the simulation just run 

```bash
python3 -m scripts.py.cli.main simulation experiments/sample_experiment/experiment_specification.yaml
```
.