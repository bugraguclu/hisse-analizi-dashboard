"""scripts/backup.sh and scripts/restore.sh, run against fake docker/age/rclone binaries."""

import gzip
import hashlib
import json
import os
import shutil
import signal
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
RECIPIENT = "age1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq"
AGE_HEADER = b"age-encryption.org/v1\n"
DUMP = "CREATE TABLE companies (id int);\n--\n-- PostgreSQL database dump complete\n--\n\n\\unrestrict abc\n"

# Every fake appends its arguments to $FAKE/calls.log. FAKE_* variables select failures.
FAKE_DOCKER = r"""#!/usr/bin/env bash
call="docker $*"; echo "${call//$'\n'/ }" >> "$FAKE/calls.log"  # one line per call, SQL included
[[ "$1 $2 $3 $4" == "compose exec -T db" ]] || exit 99
shift 4
tool="$1"; args="$*"
case "$tool" in
  pg_dump) [[ -z "${FAKE_LIVE_DB_LOST:-}" ]] || exit 1; cat "$FAKE/dump.sql"; exit "${FAKE_PG_DUMP_EXIT:-0}" ;;
  createdb) exit "${FAKE_CREATEDB_EXIT:-0}" ;;
  dropdb)
    [[ -z "${FAKE_DROPDB_EXIT:-}" ]] || exit "$FAKE_DROPDB_EXIT"
    [[ ! -f "$FAKE/databases" ]] || sed -i.bak "/^${!#}\$/d" "$FAKE/databases" ;;
  df)
    echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
    echo "/dev/x 9 9 ${FAKE_FREE_KB:-9000000} 1% /" ;;
  psql)
    [[ -z "${FAKE_LIVE_DB_LOST:-}" || "$args" != *"-d hisse_analizi "* ]] || exit 2
    case "$args" in
      *pg_stat_activity*) [[ ! -f "$FAKE/databases" ]] || cat "$FAKE/databases" ;;
      *pg_database_size*) echo 1000000 ;;
      *data_directory*) echo /var/lib/postgresql/data ;;
      *pg_tables*) echo "${FAKE_TABLES:-0}" ;;
      *alembic_version*) echo "${FAKE_EMPTY_TABLES:-ok}" ;;
      *--single-transaction*) cat > "$FAKE/restored.sql"; sleep "${FAKE_LOAD_SLEEP:-0}"; exit "${FAKE_LOAD_EXIT:-0}" ;;
      *) exit 98 ;;
    esac ;;
  *) exit 97 ;;
esac
"""

FAKE_AGE = r"""#!/usr/bin/env bash
echo "age $*" >> "$FAKE/calls.log"
if [[ "$1" == "-d" ]]; then
  grep -q '^AGE-SECRET-KEY-' "$3" || exit 1
  tail -n +2 "$4"
else
  [[ -z "${FAKE_AGE_EXIT:-}" ]] || exit "$FAKE_AGE_EXIT"
  if [[ -n "${FAKE_AGE_PLAINTEXT:-}" ]]; then cat "$5" > "$4"; exit 0; fi
  { echo "age-encryption.org/v1"; cat "$5"; } > "$4"
fi
"""

FAKE_RCLONE = r"""#!/usr/bin/env bash
echo "rclone $*" >> "$FAKE/calls.log"
command="$1"; shift
local_path() { echo "$FAKE/remote/${1#*:}"; }
case "$command" in
  copyto)
    [[ "$2" != *"${FAKE_UPLOAD_FAILS_FOR:-no-such-name}"* ]] || exit 1
    cp "$1" "$(local_path "$2")"
    [[ -z "${FAKE_UPLOAD_CORRUPT:-}" ]] || printf x >> "$(local_path "$2")" ;;
  lsf)
    if [[ "$1" == "--format" ]]; then wc -c < "$(local_path "$3")" | tr -d ' '
    else ls "$(local_path "$2")"; fi ;;
  hashsum)
    [[ -n "${FAKE_REMOTE_SHA:-}" ]] || exit 1
    echo "$FAKE_REMOTE_SHA  file" ;;
  deletefile) [[ -z "${FAKE_DELETE_EXIT:-}" ]] || exit "$FAKE_DELETE_EXIT"; rm "$(local_path "$1")" ;;
  *) exit 97 ;;
esac
"""


