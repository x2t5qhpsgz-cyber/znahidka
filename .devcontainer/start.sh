#!/bin/bash
# Запускает приложение в фоне при каждом старте Codespace.
cd "$(dirname "$0")/.." || exit 1
up() { curl -s -m 2 -o /dev/null http://localhost:8765/api/session; }
up && exit 0
mkdir -p data && chmod 700 data
nohup setsid .venv/bin/python run.py --no-browser > data/server.log 2>&1 < /dev/null &
for _ in $(seq 1 40); do up && echo "Знахідка запущена" && exit 0; sleep 1; done
echo "Приложение не запустилось, подробности в data/server.log"; tail -20 data/server.log; exit 1
