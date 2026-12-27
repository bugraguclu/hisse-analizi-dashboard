"""scripts/watchdog.py: evaluators, suppression, deduplication, channels and the command line.

Also covers the worker healthcheck in docker-compose.yml, which must agree with
``run_workers.check_heartbeat``. No Docker and no outside network: commands go to a fake
runner (or a fake ``docker`` in PATH), channels to a local HTTP server.
"""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time as time_module
from datetime import date, datetime, time, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from src.core.config import Settings
from src.services.quality_service import CHECK_NAMES, KNOWN_JOBS
from src.workers import run_workers

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "watchdog.py"

_spec = importlib.util.spec_from_file_location("watchdog", SCRIPT)
assert _spec is not None and _spec.loader is not None
wd = importlib.util.module_from_spec(_spec)
sys.modules["watchdog"] = wd  # dataclasses look their module up while the class is built
_spec.loader.exec_module(wd)

TR = wd.ISTANBUL
SECRET = "s3cr3t-token"
LONG_AGO = datetime(2026, 1, 1, tzinfo=timezone.utc)


def tr(day: str, hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=TR)


# 2026-12-14 is a Monday; no public holiday nearby.
MONDAY, FRIDAY, SATURDAY, SUNDAY, NEXT_MONDAY = "2026-12-14", "2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"
NOON = tr("2026-12-16", "12:00")  # Wednesday


def finding(key: str = "db.ready", problem: str | None = "yanıt vermiyor", **kwargs: Any) -> Any:
    return wd.Finding(key, "Veritabanı", problem, **kwargs)


def report(*findings: Any, held: tuple[str, ...] = ()) -> Any:
    return wd.Report(list(findings), list(held))


# ---------------------------------------------------------------------------
# .env
# ---------------------------------------------------------------------------

def test_env_is_read_literally(tmp_path):
    marker = tmp_path / "executed"
    env = wd.parse_env(
        "# comment\n"
        "ASSISTANT_RATE_LIMIT=6/minute;60/day\n"
        f"EVIL=$(touch {marker})\n"
        "QUOTED=\"a b # c\"\n"
        "SINGLE='$HOME'\n"
        "COMMENTED=value # note\n"
        "HASH=a#b\n"
        "EMPTY=\n"
        "EMPTY_NOTE= # nothing\n"
        "export EXPORTED=1\n"
        "TWICE=1\nTWICE=2\n"
        "not a setting\n"
    )
    assert env["ASSISTANT_RATE_LIMIT"] == "6/minute;60/day"
    assert env["EVIL"] == f"$(touch {marker})"
    assert not marker.exists()
    assert (env["QUOTED"], env["SINGLE"]) == ("a b # c", "$HOME")
    assert (env["COMMENTED"], env["HASH"], env["EMPTY"], env["EMPTY_NOTE"]) == ("value", "a#b", "", "")
    assert (env["EXPORTED"], env["TWICE"]) == ("1", "2")


def test_env_example_lists_every_alert_setting_switched_off():
    env = wd.load_env(ROOT / ".env.example")
    used = set(wd.re.findall(r"ALERT_[A-Z_]*[A-Z]", SCRIPT.read_text(encoding="utf-8")))
    assert {key for key in env if key.startswith("ALERT_")} == used
    assert not any(env[key] for key in used)
    assert wd.active_channels(env) == ([], [])


def test_env_example_parses_and_bad_values_fall_back():
    assert wd.load_env(ROOT / ".env.example")["POSTGRES_DB"] == "hisse_analizi"
    env = {"N": "abc", "T": "25:99", "B": "off"}
    assert wd.env_float(env, "N", 7) == 7
    assert wd.env_time(env, "T", "18:40") == time(18, 40)
    assert wd.env_bool(env, "B", True) is False


# ---------------------------------------------------------------------------
# Job limits
# ---------------------------------------------------------------------------

def rule(job: str, env: dict[str, str] | None = None) -> Any:
    return next(r for r in wd.job_rules(env or {}) if r.job == job)


def job(name: str, now: datetime, last_ok: datetime | None, recent: list[Any] | None = None, **env: str) -> str | None:
    row = {"last_ok": last_ok.timestamp() if last_ok else None, "recent": recent or []}
    return wd.evaluate_job(rule(name, env), row, now, LONG_AGO).problem


def test_every_known_job_has_a_rule():
    assert {r.job for r in wd.job_rules({})} == set(KNOWN_JOBS)


def test_default_schedules_match_the_app_settings():
    """The script cannot import src.core.config on the host, so its defaults are copies."""
    fields = Settings.model_fields
    env = {name.upper(): str(info.default) for name, info in fields.items()}
    copied, actual = wd.job_rules({}), wd.job_rules(env)
    assert [r.job for r in copied] == [r.job for r in actual]
    start = tr(FRIDAY, "00:00")
    for hour in range(0, 24 * 4):
        now = start + timedelta(hours=hour, minutes=7)
        for ours, theirs in zip(copied, actual, strict=True):
            assert ours.needed_since(now) == theirs.needed_since(now), ours.job
    assert fields["worker_heartbeat_path"].default == "/tmp/hisse-worker-heartbeat"
    assert fields["worker_heartbeat_interval_seconds"].default == 30
    assert fields["max_consecutive_failures"].default == 5


def test_disabled_workers_are_not_checked():
    off = {
        "NEWS_POLL_ENABLED": "false", "REFERENCE_WORKER_ENABLED": "0", "FUNDAMENTALS_WORKER_ENABLED": "no",
        "QUALITY_WORKER_ENABLED": "off", "MARKET_BACKFILL_ENABLED": "False",
    }
    left = {r.job for r in wd.job_rules(off)}
    assert left == {
        "market.quotes", "market.bars.daily", "market.bars.reconcile", "market.accuracy",
        "macro.rates", "macro.inflation", "macro.fx",
    }


@pytest.mark.parametrize("day, hhmm", [
    (SATURDAY, "12:00"), (SUNDAY, "19:30"), (SUNDAY, "23:59"), (NEXT_MONDAY, "09:00"), (NEXT_MONDAY, "18:45"),
])
def test_market_jobs_are_quiet_over_the_weekend(day, hhmm):
    now = tr(day, hhmm)
    assert job("market.bars.daily", now, tr(FRIDAY, "18:44")) is None
    assert job("market.bars.reconcile", now, tr(FRIDAY, "20:20")) is None
    assert job("market.accuracy", now, tr(FRIDAY, "20:05")) is None


def test_market_daily_job_missed_after_its_grace():
    assert job("market.bars.daily", tr(MONDAY, "20:39"), tr("2026-12-11", "18:44")) is None
    assert job("market.bars.daily", tr(MONDAY, "20:41"), tr("2026-12-11", "18:44")) == "en son 3 gün önce tamamlandı"
    # Friday's run missing is still reported on Sunday.
    assert job("market.bars.daily", tr(SUNDAY, "12:00"), tr("2026-12-17", "18:44"))


@pytest.mark.parametrize("now, last_ok, stale", [
    (tr(MONDAY, "10:10"), tr("2026-12-11", "18:31"), False),  # session just opened
    (tr(MONDAY, "10:16"), tr("2026-12-11", "18:31"), True),
    (tr(MONDAY, "14:00"), tr(MONDAY, "13:45"), False),
    (tr(MONDAY, "14:00"), tr(MONDAY, "13:35"), True),
    (tr(MONDAY, "23:00"), tr(MONDAY, "18:19"), False),
    (tr(MONDAY, "23:00"), tr(MONDAY, "15:00"), True),
    (tr(SUNDAY, "12:00"), tr(FRIDAY, "18:31"), False),
    (tr(NEXT_MONDAY, "08:00"), tr(FRIDAY, "18:31"), False),
    (tr(SUNDAY, "12:00"), tr(FRIDAY, "12:00"), True),
])
def test_quotes_are_only_expected_during_the_session(now, last_ok, stale):
    assert (job("market.quotes", now, last_ok) is not None) is stale