class Sandbox:
    """A throwaway repo root with copies of the scripts and fake binaries in PATH."""

    def __init__(self, root: Path):
        self.root = root
        self.repo = root / "repo"
        self.fake = root / "fake"
        self.out = root / "backups"
        self.remote = self.fake / "remote" / "nightly"
        self.remote.mkdir(parents=True)
        (self.repo / "scripts" / "lib").mkdir(parents=True)
        for name in ("backup.sh", "restore.sh", "lib/backup-common.sh"):
            shutil.copy(SCRIPTS / name, self.repo / "scripts" / name)
        (self.fake / "bin").mkdir()
        self.binary("docker", FAKE_DOCKER)
        self.binary("age", FAKE_AGE)
        self.binary("rclone", FAKE_RCLONE)
        (self.fake / "dump.sql").write_text(DUMP)

    def binary(self, name: str, source: str) -> None:
        path = self.fake / "bin" / name
        path.write_text(source)
        path.chmod(0o755)

    def env(self, text: str) -> None:
        (self.repo / ".env").write_text(text)

    def offsite(self, extra: str = "") -> None:
        self.env(f"BACKUP_RCLONE_REMOTE=box:nightly\nBACKUP_AGE_RECIPIENT={RECIPIENT}\nADMIN_API_KEY=k\n{extra}")

    def start(self, *command: str, **extra: str) -> subprocess.Popen:
        env = {
            "PATH": f"{self.fake / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.root),
            "FAKE": str(self.fake),
            **extra,
        }
        return subprocess.Popen(
            ["bash", *command],
            cwd=self.repo,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )

    def run(self, *command: str, **extra: str) -> subprocess.CompletedProcess:
        process = self.start(*command, **extra)
        stdout, stderr = process.communicate(timeout=120)
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)

    def backup(self, *args: str, **extra: str) -> subprocess.CompletedProcess:
        return self.run("scripts/backup.sh", *(args or (str(self.out), "14")), **extra)

    def restore(self, *args: str, **extra: str) -> subprocess.CompletedProcess:
        return self.run("scripts/restore.sh", *args, **extra)

    def calls(self, needle: str = "") -> list[str]:
        log = self.fake / "calls.log"
        return [line for line in log.read_text().splitlines() if needle in line] if log.exists() else []

    def status(self) -> dict:
        return json.loads((self.out / "status.json").read_text())

    def dumps(self) -> list[Path]:
        return sorted(self.out.glob("hisse_analizi-*.sql.gz"))

    def old_dump(self, name: str, days: float, size: int = 1) -> Path:
        self.out.mkdir(exist_ok=True)
        path = self.out / f"hisse_analizi-{name}.sql.gz"
        path.write_bytes(b"x" * size)
        os.utime(path, (time.time() - days * 86400,) * 2)
        return path

    def seed_status(self, **values: str) -> None:
        self.out.mkdir(exist_ok=True)
        (self.out / "status.json").write_text(json.dumps(values))


@pytest.fixture
def box(tmp_path):
    return Sandbox(tmp_path)


