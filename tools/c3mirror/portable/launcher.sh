#!/usr/bin/env bash
set -eu
cd /data/c3mirror
# A later egpucp upgrade owns the bundled service itself.
if grep -q 'tools/c3mirror/device/watchdog.py' /data/openpilot/launch_chffrplus.sh; then exit 0; fi
export PYTHONPATH="/data/openpilot/pydeps:/data/openpilot"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
exec nice -n 16 /usr/local/venv/bin/python -Bu watchdog.py >/tmp/c3mirror-portable.log 2>&1