def test_quote_window_follows_env():
    late = {"MARKET_SESSION_OPEN": "12:00"}
    assert job("market.quotes", tr(MONDAY, "11:00"), tr("2026-12-11", "18:31"), **late) is None


@pytest.mark.parametrize("name, hours, stale", [
    ("macro.rates", 24, False), ("macro.rates", 27, True),
    ("macro.inflation", 48, False), ("macro.inflation", 51, True),
    ("universe.sync", 25, False), ("universe.sync", 29, True),
    ("news", 5, False), ("news", 7, True),
    ("quality.daily", 25, False), ("quality.daily", 31, True),
    ("fundamentals.statements", 90, False), ("fundamentals.statements", 97, True),
    ("reference.company", 24 * 7.5, False), ("reference.company", 24 * 8.5, True),
    ("market.bars.backfill", 2, False), ("market.bars.backfill", 7, True),
])
def test_age_limits(name, hours, stale):
    assert (job(name, NOON, NOON - timedelta(hours=hours)) is not None) is stale


def runs(*statuses: str, started: datetime = NOON - timedelta(minutes=5)) -> list[dict[str, Any]]:
    return [{"status": status, "started": started.timestamp()} for status in statuses]


def test_repeated_failures():
    recently = NOON - timedelta(hours=2)
    assert job("macro.rates", NOON, recently, runs("failed", "failed", "ok")) is None
    assert job("macro.rates", NOON, recently, runs("failed", "failed", "failed")) == "son 3 denemenin hepsi başarısız oldu"
    assert job("macro.rates", NOON, recently, runs("running", "failed", "failed", "failed"))
    # Rate-limited news runs are routine; only their age counts.
    assert job("news", NOON, recently, runs(*["failed"] * 11)) is None


def test_stuck_run_uses_only_the_newest_row():
    old = NOON - timedelta(hours=4)
    assert job("macro.fx", NOON, NOON - timedelta(hours=5), runs("running", started=old)) == "4 saat önce başladı ve bitmedi"
    assert job("macro.fx", NOON, NOON - timedelta(hours=1), runs("ok", "running", started=old)) is None
    assert job("macro.fx", NOON, NOON - timedelta(hours=5), runs("running")) is None


def test_never_run_job_gets_its_full_limit_first():
    new = wd.evaluate_job(rule("macro.rates"), None, NOON, NOON - timedelta(hours=1))
    old = wd.evaluate_job(rule("macro.rates"), None, NOON, NOON - timedelta(hours=27))
    assert new.ok
    assert old.problem == "henüz hiç tamamlanmadı"


# ---------------------------------------------------------------------------
# Sources, quality, holidays
# ---------------------------------------------------------------------------

def source(**row: Any) -> str | None:
    return wd.evaluate_source({"code": "kap", **row}, NOON, 5, LONG_AGO).problem


def test_kap_source():
    fresh = (NOON - timedelta(minutes=2)).timestamp()
    assert source(failures=0, last_ok=fresh) is None
    assert source(failures=4, last_ok=fresh) is None
    assert source(failures=5, last_ok=fresh) == "üst üste 5 kez alınamadı, en son 2 dakika önce alındı"
    assert source(failures=0, last_ok=(NOON - timedelta(hours=3)).timestamp()) == "en son 3 saat önce alındı"
    assert source(failures=None, last_ok=None) == "henüz hiç alınamadı"


def test_quality_is_one_finding_per_check():
    findings = wd.evaluate_quality([
        {"check": "integrity.stale_active_companies", "subject": "AAA"},
        {"check": "integrity.stale_active_companies", "subject": "BBB"},
        {"check": "freshness.quotes", "subject": "quotes"},
    ])
    assert [(f.key, f.problem) for f in findings] == [
        ("quality.freshness.quotes", "son kontrolde sorun bulundu"),
        ("quality.integrity.stale_active_companies", "son kontrolde sorun bulundu (2 kayıt)"),
    ]


def test_quality_labels_cover_the_daily_checks():
    assert set(wd.QUALITY_LABELS) == set(CHECK_NAMES) - {"ingestion.health", "calendar"}


def test_closed_and_half_days_come_from_the_stored_calendar():
    days = wd.SessionDays.from_audit({"closed_days": ["2026-10-29"], "half_days": ["2026-10-28"]})
    rules = {r.job: r for r in wd.job_rules({}, days)}
    # Thursday the 29th is closed: Wednesday's runs are still the latest ones that were due.
    assert rules["market.bars.daily"].needed_since(tr("2026-10-29", "22:00")) == tr("2026-10-28", "18:40")
    assert rules["market.quotes"].needed_since(tr("2026-10-29", "15:00")) == tr("2026-10-28", "12:30")
    assert rules["market.quotes"].needed_since(tr("2026-10-28", "16:00")) == tr("2026-10-28", "12:30")
    assert rules["market.quotes"].needed_since(tr("2026-10-30", "12:00")) == tr("2026-10-30", "11:40")
    # Without a stored calendar only weekends are known.
    assert wd.SessionDays.from_audit({}) == wd.SessionDays()


def calendar_audit(now: datetime, **failed: str) -> dict[str, Any]:
    names = ("official_table", "notices", "unread_notice", "coverage", "sources", "trading")
    return {"checked_at": now.isoformat(), "closed_days": [], "half_days": [], "results": [
        {"check_name": f"calendar.{n}", "status": "fail" if n in failed else "pass", "details": {"note": failed.get(n)}}
        for n in names
    ]}


def test_calendar_audit_becomes_findings():
    def failing(stored: Any) -> dict[str, str]:
        return {f.key: f.problem for f in wd.evaluate_calendar(stored, NOON) if not f.ok}

    assert failing(calendar_audit(NOON)) == {}
    assert failing(calendar_audit(NOON, trading="Borsa kapalı görünüyor")) == {"calendar.trading": "Borsa kapalı görünüyor"}
    assert failing(None) == {"calendar.audit": "henüz hiç güncellenmedi"}
    assert failing(calendar_audit(NOON - timedelta(hours=1))) == {"calendar.audit": "en son 60 dakika önce güncellendi"}


# ---------------------------------------------------------------------------
# Heartbeat: evaluator and compose healthcheck against run_workers
# ---------------------------------------------------------------------------

HEARTBEATS = [
    (5, {"market": "running", "news": "stopped"}, True),
    (45, {"market": "running"}, True),  # room for a slow process start in the compose test
    (100, {"market": "running"}, False),
    (5, {"market": "crashed", "news": "running"}, False),
    (-60, {"market": "running"}, False),
]


@pytest.mark.parametrize("age, loops, healthy", HEARTBEATS)
def test_heartbeat_agrees_with_the_worker(tmp_path, age, loops, healthy):
    path = tmp_path / "beat"
    run_workers.write_heartbeat(path, loops=loops, now=NOON - timedelta(seconds=age))
    assert run_workers.check_heartbeat(path, max_age_seconds=90, now=NOON.timestamp()) is healthy
    assert wd.evaluate_heartbeat(path.read_text(), NOON, 30).ok is healthy


@pytest.mark.parametrize("raw", [None, "", "{not-json", "[]", '{"loops": {}}'])
def test_unreadable_heartbeat_is_a_problem(raw):
    assert not wd.evaluate_heartbeat(raw, NOON, 30).ok


