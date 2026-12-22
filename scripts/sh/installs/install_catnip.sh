#!/bin/bash
# Install CATNIP into its own venv, bin/catnip. Needs uv, git and g++ >= 11.
# Its own venv: it needs torch, and older numpy than ours. The trained model ships in
# the package. bin/ is git-ignored; this reproduces it.
set -euo pipefail

# Pinned: the version changes results. No tags upstream.
CATNIP_VERSION="${CATNIP_VERSION:-7cd58d4be03dd1032849b9d545c5e682051b755a}"

command -v uv >/dev/null || { echo "uv not found on PATH; run make install-uv"; exit 1; }

echo "Installing CATNIP $CATNIP_VERSION"
mkdir -p bin && rm -rf bin/catnip
uv venv -q --python 3.12 bin/catnip
# Static libstdc++: a module compiler's is newer than the system's on batch nodes.
# Versions: those CATNIP trained its model with (its `train` extra).
CXX="${CXX:-g++} -static-libstdc++ -static-libgcc" \
    uv pip install -q --python bin/catnip/bin/python --torch-backend=cpu \
    torch==2.5.1 numpy==1.26.4 networkx==3.2.1 \
    "catnip @ git+https://github.com/vltanh/CATNIP@$CATNIP_VERSION"
echo "CATNIP $CATNIP_VERSION installed -> bin/catnip"
