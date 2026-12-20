# Table Schemas

Source of truth: `scripts/py/cli/schemata.py`. If this file disagrees, the code wins. Join keys: `KEYS.md`. Changing a schema: add an entry to `MIGRATIONS.md`.

All paths are under `<experiment>/` (`experiment_folder:` in the YAML). All tables are plain CSVs read and written with the polars schema named below.

```mermaid
erDiagram
  model_graph_registry ||--o{ simulated_data_registry : "horizontal_edges, model_tree"
  config_registry ||--o{ simulated_data_registry : "sim config key"
  simulated_data_registry ||--o{ inference_registry : "path = dataset_id"
  inference_registry ||--o| scores : "dataset_id, method, config_hash"
  inference_registry ||--o{ network_scores : "dataset_id, method, config_hash"
```

## `model_graph_registry`

`simulation_data/model_graph_registry.csv` · writer `handle_simulation` · `MODEL_GRAPH_REGISTRY` · key `(horizontal_edges, model_tree)`

Base trees (`horizontal_edges = 0`) and networks. `handle_score` reads the `0` row as the reference.

| Column | Type | Meaning |
|---|---|---|
| `horizontal_edges` | Int64 | Reticulation edges; `0` = tree. |
| `model_tree` | Int64 | Base tree number. |
| `path` | String | Copied model file. |
| `outgroup_label` | String | Grafted outgroup taxon; null when the experiment has none. |
| `outgroup_seed` | Int64 | Seed for the graft's lengths. |
| `outgroup_branch_length` | Float64 | Outgroup branch, U(0.9, 1.0). |
| `ingroup_stem_length` | Float64 | Ingroup stem, U(0.0, 0.1). |

## `config_registry`

`simulation_data/config_registry.csv` · writer `handle_simulation` · `CONFIG_REGISTRY_SCHEMA` · key `(poly_level, character_count, min_tree_height, homoplasy_factor, do_borrowing, borrowing_strength)`

| Column | Type | Meaning |
|---|---|---|
| `poly_level` | String | `verylow` to `veryhigh`. |
| `character_count` | Int64 | Characters simulated. |
| `min_tree_height` | Int64 | Minimum tree height. |
| `homoplasy_factor` | Float64 | Homoplasy. |
| `do_borrowing` | Boolean | Config used for networks. |
| `path` | String | Generated simulator config: `configs/{poly}_{homoplasy}_{height}_{chars}[_b{x}]_{borrowing,noborrowing}.csv`. |
| `borrowing_strength` | Float64 | Mean per-character borrowing factor `x`; null = the base config's. |

## `simulated_data_registry`

`simulation_data/simulated_data_registry.csv` · writer `handle_simulation` · `SIMULATED_DATA_REGISTRY_SCHEMA` · key = the four config columns + `(horizontal_edges, model_tree, replica, borrowing_strength)`

One row per dataset CSV. Inference input.

| Column | Type | Meaning |
|---|---|---|
| `poly_level`, `character_count`, `min_tree_height`, `homoplasy_factor` | as in `config_registry` | Sim config key. |
| `horizontal_edges`, `model_tree` | Int64 | Model graph key. |
| `replica` | Int64 | Replicate number. |
| `path` | String | Dataset CSV: `simulated_data/{poly}_{homoplasy}_{height}_{chars}[_b{x}]/sim_{edges}_{tree}_{replica}.csv`. Becomes `dataset_id`. |
| `borrowing_strength` | Float64 | As in `config_registry`. Not in the seed. |

Registries without `borrowing_strength` read as null: no migration needed.

## `inference_registry`

`inference_data/inference_registry.csv` · writer `registry.compact` (rows from `registry.write_result` shards) · `INFERENCE_REGISTRY_SCHEMA` · key `(dataset_id, method, config_hash)`

One row per **successful** run; failures and blocks are never rows. Last-writer-wins by `ran_at`.