def iso(**ago: float) -> str:
    return (datetime.now(UTC) - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp(days: int) -> str:
    return (datetime.now() - timedelta(days=days)).strftime("%Y%m%d-%H%M%S")


# --- .env -------------------------------------------------------------------


def test_shipped_env_example_does_not_break_the_backup(box):
    shutil.copy(SCRIPTS.parent / ".env.example", box.repo / ".env")
    result = box.backup()
    assert result.returncode == 0, result.stderr
    assert len(box.dumps()) == 1
    # Off-site copy and restore check stay off until somebody fills them in.
    assert (box.status()["offsite_configured"], box.status()["verify_mode"]) == (False, "off")


def test_env_is_read_as_text_and_never_executed(box):
    marker = box.root / "executed"
    box.env(f"ASSISTANT_RATE_LIMIT=6/minute;touch {marker}\nB=`touch {marker}`\nPOSTGRES_USER=$(touch {marker})\n")
    assert box.backup().returncode == 0
    assert not marker.exists()
    assert f"-U $(touch {marker}) -d" in box.calls("pg_dump")[0]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("KEY=plain", "plain"),
        ("KEY=6/minute;60/day", "6/minute;60/day"),
        ("KEY=value # note", "value"),
        ("KEY=a#b", "a#b"),
        ("KEY= # only a note", ""),
        ('KEY="two words # kept" # note', "two words # kept"),
        ("KEY='$HOME'", "$HOME"),
        ("KEY=windows\r", "windows"),
        ("  export KEY=exported", "exported"),
        ("KEY=first\nKEY=last", "last"),
        ("KEY=a=b=c", "a=b=c"),
        ("#KEY=commented\nOTHER_KEY=x", ""),
    ],
)
def test_env_value_parsing(box, line, expected):
    (box.repo / ".env").write_bytes(line.encode())
    result = box.run("-c", "set -euo pipefail; source scripts/lib/backup-common.sh; env_file_value KEY")
    assert (result.returncode, result.stdout) == (0, expected)


# --- local backup -----------------------------------------------------------


def test_default_run_writes_dump_and_status_and_nothing_else(box):
    result = box.backup()
    assert result.returncode == 0, result.stderr
    (dump,) = box.dumps()
    assert gzip.decompress(dump.read_bytes()).decode() == DUMP
    status = box.status()
    assert datetime.strptime(status.pop("finished_at"), "%Y-%m-%dT%H:%M:%SZ")
    assert status.pop("last_local_success")
    assert status == {
        "version": 1,
        "ok": True,
        "failed_stage": None,
        "file": dump.name,
        "bytes": dump.stat().st_size,
        "sha256": hashlib.sha256(dump.read_bytes()).hexdigest(),
        "last_offsite_success": None,
        "last_verify_success": None,
        "offsite_configured": False,
        "verify_mode": "off",
    }
    # The other call looks for leftovers of a killed run (only where flock exists).
    assert [c for c in box.calls() if "pg_stat_activity" not in c] == box.calls(" pg_dump ")
    assert len(box.calls(" pg_dump ")) == 1 and "--lock-wait-timeout=10min" in box.calls(" pg_dump ")[0]
    assert {p.name for p in box.out.iterdir()} <= {dump.name, "status.json", ".backup.lock"}


def test_default_output_directory_is_in_the_repo(box):
    assert box.run("scripts/backup.sh").returncode == 0
    assert list((box.repo / "backups").glob("*.sql.gz"))


def test_local_pruning_follows_the_retention_argument(box):
    box.out.mkdir()
    old, recent, other = (box.out / n for n in ("hisse_analizi-old.sql.gz", "hisse_analizi-new.sql.gz", "x.sql.gz"))
    for path, days in ((old, 20), (recent, 3), (other, 20)):
        path.write_text("x")
        os.utime(path, (datetime.now().timestamp() - days * 86400,) * 2)
    assert box.backup(str(box.out), "0").returncode == 0
    assert old.exists()
    assert box.backup(str(box.out), "14").returncode == 0
    assert not old.exists() and recent.exists() and other.exists()


def test_suspiciously_small_dump_is_reported_and_prunes_nothing(box):
    """A lost volume and a fresh database: the dump is complete, but empty."""
    good = box.old_dump("good", days=20, size=5000)
    box.offsite()
    old_remote = [box.remote / f"hisse_analizi-{stamp(100 + n)}.sql.gz.age" for n in range(9)]
    for path in old_remote:
        path.write_text("x")
    # The second night must not take the first small dump as its measure.
    for night in (1, 2):
        assert box.backup().returncode == 1
        status = box.status()
        assert (status["ok"], status["failed_stage"], status["last_local_success"]) == (False, "check", None)
        assert (box.out / status["file"]).exists() and good.exists()
        assert all(p.exists() for p in old_remote)
        os.utime(box.out / status["file"], (time.time() - 86400,) * 2)
        time.sleep(1.1)  # file names carry seconds
    good.unlink()
    assert box.backup().returncode == 0


def test_somewhat_smaller_dump_is_fine(box):
    size = len(gzip.compress(DUMP.encode()))
    box.old_dump("before", days=1, size=int(size * 1.5))
    assert box.backup().returncode == 0


