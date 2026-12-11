#!/usr/bin/env bash
# Тайный Санта · Профис — запуск для локальной сети
set -e
cd "$(dirname "$0")"
PORT="${PORT:-8080}"
exec python3 server.py --host 0.0.0.0 --port "$PORT" "$@"
