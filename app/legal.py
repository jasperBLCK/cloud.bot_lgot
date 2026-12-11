"""Сверка карточек с официальными текстами законов (ips.pravo.gov.ru).

Каждая карточка ссылается на статью закона и хранит «отпечаток» её текста на
момент проверки. Синхронизация скачивает действующую редакцию, сравнивает
отпечатки и, если статья изменилась или исчезла, снимает карточку с показа до
подтверждения редактором. Автоматически переписывать условия нельзя: решение
о новом тексте карточки принимает человек.
"""
from __future__ import annotations

import difflib
import hashlib
import html
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

import httpx
from sqlalchemy import desc, func, insert, select, text
from sqlalchemy.engine import Engine

from app import db
from app.config import DATA_DIR

IPS_URL = "http://ips.pravo.gov.ru/api/ips/legislation/document?baseid=None&hash={hash}"


@dataclass(frozen=True)
class LegalAct:
    id: str
    title: str
    ips_hash: str = ""
    # Региональные акты: сводного текста на портале нет, поэтому следим за официальной
    # публикацией законов, вносящих в них изменения (publication.pravo.gov.ru).
    pub_block: str = ""
    pub_name: str = ""
    number: str = ""  # номер акта, как его пишут в тексте: «159-ФЗ», «89-з»

    @property
    def tracks_amendments(self) -> bool:
        return bool(self.pub_block)

    @property
    def url(self) -> str:
        if self.tracks_amendments:
            return f"http://publication.pravo.gov.ru/documents/block/{self.pub_block}"
        return IPS_URL.format(hash=self.ips_hash)


ACTS: dict[str, LegalAct] = {
    a.id: a
    for a in [
        LegalAct(
            "159-FZ",
            "Федеральный закон от 21.12.1996 № 159-ФЗ «О дополнительных гарантиях по социальной поддержке "
            "детей-сирот и детей, оставшихся без попечения родителей»",
            "c840b6e32d0f8f5dd2f946c606aa4424a7eee6e7fc6ad7a9ed7c0ff93127c5e6",
            number="159-ФЗ",
        ),
        LegalAct(
            "565-FZ",
            "Федеральный закон от 12.12.2023 № 565-ФЗ «О занятости населения в Российской Федерации»",
            "7bb0fed0c0bef53b2e7195af8940935397d9b15124b536944e24727ae8d69986",
            number="565-ФЗ",
        ),
        LegalAct(
            "324-FZ",
            "Федеральный закон от 21.11.2011 № 324-ФЗ «О бесплатной юридической помощи в Российской Федерации»",
            "b8413138fe06a0395cf7799b1521c3e122b48c39a023abc0cebfc1cbeb842926",
            number="324-ФЗ",
        ),
        LegalAct(
            "SMOL-89-Z",
            "Закон Смоленской области от 29.09.2005 № 89-з «Об обеспечении дополнительных гарантий по социальной "
            "поддержке и установлении дополнительных видов социальной поддержки детей-сирот и детей, оставшихся "
            "без попечения родителей, на территории Смоленской области»",
            pub_block="region67",
            number="89-з",
            pub_name="Об обеспечении дополнительных гарантий по социальной поддержке и установлении "
                     "дополнительных видов социальной поддержки детей-сирот",
        ),
    ]
}

_ANNOTATION = re.compile(
    r"\((?:В редакции|Дополнение|Дополнен|Утратил|Утратила|Наименование|Пункт|Статья|Часть|Абзац|Подпункт|Особенности)[^)]*\)"
)
_ARTICLE_HEAD = re.compile(r"^Статья (\d+(?:\.\d+)?)\.?(?: |$)", re.MULTILINE)
_EDITION = re.compile(r"от (\d{2})\.(\d{2})\.(\d{4})\s*$")


@dataclass
class ParsedAct:
    title: str
    edition: Optional[str]  # ISO-дата действующей редакции
    articles: dict[str, str]


