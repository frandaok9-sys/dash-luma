#!/bin/sh
# Abre Dash Luma. En Mac: clic derecho > Abrir con > Terminal. En Linux: ./iniciar_mac_linux.sh
cd "$(dirname "$0")" && exec python3 dash_luma.py "$@"