def test_unsupported_database_name_is_rejected(box):
    box.env('POSTGRES_DB=../x"y\n')
    assert box.backup().returncode == 1
    assert box.calls() == []


def test_invalid_retention_is_rejected(box):
    assert box.backup(str(box.out), "two").returncode == 1
    assert box.calls() == []


@pytest.mark.parametrize(
    ("sql", "extra", "stage"),
    [
        (DUMP, {"FAKE_PG_DUMP_EXIT": "1"}, "dump"),
        ("CREATE TABLE companies (id int);\n", {}, "check"),
        ("", {}, "check"),
    ],
)
def test_broken_dump_is_not_kept(box, sql, extra, stage):
    (box.fake / "dump.sql").write_text(sql)
    earlier = iso(days=1)
    box.seed_status(last_local_success=earlier, last_offsite_success=earlier)
    assert box.backup(**extra).returncode != 0
    status = box.status()
    assert (status["ok"], status["failed_stage"], status["file"], status["bytes"]) == (False, stage, None, None)
    assert status["last_local_success"] == status["last_offsite_success"] == earlier
    assert box.dumps() == [] and not list(box.out.glob(".backup-work.*"))


def test_corrupt_previous_status_is_ignored(box):
    box.out.mkdir()
    (box.out / "status.json").write_text('{"last_verify_success": "yester')
    assert box.backup().returncode == 0
    assert box.status()["last_verify_success"] is None


def test_second_run_stops_while_one_is_active(box):
    box.binary("flock", "#!/usr/bin/env bash\nexit 1\n")
    result = box.backup()
    assert result.returncode == 1 and "already running" in result.stderr
    assert box.calls() == [] and not (box.out / "status.json").exists()


def seed_leftovers(box) -> tuple[Path, Path]:
    box.binary("flock", "#!/usr/bin/env bash\nexit 0\n")
    names = ["hisse_verify_20260101_043000_77", "hisse_verify_mine", "hisse_verify_20260102_043000_78"]
    databases = box.fake / "databases"
    databases.write_text("\n".join(names) + "\n")
    work = box.out / ".backup-work.killed"
    work.mkdir(parents=True)
    (work / "dump.sql.gz").write_text("x")
    return databases, work


def test_leftovers_of_a_killed_run_are_removed_before_the_dump(box):
    databases, work = seed_leftovers(box)
    assert box.backup(FAKE_PG_DUMP_EXIT="1").returncode != 0  # even when this run fails too
    assert databases.read_text() == "hisse_verify_mine\n"
    assert not work.exists()
    calls = box.calls()
    dumped = next(i for i, call in enumerate(calls) if " pg_dump " in call)
    assert all(calls.index(call) < dumped for call in box.calls("dropdb"))


def test_leftovers_are_not_touched_without_a_lock(box):
    databases, work = seed_leftovers(box)
    before = databases.read_text()
    # A PATH with everything the script needs, except flock.
    for tool in ("bash", "sed", "date", "mkdir", "mktemp", "cat", "gzip", "tail", "wc", "tr", "mv", "du", "cut", "ls",
                 "find", "rm", "dirname", "sha256sum", "shasum", "head", "perl", "env"):
        if (path := shutil.which(tool)) and not (box.fake / "bin" / tool).exists():
            (box.fake / "bin" / tool).symlink_to(path)
    (box.fake / "bin" / "flock").unlink()
    result = box.backup(PATH=str(box.fake / "bin"))
    assert result.returncode == 0, result.stderr
    assert databases.read_text() == before and work.exists()


def test_failed_cleanup_does_not_stop_the_backup(box):
    seed_leftovers(box)
    result = box.backup(FAKE_DROPDB_EXIT="1")
    assert result.returncode == 0, result.stderr
    assert "left behind" in result.stderr and len(box.dumps()) == 1


# --- restore check ----------------------------------------------------------