def compose_healthcheck() -> list[str]:
    yaml = pytest.importorskip("yaml")
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    test = services["worker"]["healthcheck"]["test"]
    assert test[:2] == ["CMD", "python"]
    assert "$" not in test[-1]  # compose would interpolate it
    return [sys.executable, *test[2:]]


@pytest.mark.parametrize("age, loops, healthy", HEARTBEATS)
def test_compose_healthcheck_agrees_with_the_worker(tmp_path, age, loops, healthy):
    path = tmp_path / "beat"
    moment = datetime.now(timezone.utc) - timedelta(seconds=age)
    run_workers.write_heartbeat(path, loops=loops, now=moment)
    env = {"PATH": os.environ["PATH"], "WORKER_HEARTBEAT_PATH": str(path)}
    done = subprocess.run(compose_healthcheck(), env=env, cwd=tmp_path, check=False)
    assert (done.returncode == 0) is healthy


def test_compose_healthcheck_edge_cases(tmp_path):
    def code(**env: str) -> int:
        full = {"PATH": os.environ["PATH"], **env}
        return subprocess.run(compose_healthcheck(), env=full, stderr=subprocess.DEVNULL, check=False).returncode

    assert code(WORKER_HEARTBEAT_PATH=str(tmp_path / "missing")) != 0
    assert code(WORKER_HEARTBEAT_PATH="") == 0  # heartbeat switched off
    path = tmp_path / "beat"
    run_workers.write_heartbeat(path, loops={}, now=datetime.now(timezone.utc) - timedelta(seconds=120))
    assert code(WORKER_HEARTBEAT_PATH=str(path)) != 0
    assert code(WORKER_HEARTBEAT_PATH=str(path), WORKER_HEARTBEAT_INTERVAL_SECONDS="60") == 0
    default = Settings.model_fields["worker_heartbeat_path"].default
    assert f'"{default}"' in compose_healthcheck()[-1]


# ---------------------------------------------------------------------------
# Disk and backup
# ---------------------------------------------------------------------------

def test_disk_levels_and_hysteresis():
    assert wd.evaluate_disk(84, 10, alerting=False).ok
    assert wd.evaluate_disk(86, 10, alerting=False).level == 1
    assert wd.evaluate_disk(94, 10, alerting=False).level == 2
    assert not wd.evaluate_disk(84, 10, alerting=True).ok
    assert wd.evaluate_disk(82, 10, alerting=True).ok
    assert "dosya sayısı" in wd.evaluate_disk(20, 90, alerting=False).problem


def test_disk_usage_reads_real_file_systems(tmp_path):
    space, inodes = wd.disk_usage([tmp_path, tmp_path / "missing"])
    assert 0 < space <= 100 and 0 <= inodes <= 100


def backup_status(**overrides: Any) -> dict[str, Any]:
    recent = (NOON - timedelta(hours=8)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "version": 1, "finished_at": recent, "ok": True, "failed_stage": None, "file": "x.sql.gz", "bytes": 1,
        "sha256": "0", "last_local_success": recent, "last_offsite_success": None, "last_verify_success": None,
        "offsite_configured": False, "verify_mode": "off", **overrides,
    }


def backup_problems(status: dict[str, Any] | None, newest: datetime | None = None, since: datetime = LONG_AGO) -> dict[str, str]:
    return {f.key: f.problem for f in wd.evaluate_backup(status, newest, NOON, since) if not f.ok}


def test_backup_checks_only_what_is_configured():
    old = (NOON - timedelta(days=9)).isoformat()
    assert backup_problems(backup_status()) == {}
    assert backup_problems(backup_status(last_local_success=(NOON - timedelta(hours=27)).isoformat())) == {
        "backup.local": "en son 27 saat önce tamamlandı"
    }
    assert backup_problems(backup_status(offsite_configured=True)) == {"backup.offsite": "henüz hiç tamamlanmadı"}
    assert set(backup_problems(backup_status(verify_mode="weekly", last_verify_success=old))) == {"backup.verify"}
    week = (NOON - timedelta(days=7)).isoformat()
    assert backup_problems(backup_status(verify_mode="weekly", last_verify_success=week)) == {}
    # Freshly configured: nothing to complain about yet.
    assert backup_problems(backup_status(offsite_configured=True), since=NOON - timedelta(hours=1)) == {}


def test_failed_backup_names_the_stage():
    assert backup_problems(backup_status(ok=False, failed_stage="upload")) == {
        "backup.run": "yedek sunucu dışına gönderilemedi"
    }
    assert backup_problems(backup_status(ok=False, failed_stage="new-stage")) == {"backup.run": "hatayla bitti"}


def test_backup_without_a_status_file_uses_the_newest_dump(tmp_path):
    assert wd.read_backup(tmp_path / "missing") == (None, None)
    dump = tmp_path / "hisse_analizi-20261216-043000.sql.gz"
    dump.write_bytes(b"x")
    os.utime(dump, (NOON.timestamp() - 3600,) * 2)
    status, newest = wd.read_backup(tmp_path)
    assert backup_problems(status, newest) == {}
    assert backup_problems(None, NOON - timedelta(hours=30)) == {"backup.local": "en son 30 saat önce tamamlandı"}
    assert backup_problems(None) == {"backup.local": "henüz hiç tamamlanmadı"}
    (tmp_path / "status.json").write_text(json.dumps(backup_status()), encoding="utf-8")
    assert wd.read_backup(tmp_path)[0]["ok"] is True


# ---------------------------------------------------------------------------
# One round against a fake stack
# ---------------------------------------------------------------------------

class FakeStack:
    """Answers the watchdog's commands; ``down`` names the parts that fail."""

    def __init__(self, now: datetime = NOON) -> None:
        self.now = now
        self.down: set[str] = set()
        self.calls: list[list[str]] = []
        self.records: dict[str, Any] = {
            "jobs": {name: {"last_ok": now.timestamp() - 60, "recent": []} for name in KNOWN_JOBS},
            "sources": [{"code": "kap", "failures": 0, "last_ok": now.timestamp() - 60},
                        {"code": "price", "failures": 99, "last_ok": None}],
            "quality": [], "failed_notifications": 0, "calendar": calendar_audit(now),
        }
        self.container = ("c1", 0, "2026-12-01T08:00:00.123456789Z")

    def __call__(self, args: Any) -> tuple[int, str]:
        args = list(args)
        self.calls.append(args)
        if "version" in args:
            part, out = "docker", "28.0"
        elif "SELECT 1" in args:
            part, out = "db", "1"
        elif "psql" in args:
            part, out = "query", json.dumps(self.records)
        elif "app" in args:
            part, out = "api", ""
        elif "ps" in args:
            part, out = "ps", f"{self.container[0]}\n"
        elif "inspect" in args:
            part, out = "ps", " ".join(map(str, self.container)) + "\n"
        else:
            part, out = "worker", json.dumps({"epoch": self.now.timestamp() - 5, "loops": {"market": "running"}})
        return (1, "") if part in self.down or "docker" in self.down else (0, out)


def context(stack: FakeStack, tmp_path: Path, state: dict[str, Any] | None = None, now: datetime = NOON, **env: str) -> Any:
    (tmp_path / "status.json").write_text(
        json.dumps(backup_status(last_local_success=(now - timedelta(hours=8)).isoformat())), encoding="utf-8"
    )
    return wd.Context(
        env={"DOMAIN": "hisse.example.com", **env}, now=now, run=stack,
        state=state if state is not None else {"created_at": LONG_AGO.timestamp(), "keys": {}},
        backup_dir=tmp_path, fetch_site=lambda url: "dışarıdan açılmıyor" if "site" in stack.down else None,
        disk_usage=lambda paths: (50.0, 10.0), clock=lambda: stack.now, control=FakeControl(),
    )


