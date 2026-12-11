"""讀取 .env 設定（極簡版，不需 python-dotenv）。"""
import os
from pathlib import Path


def load_dotenv(path, environ=None):
    """把 .env 中的 KEY=VALUE 載入環境變數；已存在的環境變數不會被覆蓋。

    回傳是否找到檔案。不會印出任何值。
    """
    environ = os.environ if environ is None else environ
    path = Path(path)
    if not path.is_file():
        return False
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in environ:
            environ[key] = value
    return True