def test_restore_check_uses_and_drops_a_temporary_database(box):
    box.env("BACKUP_VERIFY=always\n")
    result = box.backup()
    assert result.returncode == 0, result.stderr
    assert box.status()["last_verify_success"]
    assert (box.fake / "restored.sql").read_text() == DUMP
    name = box.calls("createdb")[0].split()[-1]
    assert name.startswith("hisse_verify_")
    assert f"-d {name} -v ON_ERROR_STOP=1 --single-transaction" in box.calls("--single-transaction")[0]
    assert box.calls("dropdb") == [f"docker compose exec -T db dropdb -U hisse --if-exists --force {name}"]


@pytest.mark.parametrize(
    "extra",
    [
        {"FAKE_LOAD_EXIT": "3"},
        {"FAKE_EMPTY_TABLES": "price_bars"},
        {"FAKE_CREATEDB_EXIT": "1"},
        {"FAKE_DROPDB_EXIT": "1"},
    ],
)
def test_failed_restore_check_still_drops_the_database_and_uploads(box, extra):
    box.offsite("BACKUP_VERIFY=always\n")
    assert box.backup(**extra).returncode == 1
    status = box.status()
    assert (status["failed_stage"], status["last_verify_success"]) == ("verify", None)
    assert status["last_offsite_success"]
    assert box.calls("dropdb") and len(box.dumps()) == 1


def test_interrupted_restore_check_drops_the_database(box):
    box.env("BACKUP_VERIFY=always\n")
    process = box.start("scripts/backup.sh", str(box.out), FAKE_LOAD_SLEEP="30")
    deadline = time.monotonic() + 60
    while not (box.fake / "restored.sql").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    os.killpg(process.pid, signal.SIGTERM)
    process.communicate(timeout=60)
    assert process.returncode == 143
    assert len(box.calls("dropdb")) == 1
    status = box.status()
    assert (status["ok"], status["failed_stage"]) == (False, "verify")
    assert status["last_local_success"] and len(box.dumps()) == 1


@pytest.mark.parametrize("extra", [{"FAKE_FREE_KB": "1900"}, {"FAKE_FREE_KB": "-"}])
def test_restore_check_needs_free_disk_space(box, extra):
    box.env("BACKUP_VERIFY=always\n")
    assert box.backup(**extra).returncode == 1
    assert box.status()["failed_stage"] == "verify"
    assert box.calls("createdb") == []


@pytest.mark.parametrize(
    ("extra", "pruned"),
    [
        ({"FAKE_LOAD_EXIT": "3"}, False),
        ({"FAKE_EMPTY_TABLES": "price_bars"}, False),
        ({"FAKE_FREE_KB": "1900"}, True),  # nothing is known against the dump; the disk must not fill up
        ({"FAKE_CREATEDB_EXIT": "1"}, True),
    ],
)
def test_only_a_dump_that_does_not_restore_stops_pruning(box, extra, pruned):
    box.env("BACKUP_VERIFY=always\n")
    old = [box.old_dump(f"old{n}", days=20 + n) for n in range(9)]
    assert box.backup(**extra).returncode == 1
    assert box.status()["failed_stage"] == "verify"
    assert [path.exists() for path in old] == ([True] * 6 + [False] * 3 if pruned else [True] * 9)


# The age, not the time itself: a clock value in the test's name breaks parallel runs.
@pytest.mark.parametrize(("age", "runs"), [(None, True), ({"days": 2}, False), ({"days": 6, "hours": 23}, True)])
def test_weekly_restore_check(box, age, runs):
    last = iso(**age) if age else None
    box.env("BACKUP_VERIFY=weekly\n")
    if last:
        box.seed_status(last_verify_success=last)
    assert box.backup().returncode == 0
    assert bool(box.calls("createdb")) is runs
    if not runs:
        assert box.status()["last_verify_success"] == last


def test_invalid_verify_mode_keeps_the_dump_and_reports(box):
    box.env("BACKUP_VERIFY=daily\n")
    assert box.backup().returncode == 1
    status = box.status()
    assert (status["failed_stage"], status["verify_mode"]) == ("config", "off")
    assert len(box.dumps()) == 1