def problems(report: Any) -> set[str]:
    return {f.key for f in report.findings if not f.ok and not report.is_held(f.key)}


def test_healthy_stack_has_no_problems(tmp_path):
    result = wd.collect(context(FakeStack(), tmp_path))
    assert problems(result) == set()
    assert result.held == []
    assert {"docker", "db.ready", "api.ready", "site.public", "worker.heartbeat", "worker.restarts", "job.news", "poll.kap", "disk",
            "backup.local", "notifications"} <= {f.key for f in result.findings}
    assert "poll.price" not in {f.key for f in result.findings}  # covered by its job


@pytest.mark.parametrize("down, reported", [
    ({"docker"}, {"docker"}),
    ({"db", "api", "query", "worker", "site"}, {"db.ready"}),
    ({"api", "site"}, {"api.ready"}),
    ({"site"}, {"site.public"}),
    ({"worker"}, {"worker.heartbeat"}),
    ({"query"}, {"db.query"}),
])
def test_only_the_root_cause_is_reported(tmp_path, down, reported):
    stack = FakeStack()
    stack.down = down
    stack.records["jobs"] = {name: {"last_ok": LONG_AGO.timestamp(), "recent": []} for name in KNOWN_JOBS}
    if down & {"api", "site"} and "db" not in down:
        stack.records = FakeStack().records
    assert problems(wd.collect(context(stack, tmp_path))) == reported


def test_database_outage_keeps_dependents_frozen(tmp_path):
    """No recovery message, no new alert and no reminder for held checks."""
    state = {"created_at": 0, "keys": {
        "job.news": {"since": 0, "fails": 9, "level": 1, "last_notified": 1, "label": "Haber toplama"},
        "quality.freshness.quotes": {"since": 0, "fails": 9, "level": 1, "last_notified": 1, "label": "x"},
    }}
    stack = FakeStack()
    stack.down = {"db"}
    ctx = context(stack, tmp_path, state)
    batch = wd.advance(state["keys"], wd.collect(ctx), NOON)
    assert not batch
    assert state["keys"]["job.news"]["fails"] == 9
    assert "quality.freshness.quotes" in state["keys"]


def test_jobs_get_time_to_catch_up_after_an_outage(tmp_path):
    stack = FakeStack()
    stack.records["jobs"]["market.quotes"]["last_ok"] = (NOON - timedelta(hours=2)).timestamp()
    state = {"created_at": 0, "keys": {}, "root_down_at": (NOON - timedelta(minutes=5)).timestamp()}
    assert problems(wd.collect(context(stack, tmp_path, state))) == set()
    state["root_down_at"] = (NOON - timedelta(minutes=31)).timestamp()
    assert problems(wd.collect(context(stack, tmp_path, state))) == {"job.market.quotes"}


class Rounds:
    """Rounds every five minutes with a kept state and every message accepted."""

    def __init__(self, stack: FakeStack, tmp_path: Path, **env: str) -> None:
        self.stack, self.tmp_path, self.env, self.now = stack, tmp_path, env, NOON
        self.state: dict[str, Any] = {"created_at": LONG_AGO.timestamp(), "keys": {}}
        self.new: list[tuple[datetime, str]] = []
        self.messages = 0

    def go(self, down: set[str], minutes: int = 5) -> set[str]:
        self.stack.down, self.stack.now = down, self.now
        result = wd.collect(context(self.stack, self.tmp_path, self.state, self.now, **self.env))
        batch = wd.advance(self.state["keys"], result, self.now)
        batch.commit(self.state["keys"], self.now)
        self.new += [(self.now, f.key) for f in batch.new]
        self.messages += bool(batch)
        self.state["last_round_at"] = self.now.timestamp()
        self.now += timedelta(minutes=minutes)
        return {f.key for f in batch.new}


def broken_jobs() -> FakeStack:
    stack = FakeStack()
    stack.records["jobs"]["market.quotes"]["last_ok"] = (NOON - timedelta(hours=2)).timestamp()
    stack.records["sources"][0]["failures"] = 50
    return stack


@pytest.mark.parametrize("root", ["docker", "db", "worker"])
def test_a_single_failed_probe_does_not_silence_the_jobs(tmp_path, root):
    rounds = Rounds(broken_jobs(), tmp_path)
    assert rounds.go({root}) == set()  # held in this very round
    assert {"job.market.quotes", "poll.kap"} <= rounds.go(set())
    for n in range(20):
        rounds.go({root} if n % 5 == 0 else set())
    assert [key for _, key in rounds.new].count("poll.kap") == 1


@pytest.mark.parametrize("root", ["db", "worker"])
def test_a_root_cause_that_keeps_coming_back_holds_the_jobs_for_two_hours_at_most(tmp_path, root):
    rounds = Rounds(broken_jobs(), tmp_path)
    for n in range(36):
        rounds.go({root} if n % 3 < 2 else set())
    first = next(at for at, key in rounds.new if key == "poll.kap")
    assert timedelta(hours=2) <= first - NOON <= timedelta(hours=2, minutes=20)


def test_an_ignored_root_cause_does_not_hide_the_jobs_for_good(tmp_path):
    rounds = Rounds(broken_jobs(), tmp_path, ALERT_IGNORE="worker.heartbeat")
    for _ in range(30):
        rounds.go({"worker"})
    assert "poll.kap" in {key for _, key in rounds.new}


def test_a_long_database_outage_still_leaves_time_to_catch_up(tmp_path):
    rounds = Rounds(broken_jobs(), tmp_path)
    for _ in range(36):
        rounds.go({"db"})
    for _ in range(5):
        assert rounds.go(set()) == set()
    assert "poll.kap" in rounds.go(set())


def test_jobs_get_time_to_catch_up_after_the_host_was_off(tmp_path):
    rounds = Rounds(broken_jobs(), tmp_path)
    rounds.stack.records = FakeStack().records
    rounds.go(set(), minutes=180)
    rounds.stack.records = broken_jobs().records
    for _ in range(6):
        assert rounds.go(set()) == set()
    assert rounds.go(set())


def test_rare_rounds_do_not_hold_the_jobs_for_good(tmp_path):
    """A cron line that runs hourly makes every round look like the first after an outage."""
    rounds = Rounds(broken_jobs(), tmp_path)
    for _ in range(4):
        rounds.go(set(), minutes=60)
    assert "poll.kap" in {key for _, key in rounds.new}


def restarts(state: dict[str, Any], minutes: int, container: str, count: int, started_ago: int = 1) -> str | None:
    now = NOON + timedelta(minutes=minutes)
    started = (now - timedelta(minutes=started_ago)).astimezone(timezone.utc)
    return wd.evaluate_restarts(f"{container} {count} {started:%Y-%m-%dT%H:%M:%S}.123456789Z\n", state, now).problem


def test_worker_that_keeps_restarting_is_reported():
    state: dict[str, Any] = {}
    assert restarts(state, 0, "c1", 40) is None  # an old total says nothing about now
    assert restarts(state, 5, "c1", 41) is None
    assert restarts(state, 10, "c1", 42) is None
    assert restarts(state, 15, "c1", 43) == "son bir saatte 3 kez yeniden başladı"
    assert restarts(state, 60, "c1", 43, 45) == "son bir saatte 3 kez yeniden başladı"
    assert restarts(state, 80, "c1", 43, 65) is None
    assert len(state["worker_restarts"]["samples"]) <= 13


