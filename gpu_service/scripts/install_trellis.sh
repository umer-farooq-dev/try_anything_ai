#!/usr/bin/env bash
# Installs Microsoft TRELLIS (photo → 3D) into the gpu_service environment on the GPU server.
# Pin the commit you tested; record name + version (+ licence) in the console → AI model licences.
set -euo pipefail
TRELLIS_COMMIT="${TRELLIS_COMMIT:?set TRELLIS_COMMIT to the tested commit of github.com/microsoft/TRELLIS}"
git clone https://github.com/microsoft/TRELLIS.git /opt/trellis
cd /opt/trellis
git checkout "$TRELLIS_COMMIT"
git submodule update --init --recursive
# The repo's own setup installs its CUDA extensions; see its README for the flags that match your GPU.
. ./setup.sh --basic --xformers --flash-attn --diffoctreerast --spconv --mipgaussian --kaolin --nvdiffrast
echo "/opt/trellis" > "$(python -c 'import site; print(site.getsitepackages()[0])')/trellis.pth"
echo "TRELLIS installed at commit $TRELLIS_COMMIT"
