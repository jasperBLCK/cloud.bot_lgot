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
    summary = LegalWatch(engine, MeasureStore(engine), http_fetcher(settings.legal_fetch_timeout)).sync()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
