"""Запуск: python run.py [--lan] [--no-browser]"""
from __future__ import annotations

import os
import sys
import threading
import webbrowser

PORT = int(os.environ.get("PORT", "8765"))


def main() -> None:
    lan = "--lan" in sys.argv
    if lan:
        os.environ["ZNAHIDKA_LAN"] = "1"
    import uvicorn

    from app import auth, config
    from app.db import db

    db.open()
    if lan and not auth.has_password():
        sys.exit("Чтобы открыть приложение с телефона, сначала задайте пароль: «Настройки», раздел «Данные и безопасность».")
    url = f"http://localhost:{PORT}"
    print(f"\n  {config.APP_NAME} работает: {url}", flush=True)
    if lan:
        for ip in auth.lan_addresses():
            print(f"  С телефона в той же сети Wi-Fi: http://{ip}:{PORT}", flush=True)
    print("  Чтобы остановить приложение, закройте это окно или нажмите Ctrl+C.\n", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run("app.main:app", host="0.0.0.0" if lan else "127.0.0.1", port=PORT, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