@pytest.mark.parametrize("name", ["hisse_analizi", "postgres", "hisse_verify_", "hisse_verify_20260101_000000_1 x"])
def test_only_restore_check_databases_can_be_dropped(box, name):
    script = 'source scripts/lib/backup-common.sh; POSTGRES_USER=u POSTGRES_DB=hisse_analizi; drop_verify_database "$0"'
    result = box.run("-c", script, name)
    assert result.returncode == 1 and "Refusing" in result.stderr
    assert box.calls() == []


# --- off-site copy ----------------------------------------------------------


def test_offsite_copy_is_encrypted_and_includes_env(box):
    box.offsite()
    result = box.backup(FAKE_REMOTE_SHA="unsupported")
    assert result.returncode == 0, result.stderr
    (dump,) = box.dumps()
    names = sorted(p.name for p in box.remote.iterdir())
    taken_at = dump.name.removeprefix("hisse_analizi-").removesuffix(".sql.gz")
    assert names == [f"env-hisse_analizi-{taken_at}.age", f"{dump.name}.age"]
    assert (box.remote / f"{dump.name}.age").read_bytes() == AGE_HEADER + dump.read_bytes()
    status = box.status()
    assert status["ok"] and status["offsite_configured"] and status["last_offsite_success"]
    assert "ADMIN_API_KEY" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("extra", "stage"),
    [
        ({"FAKE_UPLOAD_FAILS_FOR": "hisse_analizi"}, "upload"),
        ({"FAKE_UPLOAD_FAILS_FOR": "env-"}, "upload"),
        ({"FAKE_UPLOAD_CORRUPT": "1"}, "upload"),
        ({"FAKE_REMOTE_SHA": "0" * 64}, "upload"),
        ({"FAKE_AGE_EXIT": "1"}, "encrypt"),
        ({"FAKE_AGE_PLAINTEXT": "1"}, "encrypt"),
    ],
)
def test_failed_offsite_copy_keeps_the_dump_and_prunes_only_locally(box, extra, stage):
    box.offsite()
    earlier = iso(days=1)
    box.seed_status(last_offsite_success=earlier)
    recent = [box.old_dump(f"recent{n}", days=n) for n in range(1, 4)]
    old = [box.old_dump(f"old{n}", days=20 + n) for n in range(5)]
    old_remote = [box.remote / f"hisse_analizi-{stamp(100 + n)}.sql.gz.age" for n in range(9)]
    for path in old_remote:
        path.write_text("x")
    assert box.backup(**extra).returncode == 1
    status = box.status()
    assert (status["ok"], status["failed_stage"], status["last_offsite_success"]) == (False, stage, earlier)
    assert status["last_local_success"] and (box.out / status["file"]).exists()
    # Today's dump, three recent ones and three expired ones make seven.
    assert all(p.exists() for p in recent) and all(p.exists() for p in old_remote)
    assert [p.exists() for p in old] == [True] * 3 + [False] * 2
    if stage == "encrypt":
        assert box.calls("copyto") == []
    if "FAKE_UPLOAD_CORRUPT" in extra:
        assert not (box.remote / f"{status['file']}.age").exists()


@pytest.mark.parametrize(
    "env",
    [
        "BACKUP_RCLONE_REMOTE=box:nightly\n",
        "BACKUP_RCLONE_REMOTE=box:nightly\nBACKUP_AGE_RECIPIENT=AGE-SECRET-KEY-1SECRET\n",
        f"BACKUP_RCLONE_REMOTE=/plain/path\nBACKUP_AGE_RECIPIENT={RECIPIENT}\n",
        f"BACKUP_RCLONE_REMOTE=box:nightly\nBACKUP_AGE_RECIPIENT={RECIPIENT}\nBACKUP_REMOTE_RETENTION_DAYS=x\n",
    ],
)
def test_bad_offsite_settings_upload_nothing(box, env):
    box.env(env)
    result = box.backup()
    assert result.returncode == 1
    status = box.status()
    assert (status["failed_stage"], status["offsite_configured"]) == ("config", True)
    assert status["last_local_success"] and len(box.dumps()) == 1
    assert box.calls("rclone") == [] and "SECRET-KEY" not in result.stdout + result.stderr