def test_slow_restarts_and_deployments_are_not_a_crash_loop():
    state: dict[str, Any] = {}
    for n in range(20):
        assert restarts(state, 30 * n, "c1", n) is None
    assert restarts(state, 600, "c2", 0) is None  # deployed: a new container
    assert restarts(state, 605, "c2", 1) is None
    assert restarts(state, 610, "c2", 0) is None  # restarted by hand: Docker resets the count
    # The new version crashes from the start.
    assert restarts(state, 615, "c3", 6) == "son bir saatte 6 kez yeniden başladı"
    assert restarts(state, 620, "c4", 6, started_ago=90) is None


def test_crash_loop_is_seen_although_the_heartbeat_looks_healthy(tmp_path):
    rounds = Rounds(FakeStack(), tmp_path)
    for n in range(4):
        rounds.stack.container = ("c1", n, "2026-12-16T08:59:00Z")
        rounds.go(set())
    assert [key for _, key in rounds.new] == ["worker.restarts"]


def test_unreadable_restart_count_changes_nothing(tmp_path):
    entry = {"since": 0, "fails": 3, "level": 1, "last_notified": NOON.timestamp(), "label": "x"}
    state = {"created_at": 0, "keys": {"worker.restarts": dict(entry)}}
    for container in [("", "", ""), ("c1", "many", "x")]:
        stack = FakeStack()
        stack.container = container
        result = wd.collect(context(stack, tmp_path, state))
        assert problems(result) == set() and result.is_held("worker.restarts")
        assert not wd.advance(state["keys"], result, NOON)
    assert state["keys"]["worker.restarts"] == entry


def test_restarts_during_a_database_outage_are_not_reported_afterwards(tmp_path):
    rounds = Rounds(FakeStack(), tmp_path)
    rounds.go(set())
    rounds.go({"db"})
    rounds.go({"db"})
    rounds.stack.container = ("c1", 9, "2026-12-16T09:14:00Z")
    rounds.go(set())
    assert [key for _, key in rounds.new] == ["db.ready"]


class FakeControl:
    """Stands in for scripts/check_market_calendar.py; ``silent`` names sources that do not answer."""

    SourceError = wd.control_test.SourceError
    HOLIDAY_PAGE = "page"

    def __init__(self) -> None:
        self.silent: set[str] = set()
        self.notices: list[str] = []
        self.days: list[str] = []

    def _answer(self, name: str, value: Any = None) -> Any:
        if name in self.silent:
            raise self.SourceError(name)
        return value

    def fetch_session(self, site: str) -> Any:
        assert site == "https://hisse.example.com"
        return self._answer("site", {})

    def fetch_notices(self, now: datetime) -> Any:
        return self._answer("kap")

    def compare_notices(self, rows: Any, session: Any, now: datetime) -> list[str]:
        return self.notices

    def fetch(self, url: str) -> Any:
        return self._answer("page")

    def official_days(self, html: Any) -> Any:
        return {}

    def compare_days(self, official: Any, session: Any, today: date) -> list[str]:
        return self.days


def test_a_missing_exchange_notice_is_reported_at_once(tmp_path):
    ctx = context(FakeStack(), tmp_path)
    ctx.control.notices = ["Borsa İstanbul duyurusu siteye işlenmedi: Piyasaların kapatılması"]
    assert problems(wd.collect(ctx)) == {"calendar.site_notices"}


def test_a_different_holiday_is_reported_once_the_site_had_time_to_follow(tmp_path):
    state: dict[str, Any] = {"created_at": LONG_AGO.timestamp(), "keys": {}}
    control, seen = FakeControl(), []
    control.days = ["12.03.2027: Borsa İstanbul'da kapalı, sitede açık"]
    for minutes in range(0, 125, 5):
        now = NOON + timedelta(minutes=minutes)
        ctx = context(FakeStack(now), tmp_path, state=state, now=now)
        ctx.control = control
        seen.append("calendar.site_days" in problems(wd.collect(ctx)))
    assert seen.index(True) * 5 == 80 and all(seen[16:])
    control.days = []
    now = NOON + timedelta(minutes=155)
    ctx = context(FakeStack(now), tmp_path, state=state, now=now)
    ctx.control = control
    assert problems(wd.collect(ctx)) == set()


def test_a_silent_source_neither_raises_nor_clears_an_alarm(tmp_path):
    ctx = context(FakeStack(), tmp_path)
    ctx.control.silent = {"kap", "page"}
    result = wd.collect(ctx)
    assert problems(result) == set() and result.is_held("calendar.site_notices")
    ctx.control.silent = {"site"}
    result = wd.collect(ctx)
    assert problems(result) == {"calendar.site"} and result.is_held("calendar.site_days")


def test_heartbeat_written_during_a_slow_round_is_fresh(tmp_path):
    ctx = context(FakeStack(NOON + timedelta(seconds=40)), tmp_path, now=NOON)
    assert problems(wd.collect(ctx)) == set()


def test_ignored_checks_disappear_silently(tmp_path):
    stack = FakeStack()
    stack.down = {"site"}
    state = {"created_at": 0, "keys": {"site.public": {"since": 0, "fails": 5, "level": 1, "last_notified": 1}}}
    ctx = context(stack, tmp_path, state, ALERT_IGNORE="site.*, job.news")
    result = wd.collect(ctx)
    assert not {"site.public", "job.news"} & {f.key for f in result.findings}
    assert not wd.advance(state["keys"], result, NOON)
    assert state["keys"] == {}


def test_a_crashing_check_is_reported_and_keeps_the_others(tmp_path, capsys):
    state = {"created_at": 0, "keys": {
        "disk": {"since": 0, "fails": 9, "level": 1, "last_notified": 1, "label": "Sunucu diski"},
        "job.news": {"since": 0, "fails": 9, "level": 1, "last_notified": NOON.timestamp(), "label": "Haber toplama"},
    }}
    stack = FakeStack()
    stack.records["jobs"] = [SECRET]  # not the expected shape
    result = wd.collect(context(stack, tmp_path, state))
    assert problems(result) == {"watchdog.stack"}
    for _ in range(wd.RECOVERY_ROUNDS):
        state["keys"].pop("watchdog.stack", None)  # reported from the second round on
        batch = wd.advance(state["keys"], result, NOON)
    assert batch.recovered == ["disk"] and not batch.new
    assert "job.news" in state["keys"]  # not reached: neither over nor forgotten
    assert SECRET not in capsys.readouterr().err

    def broken(paths: Any) -> tuple[float, float]:
        raise RuntimeError

    ctx = context(FakeStack(), tmp_path)
    ctx.disk_usage = broken
    result = wd.collect(ctx)
    assert problems(result) == {"watchdog.host"}
    assert "job.news" in {f.key for f in result.findings}


@pytest.mark.parametrize("domain", ["", "localhost", "https://a.b/c", "a.b;c"])
def test_site_is_checked_only_with_a_real_domain(tmp_path, domain):
    ctx = context(FakeStack(), tmp_path, DOMAIN=domain)
    assert "site.public" not in {f.key for f in wd.collect(ctx).findings}


def test_commands_use_the_configured_docker_and_database(tmp_path):
    stack = FakeStack()
    ctx = context(stack, tmp_path, POSTGRES_USER="u", POSTGRES_DB="d")
    ctx.docker = ["sudo", "-n", "docker"]
    wd.collect(ctx)
    assert all(call[:3] == ["sudo", "-n", "docker"] for call in stack.calls)
    psql = next(call for call in stack.calls if "psql" in call)
    assert psql[psql.index("-U") + 1] == "u" and psql[psql.index("-d") + 1] == "d"


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------

