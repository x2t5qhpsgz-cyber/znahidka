#!/bin/bash
# Двойной клик запускает приложение. При первом запуске само скачает всё нужное (около минуты).
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "Не найдена программа uv, она нужна для запуска."
  echo "Установите её командой:  curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "Затем откройте этот файл снова."
  read -r -p "Нажмите Enter, чтобы закрыть окно."
  exit 1
fi
if curl -s -m 2 http://localhost:8765/api/session >/dev/null 2>&1; then
  echo "Приложение уже запущено, открываю его в браузере."
  open http://localhost:8765
  exit 0
fi
echo "Запускаю..."
uv run --no-dev --quiet python run.py "$@" || read -r -p "Приложение остановилось. Нажмите Enter, чтобы закрыть окно."