| Column | Type | Meaning |
|---|---|---|
| `dataset_id` | String | Canonical input CSV path (`registry.canonical_path`). |
| `method` | String | `InferenceMethod` value (`mp`, `pch_astral3`, `camus`, ...). |
| `config_hash` | String | sha256 of the method config JSON (`hash_config`). |
| `method_config_json` | String | The config that was hashed. |
| `runtime_seconds` | Float64 | Wall time. |
| `point_estimate_newick` | String | Tree, or network (SNaQ, BROOQS, NetCS), inline. Empty when the method has no point estimate (CAMUS). |
| `group_estimate_path` | String | The set file (trees) or family CSV (networks, see [network family](#network-family-csv)); null if none. |
| `consensus_method` | String | How the set collapsed to the point estimate; null if none. |
| `status` | String | Always `ok`. |
| `ran_at` | String | ISO8601 UTC. |
| `log_path` | String | Run log. |

Join to sim: `dataset_id == simulated_data_registry.path`.

## `scores`

`inference_data/scores.csv` · writer `handle_score` · `SCORES_SCHEMA` · key `(dataset_id, method, config_hash)`

RF error of each point estimate against the base tree. Rows with an empty `point_estimate_newick`, and network methods, are skipped.

| Column | Type | Meaning |
|---|---|---|
| `dataset_id` | String | As in `inference_registry`. |
| `method` | String | As in `inference_registry`. |
| `config_hash` | String | As in `inference_registry`. |
| `fn_rate` | Float64 | False-negative rate. |
| `fp_rate` | Float64 | False-positive rate. |

Join to the registry on the three key columns.

## Network family CSV

`<cond>/<METHOD>/networks/<name>.family.csv` · writer the method's `Runner.execute` (`CamusRunner` via `camus_to_family`, `SnaqRunner` via `snaq_to_family`) · `NETWORK_FAMILY_SCHEMA` · one row per network

A network run's `group_estimate_path`. The tool's raw output stays beside it.

A network method with no family (BROOQS, NetCS) is scored on its point estimate: one `is_best` row, `edges_added` = its distinct `#H<n>` labels.

| Column | Type | Meaning |
|---|---|---|
| `edges_added` | Int64 | Reticulation edges in the network. `camus_bidirectional`: contact events (its k), up to two hybrids each; compare to h, not 2h (ADR 0001). |
| `network_newick` | String | As the tool wrote it, lengths and γ kept; stripped only at scoring, which also renumbers 0-indexed hybrids. |
| `is_best` | Boolean | The method's own pick by its own objective, not by accuracy: at most one per `edges_added` in a family (one run). CAMUS: every row (each k's optimum); SNaQ: lowest `-loglik` consistent with the outgroup, or none (see below). |

Method-specific columns may follow: CAMUS `quartet_satisfied_percent`; SNaQ `neg_loglik`.

SNaQ only: it fits unrooted quartet CFs, so its networks are semi-directed (root not identifiable), and cluster scoring is root-dependent. Pipeline:

1. SNaQ writes its best and `.networks` alternatives (other hybrid placements); rows keep `.networks` order and SNaQ's newick.
2. `is_best` is the lowest `-loglik` row (failed `-1` rows skipped) consistent with the outgroup: `rootatnode!` accepts it. None consistent: no row `is_best`, nothing scored.
3. Its newick is `.net`: that network rerooted on the outgroup. None: no `.net`, empty `point_estimate_newick`, run still `ok`.
4. CmpNets scores `.net` against the true network.

NetCS only: no family. Its `.net` is rerooted on the outgroup; if a hybrid is above the outgroup it cannot be, and is kept as NetCS wrote it (then not scored, see `network_scores`). It may keep polytomies (blobs of degree < 5).

Trees root on any edge; CAMUS, BROOQS and PhyloNet output rooted networks.

## `network_scores`

`inference_data/network_scores.csv` · writer `handle_network_score` · `NETWORK_SCORES_SCHEMA` · key `(dataset_id, method, config_hash, edges_added)`

PhyloNet `CmpNets -m cluster` of each `is_best` row of each network run's family CSV, lengths and γ stripped and 0-indexed hybrids renumbered, against the reference network. Existing keys are kept, failures and timeouts included, so a slow network is not retried each run.

A network not rooted on its dataset's outgroup (the outgroup is not a leaf child of the root) is not scored: null rates, status `ok`. Cluster scoring is root-dependent. No outgroup: every network is scored.

| Column | Type | Meaning |
|---|---|---|
| `dataset_id` | String | As in `inference_registry`. |
| `method` | String | As in `inference_registry`. |
| `guide_tree` | String | From `method_config_json` (`guide_trees`, one per run) for guided methods (SNaQ: its start tree); null otherwise. Not part of the key. |
| `quartet_generation_strategy` | String | From `method_config_json` (`quartet_generation`, one per run): `PCH_W` or `PCH_W_N`; null for non-quartet methods. Not part of the key. |
| `config_hash` | String | As in `inference_registry`. |
| `edges_added` | Int64 | From the family CSV. |
| `fn_rate` | Float64 | False-negative rate; null unless `ok`, or if not rooted on the outgroup. |
| `fp_rate` | Float64 | False-positive rate; null unless `ok`, or if not rooted on the outgroup. |
| `runtime_seconds` | Float64 | CmpNets wall time. |
| `status` | String | `ok`, `failed` or `timeout`. |
