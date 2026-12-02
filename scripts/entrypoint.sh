#!/bin/sh
set -eu

python - <<'PY'
import os
import time

import psycopg

url = os.environ["DATABASE_URL"].replace("postgresql+psycopg", "postgresql", 1)
last = None
for _ in range(30):
    try:
        with psycopg.connect(url) as conn:
            conn.execute("SELECT 1")
        break
    except Exception as exc:
        last = exc
        time.sleep(1)
else:
    raise SystemExit(f"database not ready: {last}")
PY

alembic upgrade head
python -m scripts.seed
exec uvicorn app.main:app --host 0.0.0.0 --port 8077
