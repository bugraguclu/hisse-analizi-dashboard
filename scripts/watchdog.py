#!/usr/bin/env python3
"""Watchdog: checks the running stack from the host and sends an alert when something breaks.

Runs on the server from cron, outside the containers, so it still works when the app, the
worker or Docker itself is down (it also sees the disk and the backups). Standard library
only, Python 3.10+: the host has no virtualenv.

Usage (from cron, every 5 minutes):
    */5 * * * * cd /path/to/repo && python3 scripts/watchdog.py >> ~/backups/watchdog.log 2>&1

    --once            one round of checks, then exit (the default and only mode)
    --dry-run         print every check and the message; send nothing, change nothing
    --test-message    send one test message to every configured channel

Channels, each active only when set in .env (without one, problems are only printed):
    ALERT_WEBHOOK_URL                                  JSON POST with "text" and "content"
    ALERT_NTFY_URL, ALERT_NTFY_TOKEN (optional)        ntfy topic URL
    ALERT_TELEGRAM_BOT_TOKEN, ALERT_TELEGRAM_CHAT_ID
    ALERT_EMAIL_TO                                     comma-separated; uses SMTP_*
Optional:
    ALERT_HEARTBEAT_URL   fetched after every round; an outside monitor watching it notices
                          a dead host. Not fetched when an alert could not be delivered.
    ALERT_IGNORE          comma-separated check keys to skip, wildcards allowed
                          (e.g. "job.macro.*,quality.cross_source.macro"; see --dry-run)

A problem is reported once, again every 24 hours while it lasts, and once more after three good
rounds in a row. A message that could not be delivered is retried on the next round; the log
repeats it once a day. .env is read literally, never executed; channel URLs and tokens are
never printed.
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import json
import os
import re
import shlex
import smtplib
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_market_calendar as control_test  # noqa: E402  (next to this file, not a package)

REPO_ROOT = Path(__file__).resolve().parent.parent
# Türkiye has had no daylight saving time since 2016; a fixed offset needs no tzdata.
ISTANBUL = timezone(timedelta(hours=3))

REMINDER_EVERY = timedelta(hours=24)
# After an outage the jobs need a moment to catch up before their age means anything.
RECOVERY_GRACE = timedelta(minutes=30)
# A root cause that keeps coming back must not silence the job checks for good.
MAX_HOLD = timedelta(hours=2)
ROUND_GAP = timedelta(minutes=15)  # no round for this long: the host was off
RECOVERY_ROUNDS = 3  # good rounds in a row before a reported problem counts as over
RESTART_WINDOW, RESTART_LIMIT = timedelta(hours=1), 3
STUCK_RUN_AFTER = timedelta(hours=3)
HALF_DAY_SHORTER = timedelta(hours=5, minutes=30)  # sessions end at 12:40 instead of 18:10
CALENDAR_STALE_AFTER = timedelta(minutes=15)  # the calendar worker writes every 20 seconds
CONTROL_PAGE_EVERY = timedelta(minutes=30)  # the exchange's holiday page
# The application re-reads that page every hour: only a difference that outlives this is a fault.
CONTROL_PAGE_PATIENCE = timedelta(minutes=80)
KAP_STALE_AFTER = timedelta(hours=1)  # polled every minute, backs off to 15 minutes at most
BACKUP_MAX_AGE = timedelta(hours=26)
VERIFY_MAX_AGE = {"weekly": timedelta(days=8), "always": BACKUP_MAX_AGE}
DISK_WARN_PCT, DISK_CRITICAL_PCT, DISK_CLEAR_MARGIN = 85.0, 93.0, 2.0
COMMAND_TIMEOUT = 30.0
HTTP_TIMEOUT = 10.0
MAX_MESSAGE_BYTES = 3500  # Telegram: 4096 characters, ntfy: 4096 bytes
USER_AGENT = "watchdog/1.0"

Runner = Callable[[Sequence[str]], "tuple[int, str]"]


# ---------------------------------------------------------------------------
# .env
# ---------------------------------------------------------------------------

def parse_env(text: str) -> dict[str, str]:
    """KEY=VALUE lines taken literally: no expansion, no execution; the last one wins."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if not match:
            continue
        key, raw = match.group(1), match.group(2).strip()
        if raw[:1] in ("'", '"') and (end := raw.find(raw[0], 1)) > 0:
            values[key] = raw[1:end]
        else:
            # Same as docker compose: "#" starts a comment only at the start or after a space.
            values[key] = re.split(r"(?:^|\s)#", raw, maxsplit=1)[0].strip()
    return values


def load_env(path: Path) -> dict[str, str]:
    try:
        return parse_env(path.read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        return {}


def env_float(env: Mapping[str, str], key: str, default: float) -> float:
    try:
        return float(env.get(key) or default)
    except ValueError:
        return default


def env_bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key, "").lower()
    return raw in ("1", "true", "yes", "on", "t", "y") if raw else default


def env_time(env: Mapping[str, str], key: str, default: str) -> time:
    for raw in (env.get(key, ""), default):
        try:
            hour, minute = raw.split(":", 1)
            return time(int(hour), int(minute))
        except ValueError:
            continue
    raise ValueError(f"bad default time for {key}")


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Finding:
    """Result of one check. ``threshold``: consecutive failures needed before alerting."""

    key: str
    label: str
    problem: str | None = None  # None = healthy
    level: int = 1
    threshold: int = 1

    @property
    def ok(self) -> bool:
        return self.problem is None


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    held: list[str] = field(default_factory=list)  # key patterns left as they were this round

    def add(self, finding: Finding) -> bool:
        self.findings.append(finding)
        return finding.ok

    def is_held(self, key: str) -> bool:
        return any(fnmatchcase(key, pattern) for pattern in self.held)