def parse_act_html(raw: str) -> ParsedAct:
    title_match = re.search(r"<title>([^<]*)", raw)
    title = html.unescape(title_match.group(1)).strip() if title_match else ""
    edition = None
    m = _EDITION.search(title)
    if m:
        edition = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"

    text = re.sub(r"<(script|style)[\s\S]*?</\1>", "", raw)
    text = re.sub(r"<!--[\s\S]*?-->", "", text)
    # Надстрочный индекс: «Статья 8<span class="W9">1</span>» → «Статья 8.1»
    text = re.sub(r"<(?:sup|span class=\"W9\")[^>]*>\s*(\d+)\s*</(?:sup|span)>", r".\1", text)
    text = re.sub(r"</?(?:p|div|h\d|title|head|body|tr|li|br)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"[ \t\r\xa0]+", " ", text)
    text = "\n".join(line.strip() for line in text.split("\n") if line.strip())

    articles: dict[str, str] = {}
    heads = list(_ARTICLE_HEAD.finditer(text))
    for idx, head in enumerate(heads):
        end = heads[idx + 1].start() if idx + 1 < len(heads) else len(text)
        number = head.group(1)
        # Первое вхождение — оглавление/текст; берём самый длинный фрагмент с этим номером.
        body = text[head.start():end].strip()
        if len(body) > len(articles.get(number, "")):
            articles[number] = body
    return ParsedAct(title=title, edition=edition, articles=articles)


WHOLE_ACT = "*"  # привязка ко всему акту (для актов, по которым отслеживаются изменяющие законы)


def parse_amendments(raw: str) -> ParsedAct:
    """Список опубликованных законов о внесении изменений → «текст» для сравнения отпечатков."""
    items = json.loads(raw)
    laws = sorted(
        (
            (i["publishDateShort"][:10], str(i["number"]), re.sub(r"\s+", " ", i["name"]).strip(), i["eoNumber"])
            for i in items
            if str(i.get("number", "")).lower().endswith("-з")
            and i.get("name", "").lower().startswith("о внесении изменени")
        )
    )
    if not laws:
        raise ValueError("В официальной публикации не найдено ни одного изменяющего закона.")
    lines = [
        f"{day}: закон № {number}, номер публикации {eo} ({name.replace(';', ',').replace('.', '')});"
        for day, number, name, eo in laws
    ]
    return ParsedAct(title="", edition=laws[-1][0], articles={WHOLE_ACT: "\n".join(lines)})


def parse_act(act: LegalAct, raw: str) -> ParsedAct:
    return parse_amendments(raw) if act.tracks_amendments else parse_act_html(raw)


def ref_label(act_id: str, article: str) -> str:
    return f"Закон {act_id}" if article == WHOLE_ACT else f"Статья {article} закона {act_id}"


def normalize_article(text: str) -> str:
    """Убираем служебные пометки о редакциях: отпечаток должен зависеть только от нормы."""
    text = _ANNOTATION.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def fingerprint(text: str) -> str:
    return hashlib.sha256(normalize_article(text).encode("utf-8")).hexdigest()


def short_diff(old: str, new: str, limit: int = 12) -> list[str]:
    old_s = re.split(r"(?<=[.;])\s+", normalize_article(old))
    new_s = re.split(r"(?<=[.;])\s+", normalize_article(new))
    out = [
        line
        for line in difflib.unified_diff(old_s, new_s, lineterm="", n=0)
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]
    return [line[:400] for line in out[:limit]]


Fetcher = Callable[[LegalAct], str]


def http_fetcher(timeout: float = 30.0) -> Fetcher:
    def _fetch(act: LegalAct) -> str:
        if act.tracks_amendments:
            items, page = [], 1
            while True:
                resp = httpx.get(
                    "http://publication.pravo.gov.ru/api/Documents",
                    params={"PageSize": 100, "Index": page, "Block": act.pub_block, "Name": act.pub_name},
                    timeout=timeout, headers={"User-Agent": "lgoty-navigator/1.0"},
                )
                resp.raise_for_status()
                data = resp.json()
                items.extend(data["items"])
                if page >= data.get("pagesTotalCount", 1) or page >= 10:
                    return json.dumps(items, ensure_ascii=False)
                page += 1
        resp = httpx.get(act.url, timeout=timeout, follow_redirects=True, headers={"User-Agent": "lgoty-navigator/1.0"})
        resp.raise_for_status()
        return resp.text

    return _fetch


SEED_SNAPSHOTS = DATA_DIR / "legal_snapshots.json"


_SYNC_LOCK = 67_090  # advisory-блокировка PostgreSQL для плановой сверки


class LegalWatch:
    def __init__(self, engine: Engine, store, fetcher: Optional[Fetcher] = None,
                 seed_snapshots: Path = SEED_SNAPSHOTS):
        self._engine = engine
        self._store = store
        self._fetcher = fetcher or http_fetcher()
        self._load_seed_snapshots(seed_snapshots)

    def _load_seed_snapshots(self, path: Path) -> None:
        """Официальные тексты статей, по которым сверены начальные карточки.

        Нужны, чтобы цитата и заголовок статьи были доступны до первой сверки с порталом.
        Запись принимается, только если отпечаток текста совпадает с заявленным.
        """
        if not path.exists():
            return
        with self._engine.begin() as conn:
            if conn.execute(select(func.count()).select_from(db.legal_articles)).scalar_one():
                return
            for item in json.loads(path.read_text(encoding="utf-8")):
                if fingerprint(item["text"]) != item["fingerprint"]:
                    continue
                conn.execute(insert(db.legal_articles).values(
                    act_id=item["act_id"], article=item["article"], edition=item["edition"],
                    fingerprint=item["fingerprint"], text=item["text"],
                    fetched_at=datetime.fromisoformat(item["fetched_at"]),
                ))

    def snapshot(self, act_id: str, article: str, fp: str):
        """Сохранённый официальный текст статьи с данным отпечатком."""
        return self._last_snapshot(act_id, article, fp)

    def export_snapshots(self, path: Path = SEED_SNAPSHOTS) -> int:
        """Сохраняет тексты, на которые ссылаются карточки (для data/legal_snapshots.json)."""
        items, seen = [], set()
        for card in self._store.list_all():
            for ref in card.legal_refs:
                key = (ref.act_id, ref.article, ref.checked_fingerprint)
                row = self._last_snapshot(*key) if ref.checked_fingerprint and ref.article != WHOLE_ACT else None
                if row and key not in seen:
                    seen.add(key)
                    items.append({"act_id": row["act_id"], "article": row["article"], "edition": row["edition"],
                                  "fingerprint": row["fingerprint"], "fetched_at": row["fetched_at"].isoformat(),
                                  "text": row["text"]})
        items.sort(key=lambda i: (i["act_id"], i["article"]))
        path.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return len(items)

    def _last_snapshot(self, act_id: str, article: str, fp: Optional[str] = None):
        q = select(db.legal_articles).where(
            db.legal_articles.c.act_id == act_id, db.legal_articles.c.article == article
        )
        if fp:
            q = q.where(db.legal_articles.c.fingerprint == fp)
        with self._engine.connect() as conn:
            return conn.execute(q.order_by(desc(db.legal_articles.c.id)).limit(1)).mappings().first()

    def _save_snapshot(self, act_id: str, article: str, edition: Optional[str], text: str) -> str:
        fp = fingerprint(text)
        last = self._last_snapshot(act_id, article)
        if not last or last["fingerprint"] != fp:
            with self._engine.begin() as conn:
                conn.execute(
                    insert(db.legal_articles).values(
                        act_id=act_id,
                        article=article,
                        edition=edition,
                        fingerprint=fp,
                        text=text,
                        fetched_at=datetime.now(timezone.utc),
                    )
                )
        return fp

    def sync(self) -> dict:
        """Скачивает законы, на которые ссылаются карточки, и обновляет их legal_state."""
        cards = self._store.list_all()
        act_ids = sorted({ref.act_id for c in cards for ref in c.legal_refs})
        parsed: dict[str, ParsedAct] = {}
        errors: dict[str, str] = {}
        for act_id in act_ids:
            act = ACTS.get(act_id)
            if not act:
                errors[act_id] = "Закон не зарегистрирован в справочнике ACTS."
                continue
            try:
                result = parse_act(act, self._fetcher(act))
                if not result.articles:
                    raise ValueError("В ответе портала не найдено ни одной статьи.")
                parsed[act_id] = result
            except Exception as exc:  # сеть, формат — карточки не трогаем, фиксируем сбой
                errors[act_id] = f"{type(exc).__name__}: {exc}"[:300]

        held: list[dict] = []
        released: list[str] = []
        baselined: list[str] = []
        for card in cards:
            if not card.legal_refs:
                continue
            if any(ref.act_id not in parsed for ref in card.legal_refs):
                continue  # нет свежих данных по одному из законов — состояние не меняем
            state, notes, new_refs, changed_refs = "ok", [], [], False
            for ref in card.legal_refs:
                act = parsed[ref.act_id]
                text = act.articles.get(ref.article)
                if text is None:
                    state = "missing"
                    notes.append(f"{ref_label(ref.act_id, ref.article)}: не найдено в действующей редакции.")
                    new_refs.append(ref)
                    continue
                fp = self._save_snapshot(ref.act_id, ref.article, act.edition, text)
                if ref.checked_fingerprint is None:
                    # Первичная привязка: принимаем текущий текст, только если закон не менялся
                    # после даты проверки карточки.
                    if act.edition and card.verified_at and act.edition <= card.verified_at:
                        new_refs.append(
                            ref.model_copy(update={"checked_fingerprint": fp, "checked_edition": act.edition})
                        )
                        changed_refs = True
                        continue
                    state = "changed" if state == "ok" else state
                    notes.append(
                        f"{ref_label(ref.act_id, ref.article)}: изменения от {act.edition} новее даты проверки карточки."
                    )
                elif ref.checked_fingerprint != fp:
                    state = "changed" if state == "ok" else state
                    notes.append(
                        f"{ref_label(ref.act_id, ref.article)}: текст изменился "
                        f"(проверяли редакцию {ref.checked_edition or '—'}, действует {act.edition or '—'})."
                    )
                elif ref.checked_edition != act.edition:
                    # Закон менялся, но наша статья — нет: просто обновляем отметку редакции.
                    new_refs.append(ref.model_copy(update={"checked_edition": act.edition}))
                    changed_refs = True
                    continue
                new_refs.append(ref)

            note = " ".join(notes) or None
            if state != card.legal_state or note != card.legal_note or changed_refs:
                self._store.set_legal_state(card.id, state, note, new_refs)
                if state != "ok" and card.legal_state == "ok":
                    held.append({"id": card.id, "state": state, "note": note})
                elif state == "ok" and card.legal_state != "ok":
                    released.append(card.id)
                elif changed_refs:
                    baselined.append(card.id)

        summary = {
            "acts_checked": {k: v.edition for k, v in parsed.items()},
            "errors": errors,
            "held": held,
            "released": released,
            "refs_updated": baselined,
        }
        with self._engine.begin() as conn:
            conn.execute(
                insert(db.legal_sync_runs).values(at=datetime.now(timezone.utc), ok=not errors, summary=summary)
            )
        return summary

    def scheduled_sync(self, interval_hours: float) -> Optional[dict]:
        """Плановая сверка: одна на все копии приложения. None — её сделал или делает кто-то другой."""
        with self._engine.connect() as conn:
            postgres = conn.dialect.name == "postgresql"
            if postgres and not conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _SYNC_LOCK}).scalar():
                return None
            try:
                last = conn.execute(
                    select(db.legal_sync_runs.c.at).order_by(desc(db.legal_sync_runs.c.id)).limit(1)
                ).scalar()
                if last is not None:
                    if last.tzinfo is None:
                        last = last.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc) - last < timedelta(hours=interval_hours / 2):
                        return None
                conn.commit()
                return self.sync()
            finally:
                if postgres:
                    conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _SYNC_LOCK})
                    conn.commit()

    def last_runs(self, limit: int = 5) -> list[dict]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(db.legal_sync_runs).order_by(desc(db.legal_sync_runs.c.id)).limit(limit)
            ).mappings().all()
        return [{"at": r["at"].isoformat(), "ok": r["ok"], "summary": r["summary"]} for r in rows]

    def last_success_at(self) -> Optional[datetime]:
        with self._engine.connect() as conn:
            row = conn.execute(
                select(db.legal_sync_runs.c.at)
                .where(db.legal_sync_runs.c.ok.is_(True))
                .order_by(desc(db.legal_sync_runs.c.id))
                .limit(1)
            ).first()
        if not row:
            return None
        at = row[0]
        return at if at.tzinfo else at.replace(tzinfo=timezone.utc)

    def card_diff(self, card) -> list[dict]:
        """Что именно изменилось в статьях, на которые ссылается карточка."""
        out = []
        for ref in card.legal_refs:
            current = self._last_snapshot(ref.act_id, ref.article)
            if not current:
                continue
            item = {
                "act_id": ref.act_id,
                "act_title": ACTS[ref.act_id].title if ref.act_id in ACTS else ref.act_id,
                "article": ref.article,
                "url": ACTS[ref.act_id].url if ref.act_id in ACTS else None,
                "checked_edition": ref.checked_edition,
                "current_edition": current["edition"],
                "changed": ref.checked_fingerprint != current["fingerprint"],
                "diff": [],
            }
            if item["changed"] and ref.checked_fingerprint:
                old = self._last_snapshot(ref.act_id, ref.article, ref.checked_fingerprint)
                if old:
                    item["diff"] = short_diff(old["text"], current["text"])
            out.append(item)
        return out

    def acknowledge(self, card_id: str, editor: str, expected_version: Optional[int] = None,
                    actor: str = "editor"):
        """Редактор подтвердил, что карточка соответствует действующей редакции."""
        card = self._store.get(card_id)
        if not card:
            raise KeyError(f"Карточка '{card_id}' не найдена.")
        new_refs = []
        for ref in card.legal_refs:
            current = self._last_snapshot(ref.act_id, ref.article)
            if not current:
                raise ValueError(
                    f"Нет загруженного текста статьи {ref.article} закона {ref.act_id}: сначала запустите сверку."
                )
            new_refs.append(
                ref.model_copy(
                    update={"checked_fingerprint": current["fingerprint"], "checked_edition": current["edition"]}
                )
            )
        return self._store.confirm_legal(card_id, new_refs, editor, expected_version, actor)
