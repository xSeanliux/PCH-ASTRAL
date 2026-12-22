# CATNIP

CATNIP (formerly CAMUS-NN) infers a **level-1 phylogenetic network** by adding reticulation
edges to a rooted guide tree, as CAMUS does, but weights quartets with a trained neural
network. We run its default, **CAMUS-LQW** (Learned Quartet Weighting), with the trained
model it ships. Method key: `catnip`.

## What it computes

Read from the pinned source (`catnip/evidence.py`, `catnip/infer.py`, `native/`).

- **Input:** for each 4-taxon set, the counts of its three topologies; a rooted binary guide
  tree.
- **Model:** 3 → 8 → 3 network. Features are the set's three topology *frequencies*, sorted;
  output is each topology's probability *p* of being in the true network. It never sees the
  counts, so a set with one quartet looks as certain as one with 100 agreeing quartets.
- **Objective:** signed quartet gain over the guide tree: the sum of weights
  `(2p − 1) · N / 1000` of the topologies the added edges display, with N the total quartet
  count (the same for every set). Larger is better; unlikely topologies count against.
- **Search:** CAMUS's dynamic programme, one network per k, stopping when the gain plateaus.
- **Output:** rooted level-1 networks, topology only (no lengths, no γ).

## How we run it

```text
CatnipRunner.execute                            scripts/lib/inference/runners/catnip.py
├── print_quartets_for_catnip  → count table    scripts/lib/pch.py; one row per 4-taxon set
├── runCATNIP.sh                                scripts/sh/runCATNIP.sh
│   ├── guide_tree --guide G   → guide tree     rooted on the outgroup, polytomies resolved
│   └── run_catnip.py          → N.csv          scripts/py/run_catnip.py, in the bin/catnip venv
│       ├── write_evidence     → weights        CATNIP 7cd58d4, bundled model
│       └── camus-native                        CATNIP's solver, with `--method lqw`'s flags
└── catnip_to_family           → N.family.csv
```

**Why not the `catnip` command:** it fails unless every 4-taxon set has a quartet. PCH
quartets rarely cover them all: 0 of 39 sampled datasets with `PCH_W`, 2 of 39 with
`PCH_W_N`. `run_catnip.py` makes the same calls without that check, so a missing set is no
evidence, as in CAMUS. Our count table equals `camus-count`'s byte for byte (checked on one
31-taxon dataset, 653,199 quartets) and skips its counting pass.

The model was trained on frequencies from **gene trees**. PCH quartets come from linguistic
characters, so its probabilities are uncalibrated here until it is retrained.

## Configuration

```yaml
methods:
  wastral: {}                  # the guide's method must be enabled: it is a dependency
  catnip:
    outgroup_label: OUT        # must equal simulation.outgroup_label
    guide_trees: [pch_wastral, true_tree]
```

| Field | Meaning |
|---|---|
| `outgroup_label` | Every guide is rooted on it. Any label. |
| `guide_trees` | One run each; `CAMUS_GUIDE_TREES`. |
| `quartet_generation` | `[PCH_W]` (default), `PCH_W_N`; one run each. |

All are part of `config_hash`. Fixed choices, not configurable:

| Choice | Value | Why |
|---|---|---|
| variant | LQW | CATNIP's default |
| model | bundled `all-frequency.json` | no retraining yet |
| quartets | all | CATNIP's default sampler |
| guide refinement (`--iterate`) | off | CATNIP's default; needs the outgroup named `OUT` |
| cap on k | none | CATNIP's default |

## Normalising to the network contract

**Point estimate: none.** As CAMUS, picking k is analysis.

CATNIP itself picks the largest gain, the family's last row in all 96 runs checked. It adds too many
edges here: mean k = 5.7 on 12 datasets with no contact.

**Group estimate: `N.family.csv`, one row per k, k = 0 (the guide tree) included.**

| Column | Value |
|---|---|
| `edges_added` | k |
| `network_newick` | as CATNIP wrote it |
| `is_best` | true: each row is its k's best network |
| `signed_quartet_gain` | the objective; 0 at k = 0 |

## Scoring

As CAMUS: `network-score` scores every row against the reference network. The output keeps
the guide's root, so the outgroup check is skipped (`ROOTED_OUTPUT_METHODS`).

## Outputs

`<cond>/CATNIP/networks/`, with `N` = `<dataset stem>.<guide>[.PCH_W_N]`:

| File | Writer | Content |
|---|---|---|
| `N.csv` | `camus-native` | raw networks, one per k |
| `N.log`, `N.branches.json`, `N.metrics.json` | `camus-native` | search log, added edges, timings |
| `N.family.csv` | `CatnipRunner.execute` | group estimate |

The run log is at `<cond>/CATNIP/logs/N.log`.

## Runtime

At most 3.4 s per dataset for model and search on one thread, excluding quartet generation
(48 `network_experiment` datasets, 31 taxa, 320 characters).

## Versus CAMUS

`network_experiment`, `true_tree` guide, `PCH_W`, 12 datasets per h (replica 1 of trees
1–12), scored at k = min(h, largest k):

| h | CATNIP FN | CATNIP FP | CAMUS FN | CAMUS FP |
|---|---|---|---|---|
| 0 | 0.000 | 0.000 | 0.000 | 0.000 |
| 1 | 0.172 | 0.049 | 0.176 | 0.209 |
| 2 | 0.382 | 0.106 | 0.377 | 0.247 |
| 3 | 0.498 | 0.133 | 0.509 | 0.293 |

Weighting each set by its own quartet count instead of N gave FN within 0.002 and FP within
0.02, so CATNIP's own weighting stays.

## References

- CATNIP, pinned at `7cd58d4` (`scripts/sh/installs/install_catnip.sh`), MIT:
  [github.com/vltanh/CATNIP](https://github.com/vltanh/CATNIP)
- CAMUS paper (bioRxiv):
  [10.64898/2026.02.01.703143](https://www.biorxiv.org/content/10.64898/2026.02.01.703143v2)