def test_remote_pruning_keeps_the_newest_seven_and_foreign_files(box):
    box.offsite()
    ours = [f"hisse_analizi-{stamp(days)}.sql.gz.age" for days in (1, 2, 40, 41, 42, 43, 44, 45)]
    foreign = [f"other-{stamp(90)}.sql.gz.age", "hisse_analizi-notes.sql.gz.age", f"hisse_analizi-{stamp(90)}.sql.gz"]
    for name in ours + foreign:
        (box.remote / name).write_text("x")
    result = box.backup()
    assert result.returncode == 0, result.stderr
    left = {p.name for p in box.remote.iterdir()}
    # Today's copy plus six more make seven; the two oldest go.
    assert set(ours) - left == set(ours[-2:])
    assert set(foreign) <= left


def test_remote_pruning_keeps_recent_copies_and_can_be_disabled(box):
    names = [f"hisse_analizi-{stamp(days)}.sql.gz.age" for days in (*range(1, 31), 60)]
    for name in names:
        (box.remote / name).write_text("x")
    box.offsite("BACKUP_REMOTE_RETENTION_DAYS=0\n")
    assert box.backup().returncode == 0
    assert box.calls("deletefile") == []
    box.offsite()
    assert box.backup().returncode == 0
    assert box.calls("deletefile") == [f"rclone deletefile box:nightly/{names[-1]}"]


def test_remote_pruning_failure_is_reported_but_the_copy_counts(box):
    box.offsite()
    for days in range(50, 60):
        (box.remote / f"hisse_analizi-{stamp(days)}.sql.gz.age").write_text("x")
    assert box.backup(FAKE_DELETE_EXIT="1").returncode == 1
    status = box.status()
    assert status["failed_stage"] == "remote_prune" and status["last_offsite_success"]


# --- restore ----------------------------------------------------------------


@pytest.fixture
def dump_file(box):
    path = box.root / "hisse_analizi-20260101-043000.sql.gz"
    path.write_bytes(gzip.compress(DUMP.encode()))
    return path


def test_restore_into_the_empty_default_database(box, dump_file):
    box.env("ASSISTANT_RATE_LIMIT=6/minute;60/day\n")
    result = box.restore("-y", str(dump_file))
    assert result.returncode == 0, result.stderr
    assert (box.fake / "restored.sql").read_text() == DUMP
    assert "-d hisse_analizi " in box.calls("--single-transaction")[0]
    assert box.calls("createdb") == box.calls("dropdb") == []


def test_restore_refuses_a_filled_default_database(box, dump_file):
    result = box.restore("-y", str(dump_file), FAKE_TABLES="42")
    assert result.returncode == 1 and "--target-db" in result.stderr
    assert box.calls("--single-transaction") == []


def test_restore_needs_confirmation(box, dump_file):
    assert box.restore(str(dump_file)).returncode != 0
    assert box.calls("--single-transaction") == []


def test_restore_into_a_new_database(box, dump_file):
    result = box.restore("--yes", "--target-db", "hisse_drill", str(dump_file))
    assert result.returncode == 0, result.stderr
    assert box.calls("createdb")[0].endswith(" hisse_drill")
    assert "-d hisse_drill " in box.calls("--single-transaction")[0]
    assert box.calls("dropdb") == []


def test_restore_works_without_the_live_database(box, dump_file):
    """The day the backup is for: POSTGRES_DB is gone or refuses connections."""
    result = box.restore("--yes", "--target-db", "hisse_yeni", str(dump_file), FAKE_LIVE_DB_LOST="1")
    assert result.returncode == 0, result.stderr
    assert (box.fake / "restored.sql").read_text() == DUMP


def test_restore_sizes_the_disk_check_from_the_dump(box, dump_file):
    dump_file.write_bytes(gzip.compress(b"-- padding\n" * 200_000 + DUMP.encode()))  # 2.2 MB of SQL
    args = ("--yes", "--target-db", "hisse_yeni", str(dump_file))
    result = box.restore(*args, FAKE_FREE_KB="4000")
    assert result.returncode == 1 and "free disk space" in result.stderr
    assert box.calls("createdb") == []
    assert box.restore(*args, FAKE_FREE_KB="5000").returncode == 0
    assert box.calls("pg_database_size") == []


