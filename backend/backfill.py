#!/usr/bin/env python3
"""Historical backfill: three years of asset-protection incidents.

    python backend/backfill.py discover
    python backend/backfill.py fetch
    python backend/backfill.py extract --max-calls 200
    python backend/backfill.py post

``--topic cyber`` runs the same four stages through the cybercrime gate
instead, from 2018, into its own state directory (``.backfill-cyber``) so the
research corpus for ``research/cybercrime-paper/PLAN.md`` never mixes with the
asset backfill:

    python backend/backfill.py --topic cyber discover
    python backend/backfill.py --topic cyber fetch --limit 1000
    python backend/backfill.py --topic cyber extract --max-calls 200

For the cyber topic ``extract`` codes every gated article against the study
codebook (``app/research/cyber_codebook.py``) into ``coded.jsonl`` instead of
producing dashboard incidents, and three more stages support the validation:

    python backend/backfill.py --topic cyber export --sample 400
    python backend/backfill.py --topic cyber score --coder-a a.csv --coder-b b.csv
    python backend/backfill.py --topic cyber codebook

and two for the results:

    python backend/backfill.py --topic cyber cirt       # CERT advisories, RQ3
    python backend/backfill.py --topic cyber analyse    # tables + figures

Why three separate stages with checkpoints
------------------------------------------
This job cannot run to completion in one sitting and pretending otherwise
would waste days of work on the first interruption:

* Wayback returns 504 freely under load.
* The free Gemini tier runs out partway through, every time.
* Discovery over six outlets takes tens of minutes before a single article
  is fetched.

So each stage writes a JSONL file and records what it has already done.
Re-running a stage resumes rather than restarting, and the expensive stage
(``extract``) takes a hard ceiling on model calls so a day's quota can be
spent deliberately instead of being burned by a runaway loop.

The narrowing
-------------
This deliberately collects far less than the live pipeline. Only incidents
that threaten a commercial or industrial asset survive the gate - premises,
goods in transit, cash, staff, the ability to operate. That is the trade the
backfill exists to make: give up breadth of subject to buy depth in time,
because a three-year series on a narrow question is worth more for risk work
than three months on a broad one.
"""

from __future__ import annotations

import argparse
import bisect
import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402

from app.parsers.asset_lexicon import (  # noqa: E402
    is_asset_relevant,
    slug_is_candidate,
)
from app.parsers.cyber_lexicon import (  # noqa: E402
    is_cyber_relevant,
    slug_is_cyber_candidate,
)
from app.parsers.llm_extractor import (  # noqa: E402
    BST,
    ExtractedIncident,
    extract_crime_entities_async,
)
from app.scrapers.archive_harvester import (  # noqa: E402
    ARCHIVE_SOURCES,
    CDX_TIMEOUT,
    SNAPSHOT_TIMEOUT,
    USER_AGENT,
    ArchiveSource,
    discover,
    fetch_snapshot,
)

logger = logging.getLogger("backfill")


@dataclass(frozen=True)
class Topic:
    """What one backfill collects: its gates, window and checkpoint files."""

    name: str
    state_dir_name: str
    #: Applied to headline + lede after fetching.
    gate: Callable[[str], bool]
    #: Applied to the URL slug before fetching.
    slug_filter: Callable[..., bool]
    default_from: str
    #: Split discovery into one CDX window per calendar year. CDX pages are
    #: capped per prefix, so an eight-year window would only ever see its
    #: oldest captures.
    split_years: bool = False
    #: Sections this topic needs beyond each outlet's defaults, by outlet.
    extra_prefixes: Dict[str, Tuple[str, ...]] = field(default_factory=dict)


TOPICS: Dict[str, Topic] = {
    "asset": Topic(
        name="asset",
        state_dir_name=".backfill",
        gate=is_asset_relevant,
        slug_filter=slug_is_candidate,
        default_from="20230101",
    ),
    "cyber": Topic(
        name="cyber",
        state_dir_name=".backfill-cyber",
        gate=is_cyber_relevant,
        slug_filter=slug_is_cyber_candidate,
        default_from="20180101",
        split_years=True,
        # Technology desks carry hacking and data-breach stories that never
        # reach the crime pages. Not yet measured against CDX like the
        # defaults in archive_harvester; a prefix an outlet does not use
        # simply returns no rows.
        extra_prefixes={
            "The Daily Star": ("tech-startup/*",),
            "The Business Standard": ("tech/*",),
            "Dhaka Tribune": ("technology/*",),
            "Dhaka Post": ("tech/*",),
            "Risingbd": ("technology/*",),
            "Jagonews24": ("technology/*",),
        },
    ),
}

STATE_DIR = Path(__file__).resolve().parent / ".backfill"
CANDIDATES_PATH = STATE_DIR / "candidates.jsonl"
ARTICLES_PATH = STATE_DIR / "articles.jsonl"
INCIDENTS_PATH = STATE_DIR / "incidents.jsonl"
POSTED_PATH = STATE_DIR / "posted.txt"
CODED_PATH = STATE_DIR / "coded.jsonl"
CIRT_PATH = STATE_DIR / "cirt.jsonl"
TOPIC = TOPICS["asset"]

REPO_ROOT = Path(__file__).resolve().parent.parent
CODEBOOK_PATH = REPO_ROOT / "research" / "cybercrime-paper" / "CODEBOOK.md"