def step(keys: dict[str, Any], now: datetime, *findings: Any, held: tuple[str, ...] = (), sent: bool = True) -> tuple[int, int, int]:
    batch = wd.advance(keys, report(*findings, held=held), now)
    if sent:
        batch.commit(keys, now)
    return len(batch.new), len(batch.reminders), len(batch.recovered)


def test_alert_once_then_remind_daily_then_recover():
    keys: dict[str, Any] = {}
    assert step(keys, NOON, finding()) == (1, 0, 0)
    assert step(keys, NOON + timedelta(minutes=5), finding()) == (0, 0, 0)
    assert step(keys, NOON + timedelta(hours=23), finding()) == (0, 0, 0)
    assert step(keys, NOON + timedelta(hours=24), finding()) == (0, 1, 0)
    assert step(keys, NOON + timedelta(hours=25), finding()) == (0, 0, 0)
    assert step(keys, NOON + timedelta(hours=26), finding(problem=None)) == (0, 0, 0)
    assert step(keys, NOON + timedelta(hours=26), finding(problem=None)) == (0, 0, 0)
    assert step(keys, NOON + timedelta(hours=26), finding(problem=None)) == (0, 0, 1)
    assert keys == {}
    assert step(keys, NOON + timedelta(hours=27), finding(problem=None)) == (0, 0, 0)


def test_flapping_check_is_one_problem(tmp_path):
    rounds = Rounds(FakeStack(), tmp_path)
    for n in range(12 * 24):
        rounds.stack.records["sources"][0]["last_ok"] = rounds.now.timestamp()
        for row in rounds.stack.records["jobs"].values():
            row["last_ok"] = rounds.now.timestamp()
        rounds.stack.records["calendar"] = calendar_audit(rounds.now)
        rounds.go({"site"} if n % 3 < 2 else set())
    assert rounds.messages == 1
    keys: dict[str, Any] = {}
    seen = [step(keys, NOON + timedelta(minutes=5 * n), finding(problem=None if n % 3 else "x")) for n in range(280)]
    assert [s for s in seen if s != (0, 0, 0)] == [(1, 0, 0)]


def test_threshold_and_silent_blip():
    keys: dict[str, Any] = {}
    assert step(keys, NOON, finding(threshold=2)) == (0, 0, 0)
    assert step(keys, NOON, finding(problem=None, threshold=2)) == (0, 0, 0)  # never announced, no recovery
    assert step(keys, NOON, finding(threshold=2)) == (0, 0, 0)
    assert step(keys, NOON, finding(threshold=2)) == (1, 0, 0)


def test_failed_delivery_is_retried():
    keys: dict[str, Any] = {}
    assert step(keys, NOON, finding(), sent=False) == (1, 0, 0)
    assert step(keys, NOON, finding()) == (1, 0, 0)
    for _ in range(wd.RECOVERY_ROUNDS - 1):
        assert step(keys, NOON, finding(problem=None)) == (0, 0, 0)
    assert step(keys, NOON, finding(problem=None), sent=False) == (0, 0, 1)
    assert step(keys, NOON, finding(problem=None)) == (0, 0, 1)
    assert step(keys, NOON, finding(problem=None)) == (0, 0, 0)


def test_undelivered_alert_that_resolves_is_dropped():
    keys: dict[str, Any] = {}
    step(keys, NOON, finding(), sent=False)
    assert step(keys, NOON, finding(problem=None)) == (0, 0, 0)
    assert keys == {}


def test_getting_worse_is_announced_again():
    keys: dict[str, Any] = {}
    assert step(keys, NOON, finding(level=1)) == (1, 0, 0)
    assert step(keys, NOON, finding(level=2)) == (1, 0, 0)
    assert step(keys, NOON, finding(level=1)) == (0, 0, 0)
    assert step(keys, NOON, finding(level=2)) == (0, 0, 0)


def test_missing_quality_finding_means_it_passed():
    keys: dict[str, Any] = {}
    step(keys, NOON, finding("quality.freshness.quotes"), finding("job.news"))
    assert step(keys, NOON, held=("quality.*", "job.*")) == (0, 0, 0)
    assert len(keys) == 2
    assert step(keys, NOON) == (0, 0, 0)  # job.news was switched off: no message
    assert list(keys) == ["quality.freshness.quotes"]
    assert step(keys, NOON) == (0, 0, 0)
    assert step(keys, NOON) == (0, 0, 1)
    assert keys == {}


def test_message_is_short_turkish_text():
    keys: dict[str, Any] = {}
    step(keys, NOON - timedelta(days=2), finding("job.news"), finding("job.x"))
    for minutes in (10, 5):
        now = NOON - timedelta(minutes=minutes)
        assert not wd.advance(keys, report(finding("job.x", None), held=("job.news",)), now)
    batch = wd.advance(keys, report(finding("disk"), finding("job.news"), finding("job.x", None)), NOON)
    title, body = wd.compose_message(batch, keys, NOON)
    assert title == "Hisse Analizi: 1 yeni sorun"
    assert body == (
        "Yeni sorun\n- Veritabanı: yanıt vermiyor\n\n"
        "Hâlâ sürüyor\n- Veritabanı: yanıt vermiyor (sorun 2 gün önce başladı)\n\n"
        "Düzeldi\n- Veritabanı (47 saat sürdü)"
    )


def test_long_message_is_cut_at_a_line():
    many = [finding(f"job.{n}", "çok uzun bir açıklama " * 5) for n in range(100)]
    keys: dict[str, Any] = {}
    batch = wd.advance(keys, report(*many), NOON)
    _, body = wd.compose_message(batch, keys, NOON)
    assert len(body.encode()) < 3600
    assert body.splitlines()[-1] == f"Ve {100 - body.count('- Veritabanı')} konu daha."


# ---------------------------------------------------------------------------
# State file
# ---------------------------------------------------------------------------

def test_state_round_trip(tmp_path):
    path = tmp_path / "state.json"
    state = wd.load_state(path, NOON)
    step(state["keys"], NOON, finding())
    assert wd.save_state(path, state)
    assert wd.load_state(path, NOON + timedelta(days=1)) == state
    assert os.listdir(tmp_path) == ["state.json"]


@pytest.mark.parametrize("raw", ["", "{", "[]", "null", '{"keys": []}', '{"keys": {"a": {}}}', '{"keys": {"a": 1}}'])
def test_corrupt_state_starts_over(tmp_path, capsys, raw):
    path = tmp_path / "state.json"
    path.write_text(raw, encoding="utf-8")
    assert wd.load_state(path, NOON)["keys"] == {}
    assert "baştan başlanıyor" in capsys.readouterr().err


def test_unwritable_state_alerts_at_once_but_only_hourly(tmp_path, capsys):
    path = tmp_path / "missing" / "state.json"
    stack = FakeStack()
    stack.down = {"db"}
    assert wd.run_round(context(stack, tmp_path), path, dry_run=False) == 0
    assert "Veritabanı: yanıt vermiyor" in capsys.readouterr().out
    later = NOON + timedelta(minutes=20)
    assert wd.run_round(context(stack, tmp_path, now=later), path, dry_run=False) == 0
    assert capsys.readouterr().out == ""


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------