@pytest.mark.parametrize("name", ["hisse_analizi", "postgres", "template1", "hisse_verify_1", "Bad-Name", "x;drop"])
def test_restore_refuses_unsafe_target_names(box, dump_file, name):
    assert box.restore("-y", "--target-db", name, str(dump_file)).returncode == 1
    assert box.calls() == []


def test_failed_restore_drops_only_the_database_it_created(box, dump_file):
    args = ("-y", "--target-db", "hisse_drill", str(dump_file))
    assert box.restore(*args, FAKE_CREATEDB_EXIT="1").returncode == 1
    assert box.calls("dropdb") == []
    assert box.restore(*args, FAKE_LOAD_EXIT="3").returncode == 1
    assert box.calls("dropdb")[0].endswith(" hisse_drill")


def test_restore_with_empty_core_tables_fails_but_keeps_the_database(box, dump_file):
    result = box.restore("-y", "--target-db", "hisse_drill", str(dump_file), FAKE_EMPTY_TABLES="companies")
    assert result.returncode == 1 and "companies" in result.stderr
    assert box.calls("dropdb") == []


def test_damaged_backup_never_reaches_the_database(box, dump_file):
    whole = dump_file.read_bytes()
    for content in (whole[:-12], gzip.compress(b"CREATE TABLE companies (id int);\n"), b"not gzip"):
        dump_file.write_bytes(content)
        assert box.restore("-y", "--target-db", "hisse_drill", str(dump_file)).returncode == 1
    assert box.calls("createdb") == box.calls("--single-transaction") == []


def test_encrypted_backup_drill_round_trip(box):
    box.offsite()
    assert box.backup().returncode == 0
    (encrypted,) = box.remote.glob("hisse_analizi-*.age")
    key = box.root / "key.txt"
    key.write_text("AGE-SECRET-KEY-1TEST\n")
    result = box.restore("-y", "--identity", str(key), "--target-db", "hisse_drill", str(encrypted))
    assert result.returncode == 0, result.stderr
    assert (box.fake / "restored.sql").read_text() == DUMP
    key.write_text("wrong\n")
    assert box.restore("-y", "--identity", str(key), "--target-db", "drill2", str(encrypted)).returncode == 1
    assert len(box.calls("createdb")) == 1


def test_encrypted_backup_needs_a_key(box):
    path = box.root / "x.sql.gz.age"
    path.write_bytes(AGE_HEADER)
    assert "--identity" in box.restore("-y", str(path)).stderr
    assert box.restore("-y", "--identity", str(box.root / "none"), str(path)).returncode == 1
    assert box.calls() == []


# --- cron jobs of deploy/setup-oracle.sh -------------------------------------


def test_setup_installs_both_cron_jobs_once(box):
    setup = (SCRIPTS.parent / "deploy" / "setup-oracle.sh").read_text()
    start, end = setup.index('log "Daily database backup'), setup.index('log "Done"')
    section = "set -euo pipefail; log() { :; }; APP_DIR=/srv/app\n" + setup[start:end]
    # Like the real one, "crontab -" reads everything before it replaces the table.
    box.binary("crontab", """#!/usr/bin/env bash
if [[ "$1" == "-l" ]]; then cat "$FAKE/cron"; else new="$(cat)"; echo "$new" > "$FAKE/cron"; fi
""")
    cron = box.fake / "cron"
    others = ["0 1 * * * something-else", "*/5 * * * * curl -fsS 'https://www.duckdns.org/update?x' >/dev/null 2>&1"]

    # First without a crontab, then with foreign lines, an outdated backup line and a rerun.
    assert box.run("-c", section).returncode == 0
    backup, watchdog = first = cron.read_text().splitlines()
    assert backup.startswith("30 4 * * * cd /srv/app && timeout -k 10m 6h scripts/backup.sh $HOME/backups 14 >> ")
    assert watchdog == "*/5 * * * * cd /srv/app && python3 scripts/watchdog.py >> $HOME/backups/watchdog.log 2>&1"
    cron.write_text("\n".join([*others, "0 3 * * * cd /old && scripts/backup.sh"]) + "\n")
    for _ in range(2):
        assert box.run("-c", section).returncode == 0
        assert cron.read_text().splitlines() == [*others, *first]
