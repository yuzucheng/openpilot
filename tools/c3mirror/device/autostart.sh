#!/bin/bash
cd /data/c3mirror || exit 1
umask 077
exec >>boot.log 2>&1
for delay in 2 5 10 20 30; do
  sleep "$delay"
  if [ -e disabled ]; then exit 0; fi
  if tmux has-session -t c3mirror 2>/dev/null; then exit 0; fi
  mode=start
  if cmp -s backup/after/system/ui/lib/application.py /data/openpilot/openpilot/system/ui/lib/application.py && cmp -s c3mirror_hook.py /data/openpilot/openpilot/system/ui/lib/c3mirror_hook.py; then
    mode=control
  fi
  bash manage.sh "$mode" && exit 0
done