def _use_topic(name: str) -> None:
    """Point every stage at one topic's gates and checkpoint files."""
    global STATE_DIR, CANDIDATES_PATH, ARTICLES_PATH, INCIDENTS_PATH
    global POSTED_PATH, CODED_PATH, CIRT_PATH, TOPIC
    TOPIC = TOPICS[name]
    STATE_DIR = Path(__file__).resolve().parent / TOPIC.state_dir_name
    CANDIDATES_PATH = STATE_DIR / "candidates.jsonl"
    ARTICLES_PATH = STATE_DIR / "articles.jsonl"
    INCIDENTS_PATH = STATE_DIR / "incidents.jsonl"
    POSTED_PATH = STATE_DIR / "posted.txt"
    CODED_PATH = STATE_DIR / "coded.jsonl"
    CIRT_PATH = STATE_DIR / "cirt.jsonl"


def _year_windows(from_date: str, to_date: str) -> List[Tuple[str, str]]:
    """[from, to] as one (YYYYMMDD, YYYYMMDD) window per calendar year."""
    first, last = int(from_date[:4]), int(to_date[:4])
    windows = []
    for year in range(first, last + 1):
        start = from_date if year == first else f"{year}0101"
        end = to_date if year == last else f"{year}1231"
        windows.append((start, end))
    return windows

INGEST_CHUNK_SIZE = 100
POST_TIMEOUT = httpx.Timeout(90.0, connect=20.0)

# Concurrency against the Wayback Machine. Deliberately low: it is a free
# public archive doing us a favour, and it 504s when pushed.
SNAPSHOT_CONCURRENCY = 4
#: Articles fetched, gated and saved per step of a fetch run.
FETCH_CHUNK = 250


