#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
running() {
  [ -f server.pid ] || return 1
  pid=$(cat server.pid)
  [[ $pid =~ ^[0-9]+$ ]] && [[ "$(readlink /proc/$pid/cwd)" = "$PWD" ]] && grep -aq 'server.py' /proc/$pid/cmdline
}
case "${1:-}" in
  build)
    gcc -Wall -O3 -march=native -I/usr/include/libdrm scanout.c -ldrm -o scanout.new
    mv scanout.new scanout
    python3 install.py check ;;
  pair) bash run.sh pair ;;
  start|control|render)
    if running; then echo 'Already started. Stop before changing mode.'; exit 1; fi
    input=0; direct=1
    if [ "$1" != start ]; then
      test -f backup/after/system/ui/lib/application.py
      cmp backup/after/system/ui/lib/application.py /data/openpilot/openpilot/system/ui/lib/application.py
      input=1
    fi
    if [ "$1" = render ]; then direct=0; fi
    tmux new-session -d -s c3mirror -c "$PWD" "C3_INPUT=$input C3_DIRECT=$direct bash run.sh >service.log 2>&1"
    for i in {1..30}; do
      if running && [ "$(curl -ks --max-time 2 -o /dev/null -w '%{http_code}' https://127.0.0.1:8743/preview)" = 401 ]; then
        echo "C3 Mirror ready ($1)"; exit
      fi
      sleep .5
    done
    tail service.log; exit 1 ;;
  stop)
    if running; then
      kill -TERM "$pid"
      for i in {1..30}; do running || break; sleep .5; done
      if running; then echo 'Still stopping'; exit 1; fi
    fi ;;
  install-input) python3 install.py install ;;
  remove-input) bash manage.sh stop; python3 install.py restore ;;
  uninstall)
    python3 boot.py disable
    bash manage.sh stop
    if [ -d backup ]; then python3 install.py restore; fi
    if [[ "$PWD" = /data/c3mirror ]]; then
      cd /data; mv c3mirror "c3mirror.disabled.$(date +%s)"
    fi ;;
  *) echo 'build | start | stop | pair | install-input | control | render | remove-input | uninstall'; exit 1 ;;
esac