def human_duration(delta: timedelta) -> str:
    minutes = max(0, int(delta.total_seconds() // 60))
    if minutes < 120:
        return f"{max(1, minutes)} dakika"
    if minutes < 48 * 60:
        return f"{minutes // 60} saat"
    return f"{minutes // (24 * 60)} gün"


def parse_moment(value: Any) -> datetime | None:
    """Epoch seconds or an ISO-8601 string (a trailing Z needs help before Python 3.11)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, timezone.utc)
        moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Scheduled jobs (ingestion_runs)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SessionDays:
    """Weekdays on which the exchange is closed all day or from noon, as stored by the worker."""

    closed: frozenset[date] = frozenset()
    half: frozenset[date] = frozenset()

    @classmethod
    def from_audit(cls, audit: Mapping[str, Any]) -> SessionDays:
        def days(key: str) -> frozenset[date]:
            return frozenset(date.fromisoformat(str(day)) for day in audit.get(key) or [])

        return cls(days("closed_days"), days("half_days"))

    def trading(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.closed

    def close(self, day: date, usual: time) -> time:
        if day not in self.half:
            return usual
        return (datetime.combine(day, usual) - HALF_DAY_SHORTER).time()


def latest_slot(now: datetime, at: time, grace: timedelta, days: SessionDays | None) -> datetime:
    """Most recent scheduled moment whose ``grace`` has already passed; ``days``: trading days only."""
    day = now.astimezone(ISTANBUL).date()
    while True:
        slot = datetime.combine(day, at, tzinfo=ISTANBUL)
        if slot + grace <= now and (days is None or days.trading(day)):
            return slot
        day -= timedelta(days=1)


def quotes_needed_since(now: datetime, opens: time, closes: time, limit: timedelta, days: SessionDays) -> datetime:
    """A quote run must have succeeded after this. Off-session: until the last close."""
    local = now.astimezone(ISTANBUL)
    day = local.date()
    first_due = datetime.combine(day, opens, tzinfo=ISTANBUL) + limit
    if days.trading(day) and local >= first_due:
        return min(local, datetime.combine(day, days.close(day, closes), tzinfo=ISTANBUL)) - limit
    day -= timedelta(days=1)
    while not days.trading(day):
        day -= timedelta(days=1)
    return datetime.combine(day, days.close(day, closes), tzinfo=ISTANBUL) - limit


@dataclass(frozen=True)
class JobRule:
    job: str
    label: str
    needed_since: Callable[[datetime], datetime]
    # Alert after this many failed runs in a row. 0 = age only, for jobs that retry within
    # minutes (their time limit is short enough) or fail routinely on one bad symbol.
    fail_streak: int = 0


def job_rules(env: Mapping[str, str], days: SessionDays = SessionDays()) -> list[JobRule]:
    """Limits derived from the schedules in src/workers/*_worker.py and the .env overrides."""

    def within(hours: float) -> Callable[[datetime], datetime]:
        return lambda now: now - timedelta(hours=hours)

    def daily(at: time, grace_hours: float, *, trading_days: bool) -> Callable[[datetime], datetime]:
        grace = timedelta(hours=grace_hours)
        return lambda now: latest_slot(now, at, grace, days if trading_days else None)

    # market_worker: trading days only.
    opens = env_time(env, "MARKET_SESSION_OPEN", "09:55")
    closes = env_time(env, "MARKET_SESSION_CLOSE", "18:20")
    quote_limit = timedelta(seconds=max(1200.0, 5 * env_float(env, "MARKET_QUOTE_INTERVAL_SECONDS", 60)))
    bars_at = env_time(env, "MARKET_DAILY_BARS_AFTER", "18:40")
    reconcile_at = env_time(env, "MARKET_RECONCILE_AFTER", "20:00")
    rules = [
        JobRule("market.quotes", "Fiyat güncellemesi", lambda now: quotes_needed_since(now, opens, closes, quote_limit, days)),
        JobRule("market.bars.daily", "Günlük kapanış fiyatları", daily(bars_at, 2, trading_days=True)),
        JobRule("market.bars.reconcile", "Kapanış fiyatı karşılaştırması", daily(reconcile_at, 3, trading_days=True)),
        JobRule("market.accuracy", "Piyasa verisi doğruluk kontrolü", daily(reconcile_at, 3, trading_days=True)),
        # macro_worker: 10:00 and 14:30, 10:05, 15:35 — every day, weekends included.
        JobRule("macro.rates", "Faiz verisi", within(26), 3),
        JobRule("macro.inflation", "Enflasyon verisi", within(50), 3),  # monthly data: one missed day is fine
        JobRule("macro.fx", "Döviz kurları", within(26), 3),
    ]
    if env_bool(env, "MARKET_BACKFILL_ENABLED", True):
        idle_hours = env_float(env, "MARKET_BACKFILL_IDLE_SECONDS", 3600) / 3600
        rules += [
            JobRule("market.bars.backfill", "Geçmiş fiyatların tamamlanması", within(max(6.0, 3 * idle_hours))),
            # Waits until the price history is complete, so it may pause for a while.
            JobRule(
                "market.bars.reconcile.backfill", "Geçmiş işlem hacimlerinin tamamlanması",
                within(max(24.0, 3 * idle_hours)),
            ),
        ]
    if env_bool(env, "NEWS_POLL_ENABLED", True):
        # Google rate limits are routine: the worker pauses for up to 4 hours by itself.
        interval_hours = env_float(env, "NEWS_POLL_INTERVAL_SECONDS", 900) / 3600
        rules.append(JobRule("news", "Haber toplama", within(max(6.0, 3 * interval_hours))))
    if env_bool(env, "REFERENCE_WORKER_ENABLED", True):
        refresh_days = env_float(env, "REFERENCE_COMPANY_REFRESH_DAYS", 7)
        rules += [
            JobRule("universe.sync", "Şirket listesi güncellemesi", within(28)),
            # One run per company; all are due at about the same time, then none for a week.
            JobRule("reference.company", "Şirket bilgileri güncellemesi", within(24 * (refresh_days + 1)), 10),
        ]
    if env_bool(env, "FUNDAMENTALS_WORKER_ENABLED", True):
        refresh_hours = env_float(env, "FUNDAMENTALS_REFRESH_CORE_HOURS", 72)
        ratios_at = time(int(env_float(env, "FUNDAMENTALS_RATIOS_HOUR", 19)) % 24)
        rules += [
            # No run is recorded while no company is due.
            JobRule("fundamentals.statements", "Bilanço güncellemesi", within(refresh_hours + 24), 5),
            JobRule("fundamentals.ratios", "Finansal oran hesabı", daily(ratios_at, 3, trading_days=False)),
        ]
    if env_bool(env, "QUALITY_WORKER_ENABLED", True):
        rules.append(JobRule("quality.daily", "Günlük veri kontrolü", within(30)))
        if env_bool(env, "ARCHIVE_DAILY_ENABLED", True):
            # Runs right after quality.daily; its values cannot be collected later.
            rules.append(JobRule("archive.daily", "Günlük veri arşivi", within(30)))
    return rules


def evaluate_job(rule: JobRule, row: Mapping[str, Any] | None, now: datetime, watching_since: datetime) -> Finding:
    """``row``: ``last_ok`` plus the newest runs in ``recent`` ({status, started}, newest first)."""

    def result(problem: str | None) -> Finding:
        return Finding(f"job.{rule.job}", rule.label, problem)

    row = row or {}
    last_ok = parse_moment(row.get("last_ok"))
    recent = row.get("recent") or []
    if recent and recent[0].get("status") == "running":
        started = parse_moment(recent[0].get("started"))
        if started and now - started > STUCK_RUN_AFTER:
            return result(f"{human_duration(now - started)} önce başladı ve bitmedi")
        recent = recent[1:]
    needed_since = rule.needed_since(now)
    if last_ok is None:
        # A new installation gets the full time limit before a missing first run counts.
        return result("henüz hiç tamamlanmadı" if watching_since < needed_since else None)
    if last_ok < needed_since:
        return result(f"en son {human_duration(now - last_ok)} önce tamamlandı")
    streak = 0
    for run in recent:
        if run.get("status") != "failed":
            break
        streak += 1
    if rule.fail_streak and streak >= rule.fail_streak:
        return result(f"son {streak} denemenin hepsi başarısız oldu")
    return result(None)


# ---------------------------------------------------------------------------
# Other database-backed checks
# ---------------------------------------------------------------------------

SOURCE_LABELS = {"kap": "KAP bildirimleri"}
# These polling rows are written by market.bars.daily / fundamentals.statements, already checked as jobs.
JOB_BACKED_SOURCES = ("price", "financials")


def evaluate_source(row: Mapping[str, Any], now: datetime, max_failures: int, watching_since: datetime) -> Finding:
    code = str(row.get("code"))
    label = SOURCE_LABELS.get(code, f"Veri kaynağı ({code})")
    failures = int(row.get("failures") or 0)
    last_ok = parse_moment(row.get("last_ok"))
    problem = None
    if failures >= max_failures:
        problem = f"üst üste {failures} kez alınamadı"
        if last_ok:
            problem += f", en son {human_duration(now - last_ok)} önce alındı"
    elif code == "kap" and now - (last_ok or watching_since) > KAP_STALE_AFTER:
        problem = f"en son {human_duration(now - last_ok)} önce alındı" if last_ok else "henüz hiç alınamadı"
    return Finding(f"poll.{code}", label, problem)


CALENDAR_LABELS = {
    "calendar.official_table": "Resmî tatil tablosu",
    "calendar.notices": "Borsa İstanbul duyuruları",
    "calendar.unread_notice": "Okunamayan borsa duyurusu",
    "calendar.confirmation": "Doğrulanmayan takvim değişikliği",
    "calendar.coverage": "Gelecek yılın tatil tablosu",
    "calendar.sources": "Resmî kaynakların birbiriyle uyumu",
    "calendar.trading": "Takvim ile gerçek işlemler",
}

# Platform-wide checks only. Per-company comparisons (reference.*, market.*, fundamentals.*)
# fail for single companies all the time; those belong on the data status page.
QUALITY_LABELS = {
    "freshness.quotes": "Fiyatların güncelliği",
    "freshness.price_bars": "Kapanış fiyatlarının güncelliği",
    "freshness.financial_statements": "Bilançoların güncelliği",
    "freshness.macro_series": "Faiz ve enflasyon verisinin güncelliği",
    "freshness.fx_bulletins": "Döviz kurlarının güncelliği",
    "integrity.price_bars": "Kapanış fiyatlarının tutarlılığı",
    "integrity.quotes": "Fiyatların tutarlılığı",
    "integrity.stale_active_companies": "Fiyatı gelmeyen şirketler",
    "cross_source.macro": "Ekonomi verisinin kaynaklar arası karşılaştırması",
    "cross_source.price_tv_vs_isyatirim": "Fiyatların kaynaklar arası karşılaştırması",
}
def evaluate_quality(failed: Iterable[Mapping[str, Any]]) -> list[Finding]:
    """Failed rows of the latest daily quality run, one finding per check."""
    subjects: dict[str, list[str]] = {}
    for row in failed:
        subjects.setdefault(str(row.get("check")), []).append(str(row.get("subject") or ""))
    findings = []
    for check, names in sorted(subjects.items()):
        problem = "son kontrolde sorun bulundu"
        # A single subject is usually just the table name.
        if len(names) > 1:
            problem += f" ({len(names)} kayıt)"
        findings.append(Finding(f"quality.{check}", QUALITY_LABELS.get(check, f"Veri kontrolü ({check})"), problem))
    return findings


def evaluate_calendar(stored: Mapping[str, Any] | None, now: datetime) -> list[Finding]:
    """The calendar worker's own audit (``data_snapshots``), one finding per check."""
    checked = parse_moment((stored or {}).get("checked_at"))
    problem = None
    if checked is None:
        problem = "henüz hiç güncellenmedi"
    elif now - checked > CALENDAR_STALE_AFTER:
        problem = f"en son {human_duration(now - checked)} önce güncellendi"
    findings = [Finding("calendar.audit", "Borsa takvimi", problem, threshold=2)]
    if problem is None and stored:
        for row in stored.get("results") or []:
            check = str(row.get("check_name"))
            note = (row.get("details") or {}).get("note")
            failed = (note or "son kontrolde sorun bulundu") if row.get("status") == "fail" else None
            findings.append(Finding(check, CALENDAR_LABELS.get(check, f"Borsa takvimi ({check})"), failed))
    return findings


def control_calendar(report: Report, site: str, state: dict[str, Any], now: datetime, control: Any) -> None:
    """The independent control test: the exchange's own pages against what the live site shows.

    A source that does not answer proves nothing about the site: its check stays as it was, and
    the application's audit reports a source that stays silent.
    """
    try:
        session = control.fetch_session(site)
    except control.SourceError:
        report.add(Finding("calendar.site", "Sitedeki borsa durumu", "okunamıyor", threshold=2))
        report.held.append("calendar.site_*")
        return
    report.add(Finding("calendar.site", "Sitedeki borsa durumu", None, threshold=2))
    try:
        missing = control.compare_notices(control.fetch_notices(now), session, now)
        report.add(Finding("calendar.site_notices", "Borsa duyurusu sitede eksik", "; ".join(missing[:3]) or None))
    except control.SourceError:
        report.held.append("calendar.site_notices")

    memory = state.setdefault("calendar_page", {})
    read_at = parse_moment(memory.get("read_at"))
    if read_at is None or now - read_at >= CONTROL_PAGE_EVERY:
        try:
            wrong = control.compare_days(control.official_days(control.fetch(control.HOLIDAY_PAGE)), session,
                                         now.astimezone(ISTANBUL).date())
        except control.SourceError:
            pass
        else:
            since = memory.get("since") if wrong and memory.get("wrong") else now.timestamp()
            memory.update(read_at=now.timestamp(), wrong=wrong[:5], since=since)
    if memory.get("read_at"):
        wrong = memory["wrong"]
        lasting = wrong and now - (parse_moment(memory["since"]) or now) >= CONTROL_PAGE_PATIENCE
        problem = "; ".join(wrong[:3]) if lasting else None
        report.add(Finding("calendar.site_days", "Resmî tatiller sitede farklı", problem))


STATUS_SQL = """
WITH runs AS (
  SELECT job, status, started_at, coalesce(finished_at, started_at) AS ended_at, scope,
         row_number() OVER (PARTITION BY job ORDER BY started_at DESC, id DESC) AS n
  FROM ingestion_runs
  -- Manual runs for a few symbols say nothing about the scheduled job.
  WHERE (job NOT LIKE 'market.%' OR coalesce(scope, 'universe') = 'universe')
    AND coalesce(scope, '') NOT IN ('tickers', 'selected')
), last_quality AS (
  SELECT max(started_at) AS started_at FROM runs WHERE job = 'quality.daily' AND status IN ('ok', 'partial')
)
SELECT json_build_object(
  'jobs', (SELECT coalesce(json_object_agg(job, body), '{}'::json) FROM (
      SELECT job, json_build_object(
          'last_ok', extract(epoch FROM max(ended_at) FILTER (WHERE status IN ('ok', 'partial'))),
          'recent', json_agg(json_build_object('status', status, 'started', extract(epoch FROM started_at))
                             ORDER BY n) FILTER (WHERE n <= 11)) AS body
      FROM runs GROUP BY job) j),
  'sources', (SELECT coalesce(json_agg(json_build_object(
          'code', s.code, 'failures', p.consecutive_failures,
          'last_ok', extract(epoch FROM p.last_success_at)) ORDER BY s.code), '[]'::json)
      FROM sources s LEFT JOIN polling_state p ON p.source_id = s.id WHERE s.enabled),
  'quality', (SELECT coalesce(json_agg(json_build_object('check', check_name, 'subject', subject)), '[]'::json)
      FROM data_quality_checks, last_quality
      WHERE status = 'fail' AND checked_at >= last_quality.started_at
        AND (check_name LIKE 'freshness.%' OR check_name LIKE 'integrity.%' OR check_name LIKE 'cross\\_source.%')),
  'calendar', (SELECT payload FROM data_snapshots WHERE key = 'market.calendar.audit'),
  'failed_notifications', (SELECT count(*) FROM event_outbox
      WHERE lower(status::text) = 'failed' AND updated_at > now() - interval '24 hours')
)
"""


# ---------------------------------------------------------------------------
# Stack, disk and backup checks
# ---------------------------------------------------------------------------

READY_PROBE = (
    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=5)"
)


def evaluate_heartbeat(raw: str | None, now: datetime, interval_seconds: float) -> Finding:
    """Same rule as run_workers.check_heartbeat; ``raw`` is None when the file was unreadable."""

    def result(problem: str | None) -> Finding:
        # Two rounds: a deployment restarts the worker.
        return Finding("worker.heartbeat", "Arka plan işleri", problem, threshold=2)

    if raw is None:
        return result("çalışmıyor ya da yanıt vermiyor")
    try:
        data = json.loads(raw)
        age = now.timestamp() - float(data["epoch"])
        loops = data.get("loops")
    except (ValueError, TypeError, KeyError, AttributeError):
        return result("durum bilgisi okunamıyor")
    if isinstance(loops, dict) and "crashed" in loops.values():
        return result("işlerden biri çöktü")
    if age < -5.0:
        return result("durum bilgisinin saati ileride görünüyor")
    if age > max(90.0, 3 * interval_seconds):
        return result(f"en son {human_duration(timedelta(seconds=age))} önce yanıt verdi")
    return result(None)


def evaluate_restarts(raw: str, state: dict[str, Any], now: datetime) -> Finding | None:
    """``raw``: "<container id> <RestartCount> <StartedAt>"; None when it cannot be read.

    The heartbeat hardly ever shows a crash: the worker deletes the file on its way out and
    writes a fresh one after Docker has restarted it. The restart count does not forget.
    """
    try:
        container, count_text, started_text = raw.split()
        count = int(count_text)
    except ValueError:
        return None
    moment = now.timestamp()
    record = state.get("worker_restarts") or {}
    samples = record.get("samples") or []
    if samples and (record.get("id") != container or count < samples[-1][1]):
        # Recreated (a deployment) or restarted by hand: counting began again at zero.
        samples = [[moment, 0]]
    samples = [*(s for s in samples if moment - s[0] <= RESTART_WINDOW.total_seconds()), [moment, count]]
    state["worker_restarts"] = {"id": container, "samples": samples}
    restarts = count - samples[0][1]
    # Docker writes nanoseconds, which Python 3.10 cannot parse.
    started = parse_moment(re.sub(r"\.\d+", "", started_text))
    if started and now - started > RESTART_WINDOW:
        restarts = 0
    problem = f"son bir saatte {restarts} kez yeniden başladı" if restarts >= RESTART_LIMIT else None
    return Finding("worker.restarts", "Arka plan servisi", problem)


def evaluate_disk(used_pct: float, inode_pct: float, *, alerting: bool) -> Finding:
    """``alerting``: already reported, so clear only a little below the limit (no flapping)."""
    worst = max(used_pct, inode_pct)
    warn_at = DISK_WARN_PCT - (DISK_CLEAR_MARGIN if alerting else 0)
    label = "Sunucu diski"
    if worst < warn_at:
        return Finding("disk", label)
    if used_pct >= inode_pct:
        problem = f"yüzde {used_pct:.0f} dolu"
    else:
        problem = f"dosya sayısı sınırının yüzde {inode_pct:.0f} kadarı dolu"
    if worst >= DISK_CRITICAL_PCT:
        return Finding("disk", label, f"{problem}, acil yer açılmalı", level=2)
    return Finding("disk", label, problem)


def disk_usage(paths: Iterable[Path]) -> tuple[float, float]:
    """Highest (space, inode) percentage among the file systems holding ``paths``."""
    space = inodes = 0.0
    for path in paths:
        try:
            stat = os.statvfs(path)
        except OSError:
            continue
        used = stat.f_blocks - stat.f_bfree
        if used + stat.f_bavail > 0:  # like df: blocks reserved for root count as used up
            space = max(space, 100.0 * used / (used + stat.f_bavail))
        used_inodes = stat.f_files - stat.f_ffree
        if used_inodes + stat.f_favail > 0:
            inodes = max(inodes, 100.0 * used_inodes / (used_inodes + stat.f_favail))
    return space, inodes


# failed_stage values of scripts/backup.sh.
BACKUP_STAGES = {
    "config": "ayarları hatalı",
    "dump": "veritabanı kopyalanamadı",
    "check": "yedek dosyası eksik, bozuk ya da öncekilerden çok küçük çıktı",
    "verify": "geri yükleme denemesi başarısız oldu",
    "encrypt": "yedek şifrelenemedi",
    "upload": "yedek sunucu dışına gönderilemedi",
    "prune": "eski yedekler silinemedi",
    "remote_prune": "sunucu dışındaki eski yedekler silinemedi",
}


def evaluate_backup(
    status: Mapping[str, Any] | None, newest_dump: datetime | None, now: datetime, watching_since: datetime
) -> list[Finding]:
    """``status``: status.json of scripts/backup.sh; ``newest_dump`` stands in until it exists."""

    def aged(key: str, label: str, last: datetime | None, limit: timedelta) -> Finding:
        problem = None
        if now - (last or watching_since) > limit:
            problem = f"en son {human_duration(now - last)} önce tamamlandı" if last else "henüz hiç tamamlanmadı"
        return Finding(key, label, problem)

    if status is None:
        return [aged("backup.local", "Veritabanı yedeği", newest_dump, BACKUP_MAX_AGE)]
    failure = None
    if status.get("ok") is False:
        failure = BACKUP_STAGES.get(str(status.get("failed_stage")), "hatayla bitti")
    findings = [
        Finding("backup.run", "Son yedekleme", failure),
        aged("backup.local", "Veritabanı yedeği", parse_moment(status.get("last_local_success")), BACKUP_MAX_AGE),
    ]
    if status.get("offsite_configured") is True:
        last = parse_moment(status.get("last_offsite_success"))
        findings.append(aged("backup.offsite", "Yedeğin sunucu dışına kopyalanması", last, BACKUP_MAX_AGE))
    limit = VERIFY_MAX_AGE.get(str(status.get("verify_mode")))
    if limit:
        last = parse_moment(status.get("last_verify_success"))
        findings.append(aged("backup.verify", "Yedeğin geri yükleme denemesi", last, limit))
    return findings


def read_backup(directory: Path) -> tuple[dict[str, Any] | None, datetime | None]:
    try:
        status = json.loads((directory / "status.json").read_text(encoding="utf-8"))
        if isinstance(status, dict):
            return status, None
    except (OSError, ValueError):
        pass
    newest = 0.0
    try:
        for path in directory.glob("*.sql.gz"):
            newest = max(newest, path.stat().st_mtime)
    except OSError:
        pass
    return None, parse_moment(newest) if newest else None


def fetch_site(url: str) -> str | None:
    """Problem text, or None when the public address answers 200."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            return None if response.status == 200 else f"hata veriyor (kod {response.status})"
    except urllib.error.HTTPError as e:
        return f"hata veriyor (kod {e.code})"
    except Exception as e:
        if isinstance(getattr(e, "reason", e), ssl.SSLCertVerificationError):
            return "güvenlik sertifikası geçersiz"
        return "dışarıdan açılmıyor"


# ---------------------------------------------------------------------------
# One round of checks
# ---------------------------------------------------------------------------

@dataclass
class Context:
    env: Mapping[str, str]
    now: datetime
    run: Runner
    state: dict[str, Any]
    docker: Sequence[str] = ("docker",)
    backup_dir: Path = Path("~/backups")
    fetch_site: Callable[[str], str | None] = fetch_site
    control: Any = control_test  # scripts/check_market_calendar.py
    disk_usage: Callable[[Iterable[Path]], tuple[float, float]] = disk_usage
    # The worker may write its heartbeat after ``now`` was taken: slow commands run in between.
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)

    @property
    def watching_since(self) -> datetime:
        return parse_moment(self.state.get("created_at")) or self.now


DATABASE_CHECKS = ["job.*", "poll.*", "quality.*", "calendar.*", "notifications"]


def check_host(ctx: Context, report: Report) -> None:
    alerting = bool(ctx.state.get("keys", {}).get("disk", {}).get("last_notified"))
    # A path on the same disk just repeats the same numbers.
    space, inodes = ctx.disk_usage([REPO_ROOT, ctx.backup_dir, Path("/"), Path("/var/lib/docker")])
    report.add(evaluate_disk(space, inodes, alerting=alerting))
    status, newest_dump = read_backup(ctx.backup_dir)
    for finding in evaluate_backup(status, newest_dump, ctx.now, ctx.watching_since):
        report.add(finding)


def check_stack(ctx: Context, report: Report) -> None:
    """Docker, database, API, site and worker; a root cause holds everything that depends on it."""
    compose = [*ctx.docker, "compose", "exec", "-T"]

    def note_outage(root: Finding) -> bool:
        """Start the catch-up time, unless this is a single failed probe."""
        fails = ctx.state["keys"].get(root.key, {}).get("fails", 0) + 1
        if fails < root.threshold:
            return False
        ctx.state["root_down_at"] = ctx.now.timestamp()
        return True

    def root_down(root: Finding, *held: str) -> None:
        report.held.extend(held)
        if note_outage(root):  # restarts during the outage are its consequence
            ctx.state.pop("worker_restarts", None)

    code, _ = ctx.run([*ctx.docker, "version", "--format", "{{.Server.Version}}"])
    docker = Finding("docker", "Docker", "yanıt vermiyor" if code else None, threshold=2)
    if not report.add(docker):
        root_down(docker, "db.*", "api.ready", "site.public", "worker.*", *DATABASE_CHECKS)
        return

    psql = [
        *compose, "db", "psql", "-U", ctx.env.get("POSTGRES_USER") or "hisse",
        "-d", ctx.env.get("POSTGRES_DB") or "hisse_analizi", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1",
    ]
    code, _ = ctx.run([*psql, "-c", "SELECT 1"])
    database = Finding("db.ready", "Veritabanı", "yanıt vermiyor" if code else None, threshold=2)
    if not report.add(database):
        root_down(database, "db.query", "api.ready", "site.public", "worker.*", *DATABASE_CHECKS)
        return

    code, _ = ctx.run([*compose, "app", "python", "-c", READY_PROBE])
    api_ok = report.add(Finding("api.ready", "Uygulama sunucusu", "yanıt vermiyor" if code else None, threshold=2))
    domain = ctx.env.get("DOMAIN", "")
    if not api_ok:
        report.held.extend(["site.public", "calendar.site*"])
    elif re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", domain):
        problem = ctx.fetch_site(f"https://{domain}/api/health/ready")
        site_ok = report.add(Finding("site.public", "Site", problem, threshold=2))
        if site_ok and env_bool(ctx.env, "MARKET_CALENDAR_ENABLED", True):
            control_calendar(report, f"https://{domain}", ctx.state, ctx.now, ctx.control)
        else:
            report.held.append("calendar.site*")

    code, raw = ctx.run([*ctx.docker, "compose", "ps", "-q", "worker"])
    if code == 0 and (containers := raw.split()):
        inspect = [*ctx.docker, "inspect", "--format", "{{.Id}} {{.RestartCount}} {{.State.StartedAt}}", containers[0]]
        code, raw = ctx.run(inspect)
    restarts = None if code else evaluate_restarts(raw, ctx.state, ctx.now)
    if restarts:
        report.add(restarts)
    else:
        report.held.append("worker.restarts")

    worker_ok = True
    heartbeat_path = ctx.env.get("WORKER_HEARTBEAT_PATH", "/tmp/hisse-worker-heartbeat")
    if heartbeat_path:  # empty = the worker writes no heartbeat
        code, raw = ctx.run([*compose, "worker", "cat", "--", heartbeat_path])
        interval = env_float(ctx.env, "WORKER_HEARTBEAT_INTERVAL_SECONDS", 30)
        heartbeat = evaluate_heartbeat(None if code else raw, ctx.clock(), interval)
        worker_ok = report.add(heartbeat)
        if not worker_ok:
            note_outage(heartbeat)
    last_root_down = parse_moment(ctx.state.get("root_down_at"))
    if not worker_ok or (last_root_down and ctx.now - last_root_down < RECOVERY_GRACE):
        # Counted from the first round that could have judged the jobs, so a long database
        # outage still leaves them their time to catch up.
        held_since = parse_moment(ctx.state.setdefault("held_since", ctx.now.timestamp())) or ctx.now
        if ctx.now - held_since < MAX_HOLD:
            report.held.extend(["job.*", "poll.*", "calendar.*"])
    else:
        ctx.state.pop("held_since", None)

    code, raw = ctx.run([*psql, "-c", "SET statement_timeout = '20s'", "-c", STATUS_SQL])
    try:
        data = json.loads(raw) if code == 0 else None
    except ValueError:
        data = None
    records = data if isinstance(data, dict) else None
    problem = "okunamıyor" if records is None else None
    report.add(Finding("db.query", "Veritabanındaki iş kayıtları", problem, threshold=2))
    if records is None:
        report.held.extend(DATABASE_CHECKS)
        return
    check_records(ctx, report, records)


def check_records(ctx: Context, report: Report, data: Mapping[str, Any]) -> None:
    calendar = data.get("calendar") or {}
    if env_bool(ctx.env, "MARKET_CALENDAR_ENABLED", True):
        for finding in evaluate_calendar(calendar, ctx.now):
            report.add(finding)
    jobs = data.get("jobs") or {}
    for rule in job_rules(ctx.env, SessionDays.from_audit(calendar)):
        report.add(evaluate_job(rule, jobs.get(rule.job), ctx.now, ctx.watching_since))
    max_failures = max(1, int(env_float(ctx.env, "MAX_CONSECUTIVE_FAILURES", 5)))
    for row in data.get("sources") or []:
        if row.get("code") not in JOB_BACKED_SOURCES:
            report.add(evaluate_source(row, ctx.now, max_failures, ctx.watching_since))
    for finding in evaluate_quality(data.get("quality") or []):
        report.add(finding)
    failed = int(data.get("failed_notifications") or 0)
    problem = f"son 24 saatte {failed} bildirim gönderilemedi" if failed else None
    report.add(Finding("notifications", "Bildirim gönderimi", problem))


def collect(ctx: Context) -> Report:
    report = Report()
    last_round = parse_moment(ctx.state.get("last_round_at"))
    if last_round and ctx.now - last_round > ROUND_GAP:
        ctx.state["root_down_at"] = ctx.now.timestamp()
        ctx.state.pop("worker_restarts", None)
    for name, label, check in (
        ("watchdog.host", "Disk ve yedek kontrolü", check_host),
        ("watchdog.stack", "Uygulama kontrolü", check_stack),
    ):
        error = None
        try:
            check(ctx, report)
        except Exception as e:  # a bug in one check must not silence the others
            print(f"Uyarı: {name} tamamlanamadı ({type(e).__name__}).", file=sys.stderr)
            error = "tamamlanamadı"
        report.add(Finding(name, label, error, threshold=2))
        if error:  # checks that were not reached stay as they were
            reached = {f.key for f in report.findings}
            report.held.extend(key for key in ctx.state["keys"] if key not in reached)
    ignored = [p.strip() for p in ctx.env.get("ALERT_IGNORE", "").split(",") if p.strip()]
    if ignored:
        def is_ignored(key: str) -> bool:
            return any(fnmatchcase(key, pattern) for pattern in ignored)

        report.findings = [f for f in report.findings if not is_ignored(f.key)]
        for key in [k for k in ctx.state["keys"] if is_ignored(k)]:
            del ctx.state["keys"][key]
    return report


# ---------------------------------------------------------------------------
# State and deduplication
# ---------------------------------------------------------------------------

@dataclass
class Batch:
    """What one round has to say; ``commit`` records it once a channel accepted the message."""

    new: list[Finding] = field(default_factory=list)
    reminders: list[Finding] = field(default_factory=list)
    recovered: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.new or self.reminders or self.recovered)

    def commit(self, keys: dict[str, Any], now: datetime) -> None:
        for finding in (*self.new, *self.reminders):
            keys[finding.key].update(last_notified=now.timestamp(), level=finding.level)
        for key in self.recovered:
            keys.pop(key, None)


def advance(keys: dict[str, Any], report: Report, now: datetime, *, immediate: bool = False) -> Batch:
    """Update ``keys`` in place with this round's findings and pick what to announce.

    ``immediate`` skips the consecutive-failure thresholds: without a writable state (a full
    disk, say) they could never be reached.
    """
    batch = Batch()
    seen = set()

    def over(key: str) -> None:
        entry = keys[key]
        if not entry.get("last_notified"):
            del keys[key]
            return
        entry["fails"] = 0
        entry["oks"] = entry.get("oks", 0) + 1
        entry.setdefault("ok_since", now.timestamp())
        if entry["oks"] >= RECOVERY_ROUNDS:
            batch.recovered.append(key)

    for finding in report.findings:
        seen.add(finding.key)
        if report.is_held(finding.key):
            continue
        if finding.ok:
            if finding.key in keys:
                over(finding.key)
            continue
        entry = keys.setdefault(finding.key, {"since": now.timestamp(), "fails": 0, "level": 0, "last_notified": None})
        entry["fails"] += 1
        entry["oks"] = 0
        entry.pop("ok_since", None)
        entry["label"] = finding.label
        last_notified = parse_moment(entry["last_notified"])
        if last_notified is None:
            if immediate or entry["fails"] >= finding.threshold:
                batch.new.append(finding)
        elif finding.level > entry["level"]:
            batch.new.append(finding)
        elif now - last_notified >= REMINDER_EVERY:
            batch.reminders.append(finding)
    for key in [k for k in keys if k not in seen and not report.is_held(k)]:
        if key.startswith("quality."):  # only failed checks are listed: missing means it passed
            over(key)
        else:  # the check was switched off
            del keys[key]
    return batch


def load_state(path: Path, now: datetime) -> dict[str, Any]:
    fresh: dict[str, Any] = {"version": 1, "created_at": now.timestamp(), "keys": {}}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        for entry in state["keys"].values():
            float(entry["since"]), int(entry["fails"]), int(entry["level"]), entry["last_notified"]
    except FileNotFoundError:
        return fresh
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        print("Uyarı: durum kaydı okunamadı, baştan başlanıyor.", file=sys.stderr)
        return fresh
    return {**fresh, **state}


def save_state(path: Path, state: Mapping[str, Any]) -> bool:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        return True
    except OSError as e:
        print(f"Uyarı: durum kaydı yazılamadı ({type(e).__name__}).", file=sys.stderr)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def compose_message(batch: Batch, keys: Mapping[str, Any], now: datetime) -> tuple[str, str]:
    """(title, body); lines that do not fit are counted instead of cut in half."""

    def lasted(key: str) -> str:
        entry = keys[key]
        return human_duration((parse_moment(entry.get("ok_since")) or now) - (parse_moment(entry["since"]) or now))

    if batch.new:
        title = f"Hisse Analizi: {len(batch.new)} yeni sorun"
    elif batch.reminders:
        title = f"Hisse Analizi: {len(batch.reminders)} sorun sürüyor"
    else:
        title = "Hisse Analizi: sorun düzeldi"
    sections = [
        ("Yeni sorun", [f"- {f.label}: {f.problem}" for f in batch.new]),
        ("Hâlâ sürüyor", [f"- {f.label}: {f.problem} (sorun {lasted(f.key)} önce başladı)" for f in batch.reminders]),
        ("Düzeldi", [f"- {keys[k].get('label') or k} ({lasted(k)} sürdü)" for k in batch.recovered]),
    ]
    lines: list[str] = []
    size = dropped = 0
    for heading, items in sections:
        if not items:
            continue
        block = [*([""] if lines else []), heading]
        for item in items:
            needed = sum(len(line.encode()) + 1 for line in (*block, item))
            if size + needed > MAX_MESSAGE_BYTES:
                dropped += 1
                continue
            lines += [*block, item]
            size += needed
            block = []
    if dropped:
        lines += ["", f"Ve {dropped} konu daha."]
    return title, "\n".join(lines)


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------

class DeliveryError(Exception):
    """Carries a short reason that is safe to print (never a URL or a token)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A followed redirect would resend the token elsewhere and turn the POST into a GET.
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def send_http(url: str, data: bytes | None = None, headers: Mapping[str, str] | None = None) -> None:
    if not url.lower().startswith(("https://", "http://")):
        raise DeliveryError("adres http ya da https ile başlamalı")
    try:
        request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=HTTP_TIMEOUT) as response:
            response.read(1024)
    except urllib.error.HTTPError as e:
        raise DeliveryError(f"HTTP {e.code}") from None
    except Exception as e:  # the exception text may contain the URL
        raise DeliveryError(type(e).__name__) from None


def _json_post(url: str, payload: Mapping[str, Any]) -> None:
    send_http(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})


def send_webhook(env: Mapping[str, str], title: str, body: str, urgent: bool) -> None:
    text = f"{title}\n\n{body}"
    # "text" is read by Slack-style hooks, "content" (at most 2000 characters) by Discord.
    _json_post(env["ALERT_WEBHOOK_URL"], {"title": title, "text": text, "content": text[:1900]})


def send_ntfy(env: Mapping[str, str], title: str, body: str, urgent: bool) -> None:
    headers = {
        "Title": f"=?UTF-8?B?{base64.b64encode(title.encode()).decode()}?=",  # headers are ASCII only
        "Priority": "high" if urgent else "default",
        "Content-Type": "text/plain; charset=utf-8",
    }
    if token := env.get("ALERT_NTFY_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    send_http(env["ALERT_NTFY_URL"], body.encode(), headers)


TELEGRAM_API = "https://api.telegram.org"


def send_telegram(env: Mapping[str, str], title: str, body: str, urgent: bool) -> None:
    url = f"{TELEGRAM_API}/bot{env['ALERT_TELEGRAM_BOT_TOKEN']}/sendMessage"
    _json_post(url, {
        "chat_id": env["ALERT_TELEGRAM_CHAT_ID"],
        "text": f"{title}\n\n{body}",
        "disable_web_page_preview": True,
        "disable_notification": not urgent,
    })


def send_email(env: Mapping[str, str], title: str, body: str, urgent: bool) -> None:
    recipients = [address.strip() for address in env["ALERT_EMAIL_TO"].split(",") if address.strip()]
    port = int(env_float(env, "SMTP_PORT", 587))
    use_tls = env_bool(env, "SMTP_USE_TLS", True)
    timeout = env_float(env, "SMTP_TIMEOUT_SECONDS", 30)
    try:
        message = EmailMessage()
        message["Subject"] = title
        message["From"] = env.get("SMTP_FROM") or "noreply@example.com"
        message["To"] = ", ".join(recipients)
        message["Date"] = formatdate()
        message["Message-ID"] = make_msgid(domain="localhost")
        message.set_content(body)
        # Same rule as notification_service.smtp_tls_mode: 465 is implicit TLS, others upgrade.
        client: smtplib.SMTP
        if use_tls and port == 465:
            client = smtplib.SMTP_SSL(env["SMTP_HOST"], port, timeout=timeout, context=ssl.create_default_context())
        else:
            client = smtplib.SMTP(env["SMTP_HOST"], port, timeout=timeout)
        with client:
            if use_tls and port != 465:
                client.starttls(context=ssl.create_default_context())
            if env.get("SMTP_USERNAME"):
                client.login(env["SMTP_USERNAME"], env.get("SMTP_PASSWORD", ""))
            client.send_message(message, to_addrs=recipients)
    except Exception as e:  # server replies may quote addresses
        raise DeliveryError(type(e).__name__) from None


Sender = Callable[[Mapping[str, str], str, str, bool], None]
# Name, the keys it needs, sender. The first key switches the channel on.
CHANNELS: tuple[tuple[str, tuple[str, ...], Sender], ...] = (
    ("webhook", ("ALERT_WEBHOOK_URL",), send_webhook),
    ("ntfy", ("ALERT_NTFY_URL",), send_ntfy),
    ("telegram", ("ALERT_TELEGRAM_BOT_TOKEN", "ALERT_TELEGRAM_CHAT_ID"), send_telegram),
    ("e-posta", ("ALERT_EMAIL_TO", "SMTP_HOST"), send_email),
)


def active_channels(env: Mapping[str, str]) -> tuple[list[tuple[str, Sender]], list[str]]:
    """The usable channels, and a printable warning for each one that is only half set up."""
    channels, incomplete = [], []
    for name, required, sender in CHANNELS:
        if not env.get(required[0]):
            continue
        if missing := [key for key in required if not env.get(key)]:
            incomplete.append(f"Uyarı: {name} kanalı kapalı, .env içinde {', '.join(missing)} eksik.")
            continue
        channels.append((name, sender))
    return channels, incomplete


def deliver(
    env: Mapping[str, str], channels: Iterable[tuple[str, Sender]], title: str, body: str, *, urgent: bool
) -> dict[str, str | None]:
    """Try every channel; maps its name to None (delivered) or a printable reason."""
    results: dict[str, str | None] = {}
    for name, sender in channels:
        try:
            sender(env, title, body, urgent)
            results[name] = None
        except DeliveryError as e:
            results[name] = str(e)
    return results


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def run_command(args: Sequence[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(
            args, cwd=REPO_ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=COMMAND_TIMEOUT, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return done.returncode, done.stdout.decode("utf-8", errors="replace")


def test_message(env: Mapping[str, str]) -> int:
    channels, incomplete = active_channels(env)
    for warning in incomplete:
        print(warning, file=sys.stderr)
    if not channels:
        print("Ayarlı uyarı kanalı yok. .env dosyasına en az bir ALERT_ ayarı ekleyin.")
        return 1
    body = "Bu bir deneme mesajıdır. Bir sorun olduğunda uyarılar buraya gelecek."
    results = deliver(env, channels, "Hisse Analizi: deneme mesajı", body, urgent=False)
    for name, error in results.items():
        print(f"{name}: {'gönderildi' if error is None else f'gönderilemedi ({error})'}")
    return 1 if incomplete or any(results.values()) else 0


def print_report(report: Report) -> None:
    for finding in sorted(report.findings, key=lambda f: f.key):
        mark = "atlandı" if report.is_held(finding.key) else "tamam" if finding.ok else "SORUN"
        print(f"{mark:<8} {finding.key:<40} {finding.label}{'' if finding.ok else f': {finding.problem}'}")
    if report.held:
        print(f"Bu turda değerlendirilmeyenler: {', '.join(sorted(set(report.held)))}")


def not_yet_printed(printed: dict[str, float], batch: Batch, now: datetime) -> bool:
    """Undelivered problems come back every round; the log needs each of them once a day.

    ``printed`` is separate from ``last_notified``, so a channel added later still gets them.
    """
    current = {f"{f.key}:{f.level}" for f in (*batch.new, *batch.reminders)} | {f"{key}:ok" for key in batch.recovered}
    for key in [k for k, at in printed.items() if now.timestamp() - at >= REMINDER_EVERY.total_seconds()]:
        del printed[key]
    if current <= printed.keys():
        return False
    printed.update(dict.fromkeys(current, now.timestamp()))
    return True


def run_round(ctx: Context, state_path: Path, *, dry_run: bool) -> int:
    now, keys = ctx.now, ctx.state["keys"]
    report = collect(ctx)
    channels, incomplete = active_channels(ctx.env)
    if dry_run:
        batch = advance(keys, report, now)
        print_report(report)
        for warning in incomplete:
            print(warning, file=sys.stderr)
        if batch:
            title, body = compose_message(batch, keys, now)
            print(f"\nGönderilecek mesaj (gönderilmedi):\n{title}\n\n{body}")
        else:
            print("\nGönderilecek mesaj yok.")
        return 0

    ctx.state["last_round_at"] = now.timestamp()
    saved = save_state(state_path, ctx.state)
    batch = advance(keys, report, now, immediate=not saved)
    saved = saved and save_state(state_path, ctx.state)  # before the slow part
    # A channel that was started but never finished must not look like "nobody wants alerts".
    delivered = not (batch and incomplete and not channels)
    # Without a writable state nothing can be deduplicated: speak once an hour at most.
    if batch and (saved or now.minute < 5):
        title, body = compose_message(batch, keys, now)
        results = deliver(ctx.env, channels, title, body, urgent=bool(batch.new))
        accepted = None in results.values()
        if channels:
            delivered = accepted
        if not_yet_printed(ctx.state.setdefault("last_printed", {}), batch, now) or accepted:
            print(f"{now.astimezone(ISTANBUL):%Y-%m-%d %H:%M} {title}\n{body}")
            for warning in incomplete:
                print(warning, file=sys.stderr)
        for name, error in results.items():
            if error is not None:
                print(f"Uyarı: {name} kanalına gönderilemedi ({error}).", file=sys.stderr)
        if accepted:
            batch.commit(keys, now)
        elif not channels and not incomplete:  # nobody is waiting for the good news
            for key in batch.recovered:
                keys.pop(key, None)
    if saved:
        save_state(state_path, ctx.state)
    if delivered and (url := ctx.env.get("ALERT_HEARTBEAT_URL")):
        try:
            send_http(url)
        except DeliveryError as e:
            print(f"Uyarı: yaşam sinyali gönderilemedi ({e}).", file=sys.stderr)
    return 0 if delivered else 1


def default_state_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    return Path(base).expanduser() / "hisse-watchdog" / "state.json"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Checks the running stack and sends alerts (see the file header).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="one round of checks (default)")
    mode.add_argument("--dry-run", action="store_true", help="print the result; send and store nothing")
    mode.add_argument("--test-message", action="store_true", help="send one test message to every channel")
    parser.add_argument("--env-file", type=Path, default=REPO_ROOT / ".env")
    parser.add_argument("--state-file", type=Path, default=None, help="default: ~/.local/state/hisse-watchdog/state.json")
    parser.add_argument("--backup-dir", type=Path, default=Path("~/backups"), help="output_dir of scripts/backup.sh")
    parser.add_argument("--docker-command", default="docker", help='e.g. "sudo -n docker"')
    args = parser.parse_args(argv)

    try:
        env = load_env(args.env_file)
    except OSError as e:
        print(f"Hata: .env okunamadı ({type(e).__name__}).", file=sys.stderr)
        return 1
    if args.test_message:
        return test_message(env)

    now = datetime.now(timezone.utc)
    state_path = (args.state_file or default_state_path()).expanduser()

    def one_round() -> int:
        ctx = Context(
            env=env, now=now, run=run_command, state=load_state(state_path, now),
            docker=shlex.split(args.docker_command), backup_dir=args.backup_dir.expanduser(),
        )
        return run_round(ctx, state_path, dry_run=args.dry_run)

    if args.dry_run:
        return one_round()
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = open(state_path.with_suffix(".lock"), "w")
    except OSError:  # disk full or read-only: alerting matters more than the lock
        return one_round()
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Önceki tur hâlâ sürüyor, bu tur atlandı.")
            return 0
        return one_round()


if __name__ == "__main__":
    sys.exit(main())
