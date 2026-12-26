"""Installation files: .env.example, the production compose layer and deploy/setup-oracle.sh."""

import re
import subprocess
from pathlib import Path

import pytest

from src.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
SETUP = (ROOT / "deploy" / "setup-oracle.sh").read_text(encoding="utf-8")


def _bash(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", *args], cwd=cwd, capture_output=True, text=True, timeout=30)


def test_every_setting_is_in_the_env_example():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = set(re.findall(r"^(?:# ?)?([A-Z][A-Z0-9_]*)=", text, re.MULTILINE))
    assert {name.upper() for name in Settings.model_fields} - names == set()


@pytest.mark.parametrize(("cpus", "limit"), [("1", "1"), ("2", "2"), ("8", "2")])
def test_setup_keeps_the_cpu_limit_within_the_server(cpus, limit):
    line = next(line for line in SETUP.splitlines() if line.startswith("set_env CPU_LIMIT_STANDARD"))
    result = _bash("-c", f'set -euo pipefail; nproc() {{ echo {cpus}; }}; set_env() {{ echo "$1=$2"; }}; {line}')
    assert result.stdout == f"CPU_LIMIT_STANDARD={limit}\n"
    # The name is the one the compose file reads; no other fixed limit is above one CPU.
    compose = (ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    limits = re.findall(r'^ +cpus: "(.+)"$', compose, re.MULTILINE)
    assert "${CPU_LIMIT_STANDARD:-2}" in limits
    assert all(float(value) <= 1 for value in limits if not value.startswith("$"))


def test_setup_recreates_caddy_after_the_stack_is_up():
    up = SETUP.index('"${COMPOSE[@]}" up -d --build')
    assert SETUP.index('"${COMPOSE[@]}" up -d --force-recreate --no-deps caddy') > up


@pytest.fixture
def pulled(tmp_path):
    """The start of the setup script, with a pull that replaces the checked-out copy."""
    head = SETUP[SETUP.index('SELF_SUM=""'):SETUP.index("log() {")]
    fetch = SETUP[SETUP.index('log "Fetching the code"'):SETUP.index("# set_env KEY VALUE")]
    app = tmp_path / "app"
    (app / ".git").mkdir(parents=True)
    (app / "deploy").mkdir()
    script = app / "deploy" / "setup-oracle.sh"

    def version(name: str) -> str:
        return f'''set -euo pipefail
APP_DIR="{app}"
REPO_URL=none
log() {{ :; }}
git() {{ echo pull; if [ -f "{tmp_path}/new" ]; then mv "{tmp_path}/new" "$APP_DIR/deploy/setup-oracle.sh"; fi; }}
{head}{fetch}
echo "{name} $*"
'''

    return tmp_path, script, version


def test_setup_continues_with_the_version_it_pulled(pulled):
    tmp_path, script, version = pulled
    script.write_text(version("old"), encoding="utf-8")
    (tmp_path / "new").write_text(version("new"), encoding="utf-8")
    result = _bash(str(script), "a.example", "to ken")
    assert (result.returncode, result.stdout) == (0, "pull\npull\nnew a.example to ken\n")


def test_setup_runs_once_when_the_pull_brings_no_new_version(pulled):
    tmp_path, script, version = pulled
    script.write_text(version("same"), encoding="utf-8")
    downloaded = tmp_path / "setup.sh"
    downloaded.write_text(version("same"), encoding="utf-8")
    for path in (script, downloaded):
        result = _bash(path.name, "a.example", cwd=path.parent)
        assert (result.returncode, result.stdout) == (0, "pull\nsame a.example\n")


def test_production_build_gets_the_public_address():
    compose = (ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    dockerfile = (ROOT / "dashboard" / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^        NEXT_PUBLIC_SITE_URL: https://\$\{DOMAIN:\?", compose, re.MULTILINE)
    assert dockerfile.index("ARG NEXT_PUBLIC_SITE_URL") < dockerfile.index("RUN npm run build")


def test_backend_image_leaves_out_the_iphone_app():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert {"dashboard", "mobile", "**/node_modules"} <= set(ignored)
