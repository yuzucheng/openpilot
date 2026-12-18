#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
if [ ! -f key ]; then openssl rand -hex 10 >key; fi
if [ ! -f cert.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -keyout private.pem -out cert.pem -days 3650 -subj /CN=C3Mirror >/dev/null 2>&1
fi
if [ "${1:-}" = pair ]; then
  openssl x509 -in cert.pem -outform der | sha256sum | cut -c1-16 | tr -d '\n'
  printf -- '-%s\n' "$(cat key)"
  exit
fi
export PYTHONPATH=/data/openpilot:/data/openpilot/pydeps
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
avahi-publish -s "C3 Mirror $(hostname)" _c3mirror._tcp 8743 &
publisher=$!
trap 'kill "$publisher" 2>/dev/null || true' EXIT
nice -n 16 /usr/local/venv/bin/python -u server.py
