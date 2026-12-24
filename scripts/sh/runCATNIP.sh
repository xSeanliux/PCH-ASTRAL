#!/bin/bash
# CATNIP (CAMUS-LQW) network inference: --quartets plus one rooted guide tree in, one
# network per k out. Writes CATNIP's raw <output>/CATNIP/networks/<name>.csv;
# CatnipRunner.execute converts it to <name>.family.csv and CATNIP's pick, <name>.net.
RUNID=""
INPUT=""
TREEOUTPUT=""
NAME=""
QUARTETS=""
GUIDE=""
OUTGROUP=""
while [[ "$#" -gt 0 ]]; do
    case $1 in
        -H|--runid) RUNID="$2"; shift ;;
        -i|--input) INPUT="$2"; shift ;;
        -o|--output) TREEOUTPUT="$2"; shift ;;
        -n|--name) NAME="$2"; shift ;;
        -Q|--quartets) QUARTETS="$2"; shift ;;
        -g|--guide-tree) GUIDE="$2"; shift ;;
        -O|--outgroup) OUTGROUP="$2"; shift ;;
        -h|--help)
            echo "Usage: $0 -H <runid> -i <input> -o <output> -n <name> -Q <quartets> -g <guide> -O <outgroup>"
            echo ""
            echo "  -H, --runid        Run ID"
            echo "  -i, --input        Input characters CSV"
            echo "  -o, --output       Output dir"
            echo "  -n, --name         Run name; names the output files"
            echo "  -Q, --quartets     Quartet count table (print_quartets_for_catnip)"
            echo "  -g, --guide-tree   Guide tree, e.g. pch_astral3 or true_tree"
            echo "                     (all: CAMUS_GUIDE_TREES in scripts/lib/model/guide_tree.py)"
            echo "  -O, --outgroup     Outgroup taxon; the guide tree is rooted on it"
            exit 0
            ;;
        *)
            echo "Unknown parameter passed: $1"
            echo "Use -h or --help for usage"
            exit 1
            ;;
    esac
    shift
done

if [[ -z "$RUNID" || -z "$INPUT" || -z "$NAME" || -z "$QUARTETS" || -z "$TREEOUTPUT" || -z "$GUIDE" || -z "$OUTGROUP" ]]; then
    echo "Error: --runid, --input, --name, --quartets, --output, --guide-tree and --outgroup must be provided."
    echo "Use -h or --help for usage."
    exit 1
fi

if [[ ! -x bin/catnip/bin/python ]]; then
    echo "Error: no bin/catnip; run \`make install-catnip\`."
    exit 1
fi

PCH_SCRATCH="${PCH_SCRATCH:-$HOME/scratch}"
mkdir -p "$PCH_SCRATCH" "$TREEOUTPUT/CATNIP/logs" "$TREEOUTPUT/CATNIP/networks"

SCRATCH_GUIDE_PATH="$PCH_SCRATCH/tmp_guide_$RUNID.tree"

python3 -m scripts.py.guide_tree --guide "$GUIDE" --input "$INPUT" --output "$TREEOUTPUT" \
    --outgroup "$OUTGROUP" \
    > "$SCRATCH_GUIDE_PATH" || exit 1
echo "✅ guide tree ($GUIDE), rooted on $OUTGROUP"

# One thread, as `catnip` sets: else each run starts one per core.
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    bin/catnip/bin/python scripts/py/run_catnip.py \
    --counts "$QUARTETS" \
    --guide "$SCRATCH_GUIDE_PATH" \
    --prefix "$TREEOUTPUT/CATNIP/networks/$NAME" || exit 1
echo "✅ CATNIP network inference"
