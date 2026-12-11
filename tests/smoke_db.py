"""Проверка хранилища на базе из DATABASE_URL (в CI — PostgreSQL): `python -m tests.smoke_db`."""
from __future__ import annotations

import sys

from app.analytics import AnonymizedAnalytics
from app.config import load_settings
from app.db import make_engine
from app.demand import DemandMap
from app.demand import observe as demand_observe
from app.engine import evaluate_measures
from app.legal import LegalWatch
from app.models import AnalyticsEventInput, MeasureUpdate, SurveyInput
from app.storage import MeasureStore, VersionConflict
from tests.scenarios import FakePortal


def main() -> int:
    engine = make_engine(load_settings().database_url)
    store = MeasureStore(engine)
    store.reset_to_seed()
    v = store.get("smol-demo-draft-card").version
    store.update("smol-demo-draft-card", MeasureUpdate(title="Проверка записи", expected_version=v))
    try:
        store.update("smol-demo-draft-card", MeasureUpdate(title="Конфликт", expected_version=v))
        return 1
    except VersionConflict:
        pass
    store.rollback("smol-demo-draft-card", v)
    summary = LegalWatch(engine, store, FakePortal()).sync()
    assert summary["held"], summary
    analytics = AnonymizedAnalytics(engine)
    analytics.track(AnalyticsEventInput(event="session_started"))
    assert analytics.summary()["counters"]["session_started"] >= 1
    demand = DemandMap(engine)
    survey = SurveyInput(region="Смоленская область", registration_region="Смоленская область", age=20,
                         status="orphan", study_status="not_studying", employment_status="unemployed",
                         housing_status="no_housing")
    before = demand.report(store.list_all(), 7)["totals"]["surveys"] or 0
    for _ in range(6):  # повторная запись в ту же ячейку — проверка upsert на этом диалекте
        demand.record(demand_observe(survey, evaluate_measures(store.list_all(), survey), store.list_all()),
                      [m.id for m in store.list_all()])
    assert demand.report(store.list_all(), 7)["totals"]["surveys"] == before + 6
    assert store.audit_log(5) and store.get_history("smol-demo-draft-card")
    store.reset_to_seed()
    print("storage smoke: ok,", engine.dialect.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
