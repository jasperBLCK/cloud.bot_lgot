"""Разовая сверка с законодательной базой: `python -m app.sync` (для cron / задания по расписанию)."""
from __future__ import annotations

import json
import sys

from app.config import load_settings
from app.db import make_engine
from app.legal import LegalWatch, http_fetcher
from app.storage import MeasureStore


def main() -> int:
    settings = load_settings()
    engine = make_engine(settings.database_url)
    watch = LegalWatch(engine, MeasureStore(engine), http_fetcher(settings.legal_fetch_timeout))
    summary = watch.sync()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if "--export-snapshots" in sys.argv and not summary["errors"]:
        print("snapshots exported:", watch.export_snapshots())
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
