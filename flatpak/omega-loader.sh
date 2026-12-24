#!/bin/sh
# Flatpak entry point: no arguments opens the loader; `omega-loader doctor`, `install <exe>` and the rest work as omega-linux.
export PYTHONPATH="/app/lib/omega-linux:/app/lib/python3.14/site-packages${PYTHONPATH:+:$PYTHONPATH}"
[ $# -eq 0 ] && set -- run
exec python3 -m omega_linux "$@"