@pytest.fixture
def server():
    """Local HTTP server recording requests; paths containing "fail" / "move" misbehave."""
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append({"method": self.command, "path": self.path, "headers": dict(self.headers), "body": body})
            if "move" in self.path:
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
            else:
                self.send_response(500 if "fail" in self.path else 200)
            self.end_headers()

        do_GET = do_POST = _answer

        def log_message(self, *args: Any) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", seen
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_http_channels(server, monkeypatch):
    base, seen = server
    monkeypatch.setattr(wd, "TELEGRAM_API", base)
    env = {
        "ALERT_WEBHOOK_URL": f"{base}/hook", "ALERT_NTFY_URL": f"{base}/topic", "ALERT_NTFY_TOKEN": SECRET,
        "ALERT_TELEGRAM_BOT_TOKEN": SECRET, "ALERT_TELEGRAM_CHAT_ID": "42",
    }
    channels, incomplete = wd.active_channels(env)
    assert incomplete == []
    assert wd.deliver(env, channels, "Başlık ığüş", "Gövde", urgent=True) == {
        "webhook": None, "ntfy": None, "telegram": None
    }
    hook, ntfy, telegram = seen
    assert json.loads(hook["body"])["text"] == "Başlık ığüş\n\nGövde"
    assert ntfy["body"].decode() == "Gövde"
    assert ntfy["headers"]["Authorization"] == f"Bearer {SECRET}"
    assert ntfy["headers"]["Title"].startswith("=?UTF-8?B?")
    assert ntfy["headers"]["Priority"] == "high"
    assert telegram["path"] == f"/bot{SECRET}/sendMessage"
    assert json.loads(telegram["body"])["chat_id"] == "42"


def test_channel_errors_never_contain_the_address(server):
    base, seen = server
    for url, reason in [
        (f"{base}/fail/{SECRET}", "HTTP 500"),
        (f"{base}/move/{SECRET}", "HTTP 302"),
        (f"http://127.0.0.1:1/{SECRET}", "URLError"),
        (f"http://bad host/{SECRET}", "InvalidURL"),
        (f"file:///{SECRET}", "adres http ya da https ile başlamalı"),
    ]:
        env = {"ALERT_WEBHOOK_URL": url}
        assert wd.deliver(env, wd.active_channels(env)[0], "t", "b", urgent=True) == {"webhook": reason}
    assert not any("elsewhere" in request["path"] for request in seen)


class FakeSmtp:
    log: list[Any] = []

    def __init__(self, host: str, port: int, **kwargs: Any) -> None:
        self.log.append((type(self).__name__, host, port))

    def __enter__(self) -> FakeSmtp:
        return self

    def __exit__(self, *args: Any) -> None:
        pass

    def starttls(self, **kwargs: Any) -> None:
        self.log.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.log.append(("login", user, password))

    def send_message(self, message: Any, to_addrs: list[str]) -> None:
        self.log.append((message["Subject"], to_addrs, message.get_content().strip()))


class FakeSmtpSsl(FakeSmtp):
    pass


@pytest.mark.parametrize("port, use_tls, expected", [
    ("587", "true", [("FakeSmtp", "mail.test", 587), "starttls"]),
    ("465", "true", [("FakeSmtpSsl", "mail.test", 465)]),
    ("25", "false", [("FakeSmtp", "mail.test", 25)]),
])
def test_email_channel(monkeypatch, port, use_tls, expected):
    monkeypatch.setattr(FakeSmtp, "log", [])
    monkeypatch.setattr(wd.smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(wd.smtplib, "SMTP_SSL", FakeSmtpSsl)
    env = {
        "ALERT_EMAIL_TO": "a@example.com, b@example.com", "SMTP_HOST": "mail.test", "SMTP_PORT": port,
        "SMTP_USE_TLS": use_tls, "SMTP_USERNAME": "u", "SMTP_PASSWORD": SECRET,
    }
    assert wd.deliver(env, wd.active_channels(env)[0], "Başlık", "Gövde ığ", urgent=True) == {"e-posta": None}
    assert FakeSmtp.log == [
        *expected, ("login", "u", SECRET), ("Başlık", ["a@example.com", "b@example.com"], "Gövde ığ")
    ]


def test_half_configured_channel_is_off():
    channels, incomplete = wd.active_channels({"ALERT_TELEGRAM_BOT_TOKEN": SECRET, "ALERT_EMAIL_TO": "a@example.com"})
    assert channels == []
    assert "ALERT_TELEGRAM_CHAT_ID" in incomplete[0] and "SMTP_HOST" in incomplete[1]
    assert SECRET not in "".join(incomplete)


def test_half_configured_channel_stops_the_heartbeat_ping(server, tmp_path, capsys):
    base, seen = server
    path = tmp_path / "state.json"
    env = {"ALERT_TELEGRAM_BOT_TOKEN": SECRET, "ALERT_HEARTBEAT_URL": f"{base}/ping"}

    def go(disk: float, minutes: int = 0) -> int:
        now = NOON + timedelta(minutes=minutes)
        ctx = context(FakeStack(now), tmp_path, wd.load_state(path, now), now, **env)
        ctx.disk_usage = lambda paths: (disk, 10.0)
        seen.clear()
        return wd.run_round(ctx, path, dry_run=False)

    assert go(50) == 0 and len(seen) == 1  # nothing to say, nothing missed
    assert go(99, 5) == 1 and seen == []
    output = capsys.readouterr()
    assert "Sunucu diski" in output.out and "ALERT_TELEGRAM_CHAT_ID" in output.err
    # A second channel that works is enough.
    env["ALERT_WEBHOOK_URL"] = f"{base}/hook"
    assert go(99, 10) == 0
    assert [request["path"] for request in seen] == ["/hook", "/ping"]


def test_log_repeats_an_undelivered_problem_once_a_day(server, tmp_path, capsys):
    base, seen = server
    path = tmp_path / "state.json"
    stack = FakeStack()

    def go(minutes: int, disk: float = 50, **env: str) -> str:
        now = NOON + timedelta(minutes=minutes)
        stack.now, stack.records = now, FakeStack(now).records
        ctx = context(stack, tmp_path, wd.load_state(path, now), now, **env)
        ctx.disk_usage = lambda paths: (disk, 10.0)
        assert wd.run_round(ctx, path, dry_run=False) == (1 if env.get("ALERT_WEBHOOK_URL", "").endswith("fail") else 0)
        return capsys.readouterr().out

    assert "Sunucu diski" in go(0, 88)
    assert "".join(go(n, 88) for n in range(5, 60, 5)) == ""
    assert "acil" in go(60, 95)  # got worse
    stack.down = {"site"}
    assert go(65, 95) == ""
    assert "- Site:" in go(70, 95)  # a new problem
    assert go(75, 95) == ""
    assert go(80, 95, ALERT_WEBHOOK_URL=f"{base}/fail") == ""
    assert "Sunucu diski" in go(24 * 60 + 70, 95)
    # A channel added later still gets the alert.
    seen.clear()
    assert "Sunucu diski" in go(24 * 60 + 75, 95, ALERT_WEBHOOK_URL=f"{base}/hook")
    assert "Sunucu diski" in json.loads(seen[0]["body"])["text"]
    # With the channel gone again, the good news is logged once and forgotten.
    stack.down = set()
    outputs = [go(24 * 60 + 80 + 5 * n) for n in range(5)]
    assert ["Düzeldi" in out for out in outputs] == [False, False, True, False, False]
    assert json.loads(path.read_text(encoding="utf-8"))["keys"] == {}


def test_round_delivers_deduplicates_and_pings(server, tmp_path, capsys):
    base, seen = server
    stack = FakeStack()
    stack.down = {"site"}
    path = tmp_path / "state.json"
    env = {"ALERT_WEBHOOK_URL": f"{base}/fail-{SECRET}", "ALERT_HEARTBEAT_URL": f"{base}/ping-{SECRET}"}

    def go(minutes: int) -> int:
        now = NOON + timedelta(minutes=minutes)
        stack.now = now
        seen.clear()
        stack.records = FakeStack(now).records
        return wd.run_round(context(stack, tmp_path, wd.load_state(path, now), now, **env), path, dry_run=False)

    def paths() -> list[str]:
        return [request["path"].split("-")[0] for request in seen]

    assert go(0) == 0 and paths() == ["/ping"]  # first failure: below the threshold
    assert go(5) == 1 and paths() == ["/fail"]  # not delivered: the outside monitor must notice
    env["ALERT_WEBHOOK_URL"] = f"{base}/hook-{SECRET}"
    assert go(10) == 0 and paths() == ["/hook", "/ping"]
    assert go(15) == 0 and paths() == ["/ping"]
    stack.down = set()
    assert go(20) == 0 and paths() == ["/ping"]  # one good round is not the end yet
    assert go(25) == 0 and paths() == ["/ping"]
    assert go(30) == 0 and paths() == ["/hook", "/ping"]
    assert go(35) == 0 and paths() == ["/ping"]
    output = capsys.readouterr()
    assert "Düzeldi\n- Site (20 dakika sürdü)" in output.out
    assert SECRET not in output.out + output.err
    assert SECRET not in path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Command line, with a fake docker in PATH
# ---------------------------------------------------------------------------

FAKE_DOCKER = """#!/bin/sh
case "$*" in
  *"SELECT 1"*) echo "db is not running: $FAKE_NOTE" >&2; exit 1 ;;
  version*) echo 28.0 ;;
  *) exit 1 ;;
esac
"""


@pytest.fixture
def cli(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER, encoding="utf-8")
    (bin_dir / "docker").chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text("ASSISTANT_RATE_LIMIT=6/minute;60/day\n", encoding="utf-8")
    state = tmp_path / "state" / "state.json"

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--env-file", str(env_file), "--state-file", str(state),
             "--backup-dir", str(tmp_path), *args],
            env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)}, cwd=tmp_path,
            capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
        )

    return run, env_file, state