# ---------------------------------------------------------------------------
# Checkpoint helpers
# ---------------------------------------------------------------------------
def _ensure_state_dir() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def _read_jsonl(path: Path) -> List[Dict[str, object]]:
    if not path.exists():
        return []
    rows: List[Dict[str, object]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                # A partial final line is what an interrupted run leaves
                # behind. Skipping it is correct; the row will be redone.
                continue
    return rows


def _append_jsonl(path: Path, rows: Iterable[Dict[str, object]]) -> int:
    _ensure_state_dir()
    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1
    return written


def _seen_urls(path: Path, key: str = "url") -> Set[str]:
    return {str(row.get(key, "")) for row in _read_jsonl(path)}


def _select_sources(names: Optional[str]) -> List[ArchiveSource]:
    if not names:
        return ARCHIVE_SOURCES
    wanted = {n.strip().lower() for n in names.split(",")}
    chosen = [
        source
        for source in ARCHIVE_SOURCES
        if source.outlet.lower() in wanted or source.host.lower() in wanted
    ]
    if not chosen:
        raise SystemExit(f"No outlet matched {names!r}")
    return chosen


# ---------------------------------------------------------------------------
# Stage 1: discover
# ---------------------------------------------------------------------------
async def stage_discover(args: argparse.Namespace) -> int:
    sources = _select_sources(args.outlets)
    already = _seen_urls(CANDIDATES_PATH)
    logger.info("%d candidates already recorded", len(already))

    total_new = 0
    async with httpx.AsyncClient(
        timeout=CDX_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        windows = (
            _year_windows(args.from_date, args.to_date)
            if TOPIC.split_years
            else [(args.from_date, args.to_date)]
        )
        for source in sources:
            found = []
            for from_date, to_date in windows:
                found.extend(
                    await discover(
                        client,
                        source,
                        from_date=from_date,
                        to_date=to_date,
                        page_size=args.page_size,
                        max_pages=args.max_pages,
                        slug_filter=TOPIC.slug_filter,
                        extra_prefixes=TOPIC.extra_prefixes.get(source.outlet, ()),
                    )
                )
            # Year windows overlap on recrawled pages; keep the first capture.
            unique: Dict[str, Dict[str, str]] = {}
            for item in found:
                unique.setdefault(item["url"], item)
            fresh = [
                {
                    "url": item["url"],
                    "timestamp": item["timestamp"],
                    "outlet": source.outlet,
                }
                for item in unique.values()
                if item["url"] not in already
            ]
            for item in fresh:
                already.add(str(item["url"]))
            written = _append_jsonl(CANDIDATES_PATH, fresh)
            total_new += written
            logger.info("[%s] +%d new candidates", source.outlet, written)

    logger.info("discover complete: %d new candidates", total_new)
    return 0


# ---------------------------------------------------------------------------
# Stage 2: fetch + gate
# ---------------------------------------------------------------------------
async def stage_fetch(args: argparse.Namespace) -> int:
    candidates = _read_jsonl(CANDIDATES_PATH)
    if not candidates:
        logger.error("No candidates. Run 'discover' first.")
        return 1

    rejected_rows = _read_jsonl(STATE_DIR / "fetch_rejected.jsonl")
    if args.retry_failed:
        # Keep only verdicts that will not change: off-topic or out of window.
        # Download and parse failures go back in the queue.
        # Judge each URL by its LATEST verdict: an article that failed once and
        # was later fetched and found off-topic must not be downloaded again.
        latest = {str(r.get("url")): str(r.get("reason", "")) for r in rejected_rows}
        retryable = {
            url
            for url, reason in latest.items()
            if reason.startswith(("unretrievable", "unparseable"))
        }
        logger.info("%d failed downloads returned to the queue", len(retryable))
    else:
        retryable = set()
    done = _seen_urls(ARTICLES_PATH) | (
        {str(r.get("url")) for r in rejected_rows} - retryable
    )
    by_outlet = {source.outlet: source for source in ARCHIVE_SOURCES}

    pending = [c for c in candidates if c["url"] not in done]
    if args.outlets:
        wanted = {s.outlet for s in _select_sources(args.outlets)}
        pending = [c for c in pending if c["outlet"] in wanted]
    pending = pending[: args.limit]

    logger.info(
        "%d candidates pending, fetching %d", len(candidates) - len(done), len(pending)
    )
    if not pending:
        return 0

    floor = datetime.strptime(args.from_date, "%Y%m%d").replace(tzinfo=timezone.utc)
    ceiling = datetime.now(timezone.utc)
    dater = _IdDater(_read_jsonl(ARTICLES_PATH) + _read_jsonl(STATE_DIR / ANCHORS_FILE))

    kept_total = 0
    reasons: Dict[str, int] = {}

    async with httpx.AsyncClient(
        timeout=SNAPSHOT_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        semaphore = asyncio.Semaphore(args.concurrency)
        # Saved chunk by chunk: a multi-hour run that is interrupted keeps
        # everything up to its last completed chunk instead of nothing.
        for start in range(0, len(pending), FETCH_CHUNK):
            chunk = pending[start : start + FETCH_CHUNK]
            results = await asyncio.gather(
                *(
                    fetch_snapshot(client, item, by_outlet[str(item["outlet"])], semaphore)
                    for item in chunk
                ),
                return_exceptions=True,
            )
            kept, rejected = _gate_fetched(chunk, results, floor, ceiling, dater)
            _append_jsonl(ARTICLES_PATH, kept)
            _append_jsonl(STATE_DIR / "fetch_rejected.jsonl", rejected)
            # Every dated page is an anchor for id dating, including the
            # off-topic ones that are otherwise discarded.
            _append_jsonl(STATE_DIR / ANCHORS_FILE, dater.pop_new())

            kept_total += len(kept)
            # Group by kind, not by the individual date - otherwise every
            # rejected publication date becomes its own bucket.
            for row in rejected:
                text = str(row["reason"])
                if text.startswith("published "):
                    kind = "published outside window"
                elif text.startswith("unretrievable"):
                    kind = "unretrievable"
                else:
                    kind = text
                reasons[kind] = reasons.get(kind, 0) + 1
            logger.info(
                "  %d/%d fetched, %d kept so far",
                min(start + FETCH_CHUNK, len(pending)), len(pending), kept_total,
            )

    logger.info(
        "fetch complete: %d kept, %d rejected %s",
        kept_total, sum(reasons.values()), reasons,
    )
    return 0


#: Dated (outlet, url) pairs seen during fetch, kept for id-based dating.
ANCHORS_FILE = "dated_ids.jsonl"


class _IdDater:
    """Publication dates for undated pages of outlets that number articles in
    publication order, interpolated between the nearest dated articles.

    Used only when a page's own metadata has no date. Never extrapolates, and
    refuses when the bracketing dated articles are more than
    ``MAX_GAP_DAYS`` apart, so the estimate is at worst a few weeks off and
    usually within a day. Records dated this way carry
    ``date_source = "id_interpolated"`` so the analysis can drop them.
    """

    MAX_GAP_DAYS = 60

    def __init__(self, articles: List[Dict[str, object]]) -> None:
        from app.scrapers.archive_harvester import article_id

        self._article_id = article_id
        self._anchors: Dict[str, List["tuple[int, datetime]"]] = {}
        #: Anchors learnt this run, for the caller to persist (ANCHORS_PATH).
        self.new: List[Dict[str, object]] = []
        for row in articles:
            if row.get("date_source", "page") != "page":
                continue
            self.add(str(row["outlet"]), str(row["url"]),
                     datetime.fromisoformat(str(row["published"])), record=False)

    def add(self, outlet: str, url: str, published: datetime, record: bool = True) -> None:
        number = self._article_id(url)
        if number is None:
            return
        anchors = self._anchors.setdefault(outlet, [])
        bisect.insort(anchors, (number, published))
        if record:
            self.new.append({"outlet": outlet, "url": url, "published": published.isoformat()})

    def pop_new(self) -> List[Dict[str, object]]:
        rows, self.new = self.new, []
        return rows

    def estimate(self, outlet: str, url: str) -> Optional[datetime]:
        number = self._article_id(url)
        anchors = self._anchors.get(outlet, [])
        if number is None or len(anchors) < 2:
            return None
        index = bisect.bisect_left(anchors, (number, datetime.min.replace(tzinfo=timezone.utc)))
        if index == 0 or index >= len(anchors):
            return None
        (low_id, low_date), (high_id, high_date) = anchors[index - 1], anchors[index]
        if high_date < low_date or (high_date - low_date).days > self.MAX_GAP_DAYS:
            return None
        if high_id == low_id:
            return low_date
        share = (number - low_id) / (high_id - low_id)
        return low_date + (high_date - low_date) * share


def _gate_fetched(
    chunk: List[Dict[str, object]],
    results: List[object],
    floor: datetime,
    ceiling: datetime,
    dater: Optional[_IdDater] = None,
) -> "tuple[List[Dict[str, object]], List[Dict[str, object]]]":
    kept: List[Dict[str, object]] = []
    rejected: List[Dict[str, object]] = []
    for item, result in zip(chunk, results):
        url = str(item["url"])
        if isinstance(result, BaseException) or result is None:
            rejected.append({"url": url, "reason": "unretrievable: exception"})
            continue
        date_source = "page"
        if "error" in result and "partial" in result and dater is not None:
            partial = result["partial"]
            assert isinstance(partial, dict)
            estimated = dater.estimate(str(partial["outlet"]), url)
            if estimated is not None:
                result = {**partial, "published": estimated}
                date_source = "id_interpolated"
        if "error" in result:
            rejected.append({"url": url, "reason": str(result["error"])})
            continue

        published = result["published"]
        assert isinstance(published, datetime)
        if dater is not None and date_source == "page":
            dater.add(str(result["outlet"]), url, published)

        # The capture date is not the publication date. Sampled captures from
        # inside the requested window returned articles from 2007-2009, two of
        # which passed the asset gate - this check is the only thing that
        # stops them being ingested as recent incidents.
        if not (floor <= published <= ceiling):
            rejected.append(
                {"url": url, "reason": f"published {published.date()} outside window"}
            )
            continue

        # Title plus a short lede, not a slab of body. Measured on the first
        # 33 gated articles: 1500 characters of body kept 33/33 because the
        # extracted text still carries navigation and related-link furniture
        # ("bank", "market", "business"), which passes the asset half of the
        # gate on its own. The headline and opening sentences are what the
        # article is actually about.
        blob = f"{result['title']} {str(result['body'])[:250]}"
        if not TOPIC.gate(blob):
            rejected.append({"url": url, "reason": f"not {TOPIC.name}-relevant"})
            continue

        kept.append(
            {
                "url": url,
                "outlet": result["outlet"],
                "title": result["title"],
                "body": str(result["body"])[:6000],
                "published": published.isoformat(),
                "date_source": date_source,
            }
        )
    return kept, rejected


# ---------------------------------------------------------------------------
# Stage 3: extract (the expensive one)
# ---------------------------------------------------------------------------
async def stage_extract(args: argparse.Namespace) -> int:
    if TOPIC.name == "cyber":
        return await stage_code(args)
    articles = _read_jsonl(ARTICLES_PATH)
    if not articles:
        logger.error("No gated articles. Run 'fetch' first.")
        return 1

    done = _seen_urls(INCIDENTS_PATH, key="source_url") | _seen_urls(
        STATE_DIR / "extract_failed.jsonl"
    )
    pending = [a for a in articles if a["url"] not in done][: args.max_calls]

    logger.info(
        "%d articles gated, %d already extracted, attempting %d "
        "(ceiling %d model calls)",
        len(articles),
        len(done),
        len(pending),
        args.max_calls,
    )
    if not pending:
        logger.info("nothing left to extract")
        return 0

    produced: List[Dict[str, object]] = []
    failed: List[Dict[str, object]] = []
    quota_exhausted = False

    for index, article in enumerate(pending, start=1):
        published = datetime.fromisoformat(str(article["published"]))
        composed = f"{article['title']}\n\n{article['body']}"

        try:
            incident = await extract_crime_entities_async(
                composed,
                "news_portal",
                source_url=str(article["url"]),
                published_at=published,
            )
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            failed.append({"url": article["url"], "reason": message[:200]})
            # A quota error will repeat for every remaining article. Stopping
            # preserves them for the next run instead of burning the whole
            # backlog into the failed file.
            if "429" in message or "quota" in message.lower():
                logger.warning("quota exhausted after %d calls; stopping", index)
                quota_exhausted = True
                break
            continue

        if incident is None:
            failed.append({"url": article["url"], "reason": "not a crime report"})
            continue

        incident.source_handle = article["outlet"]
        payload = incident.to_ingest_payload()
        # Stage rather than publish. Three years of machine-extracted history
        # through a wide gate is not material to put in front of readers
        # unseen - see db_migrations/005_review_queue.sql.
        payload["collection_mode"] = "backfill"
        produced.append(payload)

        if index % 25 == 0:
            logger.info("  %d/%d processed", index, len(pending))

    _append_jsonl(INCIDENTS_PATH, produced)
    _append_jsonl(STATE_DIR / "extract_failed.jsonl", failed)

    logger.info(
        "extract complete: %d incidents, %d failed%s",
        len(produced),
        len(failed),
        " (stopped on quota)" if quota_exhausted else "",
    )
    return 0


# ---------------------------------------------------------------------------
# Stage 3 (cyber): code against the study codebook
# ---------------------------------------------------------------------------
#: Consecutive failed calls before stopping. A quota or key problem repeats
#: for every article; stopping keeps them pending for the next run.
MAX_CONSECUTIVE_CALL_FAILURES = 3


async def stage_code(args: argparse.Namespace) -> int:
    from app.research.cyber_extractor import ModelUnavailable, code_article_async

    articles = _read_jsonl(ARTICLES_PATH)
    if not articles:
        logger.error("No gated articles. Run 'fetch' first.")
        return 1

    failed_path = STATE_DIR / "coding_failed.jsonl"
    done = _seen_urls(CODED_PATH) | _seen_urls(failed_path)
    pending = [a for a in articles if a["url"] not in done][: args.max_calls]
    language = {source.outlet: source.language for source in ARCHIVE_SOURCES}

    logger.info(
        "%d articles gated, %d already coded, attempting %d (ceiling %d calls)",
        len(articles), len(done), len(pending), args.max_calls,
    )

    coded = failed = consecutive = 0
    for index, article in enumerate(pending, start=1):
        published = datetime.fromisoformat(str(article["published"]))
        try:
            record = await code_article_async(
                str(article["title"]), str(article["body"]), published
            )
        except ModelUnavailable as exc:
            if exc.reached_model:
                # The model answered but not usably: a property of this
                # article. Recorded so it is not retried forever.
                _append_jsonl(failed_path, [{"url": article["url"], "reason": str(exc)}])
                failed += 1
                consecutive = 0
                continue
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_CALL_FAILURES:
                logger.warning(
                    "%d calls in a row failed (%s); stopping with the rest still "
                    "pending. Check GEMINI_API_KEY, GEMINI_MODEL and the quota.",
                    consecutive, exc,
                )
                break
            continue

        consecutive = 0
        # Written per article, not at the end: a run that dies on quota keeps
        # everything it was charged for.
        _append_jsonl(
            CODED_PATH,
            [
                {
                    "url": article["url"],
                    "outlet": article["outlet"],
                    "language": language.get(str(article["outlet"]), "unknown"),
                    "published": article["published"],
                    "date_source": article.get("date_source", "page"),
                    "title": article["title"],
                    "body": article["body"],
                    **record,
                }
            ],
        )
        coded += 1
        if index % 25 == 0:
            logger.info("  %d/%d processed", index, len(pending))

    logger.info("coding complete: %d coded, %d unusable responses", coded, failed)
    return 0


# ---------------------------------------------------------------------------
# Validation stages (cyber)
# ---------------------------------------------------------------------------
def stage_export(args: argparse.Namespace) -> int:
    from app.research.cyber_validation import draw_sample, write_sheets

    records = _read_jsonl(CODED_PATH)
    if not records:
        logger.error("No coded articles. Run 'extract' first.")
        return 1
    sample = draw_sample(
        records, args.sample, min_per_language=args.min_per_language, seed=args.seed
    )
    sheet = STATE_DIR / "coding_sheet.csv"
    key = STATE_DIR / "model_key.csv"
    write_sheets(sample, sheet, key)
    from app.research.cyber_workbook import write_workbook
    write_workbook(sample, STATE_DIR / "coding_workbook.xlsx")  # same items, with drop-downs

    counts: Dict[str, int] = {}
    for record in sample:
        counts[str(record.get("language"))] = counts.get(str(record.get("language")), 0) + 1
    logger.info("wrote %d items %s", len(sample), counts)
    logger.info("give each coder their own copy of %s (or the Excel version, coding_workbook.xlsx)", sheet)
    logger.info("keep %s away from the coders until scoring", key)
    return 0


def stage_score(args: argparse.Namespace) -> int:
    from app.research.cyber_validation import read_coding, score, write_disagreements

    if not args.coder_a:
        logger.error("--coder-a is required.")
        return 1
    model, languages = read_coding(STATE_DIR / "model_key.csv")
    _, sheet_languages = read_coding(STATE_DIR / "coding_sheet.csv")
    languages.update(sheet_languages)
    coder_a, _ = read_coding(Path(args.coder_a))
    coder_b = read_coding(Path(args.coder_b))[0] if args.coder_b else None
    gold = read_coding(Path(args.gold))[0] if args.gold else None

    report, disagreements = score(coder_a, coder_b, model, languages, gold=gold)
    report_path = STATE_DIR / "validation_report.md"
    report_path.write_text(report, encoding="utf-8")
    print(report)
    if disagreements:
        path = STATE_DIR / "disagreements.csv"
        write_disagreements(disagreements, path)
        logger.info("%d coder disagreements written to %s", len(disagreements), path)
    logger.info("report written to %s", report_path)
    return 0


async def stage_cirt(args: argparse.Namespace) -> int:
    """Collect and code the full BGD e-GOV CIRT advisory archive."""
    from app.research.cyber_extractor import ModelUnavailable, code_advisory_async
    from app.scrapers.cirt_scraper import USER_AGENT as CIRT_AGENT
    from app.scrapers.cirt_scraper import REQUEST_TIMEOUT, _fetch_detail, discover_history

    done = _seen_urls(CIRT_PATH)
    async with httpx.AsyncClient(
        headers={"User-Agent": CIRT_AGENT, "Accept-Language": "en,bn;q=0.9"},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    ) as client:
        urls = [u for u in await discover_history(client) if u not in done]
        urls = urls[: args.max_calls]
        semaphore = asyncio.Semaphore(4)
        details = await asyncio.gather(
            *(_fetch_detail(client, url, semaphore) for url in urls),
            return_exceptions=True,
        )

    logger.info("%d advisories already coded, %d to code", len(done), len(urls))
    coded = consecutive = 0
    for detail in details:
        if isinstance(detail, BaseException) or detail is None:
            continue
        try:
            record = await code_advisory_async(str(detail["title"]), str(detail["body"]))
        except ModelUnavailable as exc:
            if exc.reached_model:
                continue
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_CALL_FAILURES:
                logger.warning("model calls failing (%s); stopping, rerun later", exc)
                break
            continue
        consecutive = 0
        published = detail.get("published")
        _append_jsonl(
            CIRT_PATH,
            [
                {
                    "url": detail["url"],
                    "title": detail["title"],
                    "published": published.isoformat()
                    if isinstance(published, datetime)
                    else "",
                    **record,
                }
            ],
        )
        coded += 1

    logger.info("CIRT: %d advisories coded this run", coded)
    return 0


def stage_analyse(args: argparse.Namespace) -> int:
    from app.research.cyber_analysis import analyse

    coded = _read_jsonl(CODED_PATH)
    if not coded:
        logger.error("No coded articles. Run 'extract' first.")
        return 1
    advisories = _read_jsonl(CIRT_PATH)
    if not advisories:
        logger.warning("No CIRT advisories yet; the RQ3 table is skipped. Run 'cirt'.")
    out = STATE_DIR / "analysis"
    analyse(coded, advisories, out)
    logger.info("results written to %s", out / "results.md")
    return 0


async def stage_probe(args: argparse.Namespace) -> int:
    """Show why downloads fail, a few articles per outlet, so selectors can
    be fixed from evidence rather than guessed."""
    from app.scrapers.archive_harvester import (
        SNAPSHOT_URL,
        extract_script_body,
        extract_body,
        extract_published,
        extract_title,
    )

    from app.scrapers.archive_harvester import article_id

    # Latest verdict per URL; parse failures first (download failures are
    # usually the archive throttling, not a page-shape problem), and only
    # pages with an article id, so section index pages are not sampled.
    latest = {
        str(r.get("url")): str(r.get("reason", ""))
        for r in _read_jsonl(STATE_DIR / "fetch_rejected.jsonl")
    }
    by_outlet: Dict[str, List[Dict[str, object]]] = {}
    for candidate in _read_jsonl(CANDIDATES_PATH):
        reason = latest.get(str(candidate["url"]), "")
        if reason.startswith(("unretrievable", "unparseable")):
            by_outlet.setdefault(str(candidate["outlet"]), []).append(
                {**candidate, "_reason": reason}
            )
    for outlet, items in by_outlet.items():
        with_id = [i for i in items if article_id(str(i["url"])) is not None] or items
        with_id.sort(key=lambda i: not str(i["_reason"]).startswith("unparseable"))
        parse_fail = [i for i in with_id if str(i["_reason"]).startswith("unparseable")] or with_id
        step = max(1, len(parse_fail) // max(1, args.probe_count))
        by_outlet[outlet] = parse_fail[::step]

    sources = {source.outlet: source for source in ARCHIVE_SOURCES}
    dater = _IdDater(_read_jsonl(ARTICLES_PATH) + _read_jsonl(STATE_DIR / ANCHORS_FILE))
    if args.outlets:
        wanted = {s.outlet for s in _select_sources(args.outlets)}
        by_outlet = {k: v for k, v in by_outlet.items() if k in wanted}
    async with httpx.AsyncClient(
        timeout=SNAPSHOT_TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=True
    ) as client:
        for outlet, items in sorted(by_outlet.items()):
            print(f"\n=== {outlet}: sampled {min(len(items), args.probe_count)} failed pages ===")
            for item in items[: args.probe_count]:
                url = SNAPSHOT_URL.format(timestamp=item["timestamp"], url=item["url"])
                print(f"- {item['url']}  [{item['_reason']}]")
                try:
                    response = await client.get(url)
                except httpx.HTTPError as exc:
                    print(f"    network error: {type(exc).__name__}")
                    continue
                print(f"    HTTP {response.status_code}, {len(response.text)} chars")
                if response.status_code != 200:
                    continue
                soup = BeautifulSoup(response.text, "html.parser")
                published = extract_published(soup)
                script_body = extract_script_body(soup)
                next_data = bool(soup.find("script", id="__NEXT_DATA__"))
                next_f = sum("__next_f" in (t.string or "") for t in soup.find_all("script"))
                for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                    tag.decompose()
                title = extract_title(soup)
                body = extract_body(soup, sources[outlet].body_selectors)
                print(f"    title: {title[:70]!r}")
                print(f"    body via selectors: {len(body)} chars: {body[:90]!r}")
                print(f"    body via data script: {len(script_body)} chars: {script_body[:90]!r}"
                      f"  (__NEXT_DATA__={next_data}, __next_f scripts={next_f})")
                print(f"    date: {published}  |  estimated from article id: "
                      f"{dater.estimate(outlet, str(item['url'])) if published is None else '-'}")
                dates = [
                    f"{m.get('property') or m.get('name') or m.get('itemprop')}={str(m.get('content'))[:25]}"
                    for m in soup.find_all("meta")
                    if any(k in str(m.get("property") or m.get("name") or m.get("itemprop") or "").lower()
                           for k in ("date", "time", "publish"))
                ]
                print(f"    date-like meta: {dates[:4]}")
                blocks = sorted(
                    soup.find_all(["div", "article", "section"]),
                    key=lambda t: len(t.find_all("p", recursive=False)),
                    reverse=True,
                )[:3]
                for block in blocks:
                    print(
                        f"    text block: <{block.name} class={' '.join(block.get('class') or [])!r} "
                        f"id={block.get('id')!r}> {len(block.find_all('p', recursive=False))} paragraphs"
                    )
                await asyncio.sleep(2)
    return 0


#: Bodies shorter than this were captured from client-rendered pages before
#: the data-script reader existed: a strip of related headlines, not the article.
THIN_BODY_CHARS = 400


async def stage_repair(args: argparse.Namespace) -> int:
    """Re-fetch gated articles whose stored body is a thin headline strip.

    For each such article: download the snapshot again with the current
    reader; if the new body is substantially longer, replace it, then re-apply
    the relevance gate to the new text. Articles that still pass are queued
    for re-coding (their old coded record is removed); articles that no longer
    pass are moved to fetch_rejected (they passed only on sidebar headlines).
    Backups of articles.jsonl and coded.jsonl are written first.
    --dry-run reports what would change without writing anything.
    """
    import shutil

    articles = _read_jsonl(ARTICLES_PATH)
    thin = [a for a in articles if len(str(a.get("body", ""))) < THIN_BODY_CHARS]
    if args.outlets:
        wanted = {s.outlet for s in _select_sources(args.outlets)}
        thin = [a for a in thin if a["outlet"] in wanted]
    stamps = {str(c["url"]): c for c in _read_jsonl(CANDIDATES_PATH)}
    by_outlet = {source.outlet: source for source in ARCHIVE_SOURCES}
    logger.info("%d of %d gated articles have a body under %d characters",
                len(thin), len(articles), THIN_BODY_CHARS)
    if not thin:
        return 0

    replaced: Dict[str, Dict[str, object]] = {}
    dropped: Dict[str, str] = {}
    unchanged = 0
    async with httpx.AsyncClient(timeout=SNAPSHOT_TIMEOUT, headers={"User-Agent": USER_AGENT},
                                 follow_redirects=True) as client:
        semaphore = asyncio.Semaphore(args.concurrency)
        for a in thin:
            cand = stamps.get(str(a["url"]))
            source = by_outlet.get(str(a["outlet"]))
            if not cand or not source:
                unchanged += 1
                continue
            result = await fetch_snapshot(client, cand, source, semaphore)
            body = str((result or {}).get("body") or (result or {}).get("partial", {}).get("body") or "")
            if len(body) < max(THIN_BODY_CHARS, 1.5 * len(str(a.get("body", "")))):
                unchanged += 1
                continue
            title = str((result or {}).get("title") or (result or {}).get("partial", {}).get("title") or a["title"])
            if TOPIC.gate(f"{title} {body[:250]}"):
                replaced[str(a["url"])] = {**a, "title": title, "body": body[:6000]}
            else:
                dropped[str(a["url"])] = f"not {TOPIC.name}-relevant (after re-fetch of thin body)"
    logger.info("re-fetched: %d replaced (to re-code), %d dropped (no longer relevant), %d unchanged",
                len(replaced), len(dropped), unchanged)
    if args.dry_run or not (replaced or dropped):
        return 0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    for path in (ARTICLES_PATH, CODED_PATH):
        if path.exists():
            shutil.copy2(path, path.with_name(f"{path.name}.bak-{stamp}"))
    new_articles = [replaced.get(str(a["url"]), a) for a in articles if str(a["url"]) not in dropped]
    with ARTICLES_PATH.open("w", encoding="utf-8") as fh:
        for row in new_articles:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    touched = set(replaced) | set(dropped)
    coded = _read_jsonl(CODED_PATH)
    with CODED_PATH.open("w", encoding="utf-8") as fh:
        for row in coded:
            if str(row.get("url")) not in touched:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    _append_jsonl(STATE_DIR / "fetch_rejected.jsonl", [{"url": u, "reason": r} for u, r in dropped.items()])
    _append_jsonl(STATE_DIR / "repair_log.jsonl",
                  [{"url": u, "action": "replaced", "at": stamp} for u in replaced]
                  + [{"url": u, "action": "dropped", "at": stamp} for u in dropped])
    logger.info("backups written (*.bak-%s); run 'extract' to re-code the %d replaced articles",
                stamp, len(replaced))
    return 0


def stage_codebook() -> int:
    from app.research.cyber_codebook import codebook_markdown

    CODEBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    CODEBOOK_PATH.write_text(codebook_markdown(), encoding="utf-8")
    logger.info("wrote %s", CODEBOOK_PATH)
    return 0


# ---------------------------------------------------------------------------
# Stage 4: post
# ---------------------------------------------------------------------------
async def stage_post(args: argparse.Namespace) -> int:
    if TOPIC.name == "cyber":
        logger.error(
            "The cyber topic is a research corpus and is not posted to the "
            "dashboard. Use 'export' and 'score'."
        )
        return 1
    incidents = _read_jsonl(INCIDENTS_PATH)
    if not incidents:
        logger.error("No extracted incidents. Run 'extract' first.")
        return 1

    posted: Set[str] = set()
    if POSTED_PATH.exists():
        posted = {
            line.strip() for line in POSTED_PATH.read_text(encoding="utf-8").splitlines()
        }

    pending = [i for i in incidents if str(i.get("source_url")) not in posted]
    logger.info("%d incidents, %d already posted, %d pending",
                len(incidents), len(posted), len(pending))

    if args.dry_run:
        print(json.dumps(pending[:5], indent=2, ensure_ascii=False))
        logger.info("dry run: nothing posted (showing first 5 of %d)", len(pending))
        return 0

    if not pending:
        return 0

    api_key = args.ingest_key
    if not api_key:
        logger.error("INGEST_API_KEY is not set.")
        return 1

    endpoint = f"{args.backend_url.rstrip('/')}/api/v1/ingest/batch"
    totals = {"inserted": 0, "duplicates_skipped": 0, "received": 0}

    async with httpx.AsyncClient(timeout=POST_TIMEOUT, follow_redirects=True) as client:
        for start in range(0, len(pending), INGEST_CHUNK_SIZE):
            chunk = pending[start : start + INGEST_CHUNK_SIZE]
            response = await client.post(
                endpoint,
                json={"incidents": chunk},
                headers={"X-Ingest-Key": api_key},
            )
            if response.status_code >= 400:
                logger.error("ingest failed %s: %s", response.status_code, response.text[:300])
                return 1

            body = response.json()
            for key in totals:
                totals[key] += int(body.get(key, 0) or 0)

            _ensure_state_dir()
            with POSTED_PATH.open("a", encoding="utf-8") as handle:
                for item in chunk:
                    handle.write(f"{item.get('source_url')}\n")

            logger.info("posted chunk of %d -> %s", len(chunk), body)

    logger.info("post complete: %s", totals)
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Historical backfill from the Wayback Machine."
    )
    parser.add_argument(
        "--topic",
        choices=sorted(TOPICS),
        default="asset",
        help=(
            "Which gate to collect through. 'cyber' is the cybercrime research "
            "corpus, kept in its own state directory."
        ),
    )
    parser.add_argument(
        "stage",
        choices=[
            "discover", "fetch", "extract", "post", "status",
            "export", "score", "codebook", "cirt", "analyse", "probe", "repair",
        ],
    )
    parser.add_argument("--outlets", help="Comma-separated outlet or host filter.")
    parser.add_argument(
        "--from-date", help="YYYYMMDD. Defaults to the topic's start (asset 2023, cyber 2018)."
    )
    parser.add_argument("--to-date", default="20261231", help="YYYYMMDD.")
    parser.add_argument("--page-size", type=int, default=1500)
    parser.add_argument("--max-pages", type=int, default=6)
    parser.add_argument(
        "--limit", type=int, default=400, help="Articles to fetch this run."
    )
    parser.add_argument(
        "--max-calls",
        type=int,
        default=150,
        help=(
            "Hard ceiling on Gemini calls for this run. The free tier is the "
            "binding constraint; this is how a day's quota gets spent "
            "deliberately."
        ),
    )
    parser.add_argument(
        "--backend-url", default=os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
    )
    parser.add_argument("--ingest-key", default=os.getenv("INGEST_API_KEY", ""))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--probe-count", type=int, default=3, help="probe: failed articles to test per outlet."
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="fetch: retry articles that previously failed to download or parse.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=SNAPSHOT_CONCURRENCY,
        help=(
            "Parallel Wayback downloads in fetch. Above ~10 the archive starts "
            "refusing requests, which shows up as more 'unretrievable'."
        ),
    )
    parser.add_argument(
        "--rpm",
        type=float,
        help=(
            "Gemini requests per minute to stay under. Free-tier limits are "
            "per model and per project (check AI Studio > Rate limits). "
            "Defaults to 14 for the cyber topic, else the extractor's own pace."
        ),
    )
    validation = parser.add_argument_group("validation (cyber topic)")
    validation.add_argument("--sample", type=int, default=400, help="Items to export.")
    validation.add_argument(
        "--min-per-language",
        type=int,
        default=100,
        help="Top up each language to at least this many items.",
    )
    validation.add_argument("--seed", type=int, default=2026)
    validation.add_argument("--coder-a", help="Coder A's completed sheet.")
    validation.add_argument("--coder-b", help="Coder B's completed sheet.")
    validation.add_argument("--gold", help="Adjudicated sheet, once disagreements are settled.")
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser


def stage_status() -> int:
    rows = {
        "candidates": len(_read_jsonl(CANDIDATES_PATH)),
        "articles (gated)": len(_read_jsonl(ARTICLES_PATH)),
        "fetch rejected": len(_read_jsonl(STATE_DIR / "fetch_rejected.jsonl")),
        "incidents extracted": len(_read_jsonl(INCIDENTS_PATH)),
        "extract failed": len(_read_jsonl(STATE_DIR / "extract_failed.jsonl")),
        "coded (cyber)": len(_read_jsonl(CODED_PATH)),
        "CIRT advisories (cyber)": len(_read_jsonl(CIRT_PATH)),
        "posted": len(
            POSTED_PATH.read_text(encoding="utf-8").splitlines()
            if POSTED_PATH.exists()
            else []
        ),
    }
    width = max(len(k) for k in rows)
    for key, value in rows.items():
        print(f"  {key:<{width}}  {value}")
    return 0


def main() -> int:
    args = build_parser().parse_args()
    _use_topic(args.topic)
    if not args.from_date:
        args.from_date = TOPIC.default_from
    rpm = args.rpm or (14 if TOPIC.name == "cyber" else None)
    if rpm:
        # Pacing lives in the shared extractor so a research run and a
        # dashboard scrape on the same key respect one limit.
        from app.parsers import llm_extractor

        llm_extractor._MIN_SECONDS_BETWEEN_CALLS = 60.0 / rpm
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.stage == "status":
        return stage_status()
    if args.stage == "probe":
        return asyncio.run(stage_probe(args))
    if args.stage == "repair":
        return asyncio.run(stage_repair(args))
    if args.stage in ("export", "score", "codebook", "cirt", "analyse"):
        if TOPIC.name != "cyber":
            logger.error("'%s' is for the cyber topic: add --topic cyber.", args.stage)
            return 1
        if args.stage == "codebook":
            return stage_codebook()
        if args.stage == "cirt":
            return asyncio.run(stage_cirt(args))
        if args.stage == "analyse":
            return stage_analyse(args)
        return stage_export(args) if args.stage == "export" else stage_score(args)

    runner = {
        "discover": stage_discover,
        "fetch": stage_fetch,
        "extract": stage_extract,
        "post": stage_post,
    }[args.stage]
    return asyncio.run(runner(args))


if __name__ == "__main__":
    raise SystemExit(main())