def test_cli_dry_run_changes_nothing(cli, server):
    run, env_file, state = cli
    base, seen = server
    env_file.write_text(f"ALERT_WEBHOOK_URL={base}/hook\nALERT_HEARTBEAT_URL={base}/ping\n", encoding="utf-8")
    done = run("--dry-run")
    assert done.returncode == 0, done.stderr
    assert "SORUN    db.ready" in done.stdout
    assert "tamam    docker" in done.stdout
    assert not state.parent.exists()
    assert seen == []


def test_cli_without_a_channel_prints_and_succeeds(cli):
    run, _, state = cli
    first, second = run(), run("--once")
    assert (first.returncode, second.returncode) == (0, 0), second.stderr
    assert "Veritabanı: yanıt vermiyor" not in first.stdout
    assert "Veritabanı: yanıt vermiyor" in second.stdout
    assert json.loads(state.read_text(encoding="utf-8"))["keys"]["db.ready"]["last_notified"] is None


def test_cli_test_message(cli, server):
    run, env_file, state = cli
    base, seen = server
    assert run("--test-message").returncode == 1  # nothing configured
    env_file.write_text(f"ALERT_WEBHOOK_URL={base}/hook-{SECRET}\n", encoding="utf-8")
    done = run("--test-message")
    assert (done.returncode, done.stdout.strip()) == (0, "webhook: gönderildi")
    assert len(seen) == 1 and "deneme" in json.loads(seen[0]["body"])["text"]
    env_file.write_text(f"ALERT_WEBHOOK_URL={base}/fail-{SECRET}\n", encoding="utf-8")
    done = run("--test-message")
    assert (done.returncode, done.stdout.strip()) == (1, "webhook: gönderilemedi (HTTP 500)")
    assert not state.parent.exists()


def test_cli_reports_an_unreadable_env_file(cli):
    run, env_file, state = cli
    env_file.unlink()
    env_file.mkdir()
    done = run()
    assert done.returncode == 1
    assert done.stderr.strip() == "Hata: .env okunamadı (IsADirectoryError)."
    assert not state.exists()


def test_cli_skips_when_the_previous_round_is_running(cli):
    run, _, state = cli
    state.parent.mkdir()
    with open(state.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = run()
    assert done.returncode == 0
    assert "bu tur atlandı" in done.stdout
    assert not state.exists()


def test_command_failures_are_not_exceptions(monkeypatch):
    assert wd.run_command(["/does/not/exist"]) == (1, "")
    monkeypatch.setattr(wd, "COMMAND_TIMEOUT", 0.2)
    started = time_module.monotonic()
    assert wd.run_command(["sleep", "30"])[0] == 1
    assert time_module.monotonic() - started < 20


# ---------------------------------------------------------------------------
# The status query against a real schema (skipped without PostgreSQL)
# ---------------------------------------------------------------------------

async def test_status_query(pg_factory):
    from sqlalchemy import text

    from src.core.enums import SourceKind
    from src.db.models import DataQualityCheck, IngestionRun, PollingState, Source

    now = datetime.now(timezone.utc)

    def ago(hours: float) -> datetime:
        return now - timedelta(hours=hours)

    async def fetch() -> dict[str, Any]:
        async with pg_factory() as session:
            raw = (await session.execute(text(wd.STATUS_SQL.replace(":", "\\:")))).scalar_one()
        return json.loads(raw) if isinstance(raw, str) else raw

    assert await fetch() == {"jobs": {}, "sources": [], "quality": [], "calendar": None, "failed_notifications": 0}

    async with pg_factory() as session:
        def add_run(job_name: str, status: str, started: float, scope: str | None = None) -> None:
            finished = None if status == "running" else ago(started - 0.1)
            session.add(IngestionRun(job=job_name, status=status, scope=scope, started_at=ago(started), finished_at=finished))

        add_run("market.quotes", "ok", 5, "universe")
        add_run("market.quotes", "failed", 3, "universe")
        add_run("market.quotes", "ok", 1, "THYAO")  # manual run: must not count
        add_run("fundamentals.ratios", "ok", 1, "tickers")
        add_run("macro.fx", "running", 2)
        add_run("quality.daily", "partial", 30, "all")
        add_run("quality.daily", "partial", 6, "all")
        kap = Source(code="kap", name="KAP", kind=SourceKind.KAP)
        off = Source(code="old", name="Old", kind=SourceKind.KAP, enabled=False)
        session.add_all([kap, off])
        await session.flush()
        session.add(PollingState(source_id=kap.id, consecutive_failures=2, last_success_at=ago(1)))
        for name, status, hours in [
            ("freshness.quotes", "fail", 5), ("freshness.price_bars", "fail", 29), ("cross_source.macro", "fail", 5),
            ("integrity.quotes", "warn", 5), ("ingestion.health", "fail", 5), ("reference.sector_match", "fail", 5),
        ]:
            session.add(DataQualityCheck(check_name=name, subject="s", status=status, checked_at=ago(hours)))
        await session.commit()

    data = await fetch()
    quotes = data["jobs"]["market.quotes"]
    assert [run["status"] for run in quotes["recent"]] == ["failed", "ok"]
    assert quotes["last_ok"] == pytest.approx(ago(4.9).timestamp(), abs=1)
    assert "fundamentals.ratios" not in data["jobs"]
    assert data["jobs"]["macro.fx"]["last_ok"] is None
    assert [row["code"] for row in data["sources"]] == ["kap"]
    assert data["sources"][0]["failures"] == 2
    assert {row["check"] for row in data["quality"]} == {"freshness.quotes", "cross_source.macro"}
