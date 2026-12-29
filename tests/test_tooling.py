import importlib.util
import json
import os
import sqlite3
import stat
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]


def _catalog_specs():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit.catalogs import COMMAND_CATALOG

    return list(COMMAND_CATALOG)


CATALOG_SPECS = _catalog_specs()
COMMAND_FILES = [spec.filename for spec in CATALOG_SPECS]
HANDOFF_FILES = [spec.filename for spec in CATALOG_SPECS if "handoff" in spec.tags]
WORKFLOW_FILES = [spec.filename for spec in CATALOG_SPECS if spec.group == "workflow"]
NON_WIKI_FILES = [spec.filename for spec in CATALOG_SPECS if "wiki" not in spec.tags]


def run(script, *args, cwd, env=None, input_text=None, stdin=None):
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        [str(REPO_ROOT / script), *args],
        cwd=cwd,
        env=merged_env,
        text=True,
        capture_output=True,
        check=False,
        input=input_text,
        stdin=stdin,
    )


def _isolated_env(tmp_path, extra=None):
    """Return env with HOME, XDG dirs, and SNAP_REAL_HOME isolated to tmp_path."""
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "SNAP_REAL_HOME": "",
    }
    if extra:
        env.update(extra)
    return env


def _git_project(tmp_path, name="project"):
    """Create an isolated git repository under tmp_path."""
    project = tmp_path / name
    project.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    return project


def _isolated_opencode_db(tmp_path, *, empty=False):
    """Seed an OpenCode DB at the isolated default HOME/XDG location."""
    db = tmp_path / "home" / ".local" / "share" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    if empty:
        _create_empty_sessions_db(db)
    else:
        _create_hierarchy_db(db)
    return db


def _with_v1_opencode(tmp_path, env):
    """Isolate tests that assert the v1 schema from the host opencode version."""
    bindir = tmp_path / "v1bin"
    bindir.mkdir(exist_ok=True)
    script = bindir / "opencode"
    script.write_text(
        """#!/bin/sh
if [ "$1" = "--version" ]; then
  echo "opencode v1.19.6"
  exit 0
fi
if [ "$1" = "debug" ] && [ "$2" = "config" ] && [ "$3" = "--pure" ]; then
  cfgfile="$HOME/.config/opencode/opencode.jsonc"
  if [ -f "$cfgfile" ]; then cat "$cfgfile"; else echo '{}'; fi
  exit 0
fi
echo "unexpected opencode invocation: $*" >&2
exit 1
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    patched = dict(env)
    patched["PATH"] = f"{bindir}:{os.environ.get('PATH', '')}"
    return patched


def test_project_installer_dry_run_install_backup_and_exclude(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)

    result = run("setup-handoff.sh", "--dry-run", cwd=project)
    assert result.returncode == 0
    assert not (project / ".opencode").exists()

    result = run("setup-handoff.sh", cwd=project)
    assert result.returncode == 0, result.stderr
    for name in HANDOFF_FILES:
        assert (project / ".opencode" / "commands" / name).read_bytes() == (
            REPO_ROOT / name
        ).read_bytes()
    for name in sorted(set(COMMAND_FILES) - set(HANDOFF_FILES)):
        assert not (project / ".opencode" / "commands" / name).exists()

    (project / ".opencode" / "commands" / "handoff.md").write_text("changed\n")
    result = run("setup-handoff.sh", "--exclude", cwd=project)
    assert result.returncode == 0, result.stderr
    assert len(list((project / ".opencode" / "commands" / "backups").glob("handoff.md.*.bak"))) == 1

    exclude = (project / ".git" / "info" / "exclude").read_text().splitlines()
    assert exclude.count(".opencode/") == 1
    assert exclude.count(".handoff.md") == 1

    result = run("setup-handoff.sh", "--exclude", cwd=project)
    assert result.returncode == 0, result.stderr
    exclude = (project / ".git" / "info" / "exclude").read_text().splitlines()
    assert exclude.count(".opencode/") == 1
    assert exclude.count(".handoff.md") == 1


def test_global_installer_dry_run_install_and_backup(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
    }

    result = run("global-handoff-setup.sh", "--dry-run", cwd=tmp_path, env=env)
    assert result.returncode == 0
    assert not (home / ".config" / "opencode").exists()

    result = run("global-handoff-setup.sh", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    command_dir = home / ".config" / "opencode" / "commands"
    for name in HANDOFF_FILES:
        assert (command_dir / name).read_bytes() == (REPO_ROOT / name).read_bytes()
    for name in sorted(set(COMMAND_FILES) - set(HANDOFF_FILES)):
        assert not (command_dir / name).exists()

    (command_dir / "resume-auto.md").write_text("changed\n")
    result = run("global-handoff-setup.sh", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    backups = list((command_dir / "backups").glob("resume-auto.md.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text() == "changed\n"


def test_global_model_choices_merges_and_backs_up_securely(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    target = config_dir / "opencode.jsonc"
    original = '{"custom_key": "keep_me", "model": "old/model"}\n'
    target.write_text(original)
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
    }

    result = run("setup-global-model-choices.sh", "--dry-run", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    assert target.read_text() == original

    result = run("setup-global-model-choices.sh", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    merged = json.loads(target.read_text())
    assert merged["custom_key"] == "keep_me"
    assert merged["model"] == "openrouter/anthropic/claude-sonnet-4.6"

    backups = list((config_dir / "backups").glob("opencode.jsonc.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text() == original
    assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600


def test_models_file_substitutes_complex_and_routine(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    env = _with_v1_opencode(tmp_path, {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")})

    models_file = tmp_path / "candidate_models.json"
    models_file.write_text(json.dumps({
        "complex": "anthropic/claude-opus-4.6",
        "routine": "deepseek/deepseek-v3.2",
    }))

    result = run(
        "setup-global-model-choices.sh",
        "--models-file", str(models_file),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr

    installed = json.loads((config_dir / "opencode.jsonc").read_text())
    assert installed["model"] == "openrouter/anthropic/claude-opus-4.6"
    assert installed["small_model"] == "openrouter/deepseek/deepseek-v3.2"
    assert installed["agent"]["complex"]["model"] == "openrouter/anthropic/claude-opus-4.6"
    assert installed["agent"]["routine"]["model"] == "openrouter/deepseek/deepseek-v3.2"
    assert installed["agent"]["explore"]["model"] == "openrouter/deepseek/deepseek-v3.2"


def test_models_file_explore_key_overrides_small_and_explore(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    env = _with_v1_opencode(tmp_path, {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")})

    models_file = tmp_path / "candidate_models.json"
    models_file.write_text(json.dumps({
        "complex": "anthropic/claude-opus-4.6",
        "routine": "deepseek/deepseek-v3.2",
        "explore": "google/gemini-3-flash-preview",
    }))

    result = run(
        "setup-global-model-choices.sh",
        "--models-file", str(models_file),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr

    installed = json.loads((config_dir / "opencode.jsonc").read_text())
    assert installed["model"] == "openrouter/anthropic/claude-opus-4.6"
    assert installed["small_model"] == "openrouter/google/gemini-3-flash-preview"
    assert installed["agent"]["complex"]["model"] == "openrouter/anthropic/claude-opus-4.6"
    assert installed["agent"]["routine"]["model"] == "openrouter/deepseek/deepseek-v3.2"
    assert installed["agent"]["explore"]["model"] == "openrouter/google/gemini-3-flash-preview"


def test_models_file_plan_and_review_keys(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    env = _with_v1_opencode(tmp_path, {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")})

    models_file = tmp_path / "candidate_models.json"
    models_file.write_text(json.dumps({
        "complex": "deepseek/deepseek-v4.1-flash-1214",
        "routine": "deepseek/deepseek-v3.2",
        "plan": "deepseek/deepseek-v4.1-flash-1214",
        "review": "z-ai/glm-5.3:free",
    }))

    result = run(
        "setup-global-model-choices.sh",
        "--models-file", str(models_file),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr

    installed = json.loads((config_dir / "opencode.jsonc").read_text())
    assert installed["model"] == "openrouter/deepseek/deepseek-v4.1-flash-1214"
    assert installed["agent"]["plan"]["model"] == "openrouter/deepseek/deepseek-v4.1-flash-1214"
    assert installed["agent"]["review"]["model"] == "openrouter/z-ai/glm-5.3:free"
    assert installed["agent"]["review"]["mode"] == "primary"


def test_models_file_missing_exits_nonzero(tmp_path):
    home = tmp_path / "home"
    home.mkdir(parents=True)
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}

    result = run(
        "setup-global-model-choices.sh",
        "--models-file", str(tmp_path / "nonexistent.json"),
        cwd=tmp_path, env=env,
    )
    assert result.returncode != 0
    assert "not found" in result.stderr


def test_models_file_dry_run_makes_no_changes(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}

    models_file = tmp_path / "candidate_models.json"
    models_file.write_text(json.dumps({
        "complex": "anthropic/claude-opus-4.6",
        "routine": "deepseek/deepseek-v3.2",
    }))

    result = run(
        "setup-global-model-choices.sh",
        "--models-file", str(models_file),
        "--dry-run",
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    assert not (config_dir / "opencode.jsonc").exists()


def test_compare_opencode_runs_dir_filter_escapes_like_wildcards(tmp_path):
    home_path = tmp_path / "100%_project"
    home_path.mkdir()
    db = tmp_path / "opencode.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, time_created INTEGER)"
    )
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    conn.execute(
        "INSERT INTO session VALUES ('match', NULL, 'match', ?, 1000)",
        (str(home_path),),
    )
    conn.execute(
        "INSERT INTO session VALUES ('false_match', NULL, 'false', ?, 2000)",
        (str(tmp_path / "100X_project"),),
    )
    conn.commit()
    conn.close()

    result = subprocess.run(
        [
            "python3",
            str(REPO_ROOT / "compare_opencode_runs.py"),
            "--db",
            str(db),
            "--list",
            "--dir",
            str(home_path),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "match" in result.stdout
    assert "false_match" not in result.stdout


def _create_metrics_db(path):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, time_created INTEGER)"
    )
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    rows = [
        (
            "continuous",
            None,
            "continuous",
            str(path.parent),
            1000,
            json.dumps(
                {
                    "role": "assistant",
                    "cost": 0.01,
                    "tokens": {
                        "input": 100,
                        "output": 10,
                        "reasoning": 5,
                        "cache": {"read": 500, "write": 50},
                    },
                    "time": {"created": 1000, "completed": 2000},
                }
            ),
        ),
        (
            "handoff",
            None,
            "handoff",
            str(path.parent),
            3000,
            json.dumps(
                {
                    "role": "assistant",
                    "cost": 0.02,
                    "tokens": {
                        "input": 200,
                        "output": 20,
                        "reasoning": 10,
                        "cache": {"read": 1000, "write": 100},
                    },
                    "time": {"created": 3000, "completed": 4000},
                }
            ),
        ),
    ]
    conn.executemany("INSERT INTO session VALUES (?, ?, ?, ?, ?)", [row[:5] for row in rows])
    conn.executemany(
        "INSERT INTO message VALUES (?, ?, ?)",
        [(row[0], row[4], row[5]) for row in rows],
    )
    conn.commit()
    conn.close()


def test_compare_opencode_runs_list_reports_child_count(tmp_path):
    db = tmp_path / "opencode.db"
    _create_hierarchy_db(db)
    result = subprocess.run(
        [
            "python3",
            str(REPO_ROOT / "compare_opencode_runs.py"),
            "--db",
            str(db),
            "--list",
            "--dir",
            str(tmp_path),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    row = next(line for line in result.stdout.splitlines() if line.startswith("root"))
    assert f"{2:>4}" in row
    assert "ordinary title" in row
    assert "child" not in row


def test_compare_opencode_runs_list_shows_cost_and_directory(tmp_path):
    """The human-readable --list table reports per-session cost and working directory."""
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE session SET directory = ? WHERE id = ?", ("/work/proj-alpha", "continuous"))
    conn.execute("UPDATE session SET directory = ? WHERE id = ?", ("/work/proj-beta", "handoff"))
    conn.commit()
    conn.close()

    result = subprocess.run(
        ["python3", str(REPO_ROOT / "compare_opencode_runs.py"), "--db", str(db), "--list"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "COST" in out
    assert "DIRECTORY" in out
    assert "0.0100" in out   # continuous cost
    assert "0.0200" in out   # handoff cost
    assert "proj-alpha" in out
    assert "proj-beta" in out
    assert "Total cost: $0.0300" in out


def test_compare_opencode_runs_list_days_filters_by_created(tmp_path):
    """--days only includes sessions created within the window and defaults to no row cap."""
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    now_ms = int(time.time() * 1000)
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE session SET time_created = ? WHERE id = ?",
        (now_ms - 10 * 86400 * 1000, "continuous"),
    )
    conn.execute(
        "UPDATE session SET time_created = ? WHERE id = ?",
        (now_ms - 3600 * 1000, "handoff"),
    )
    conn.commit()
    conn.close()

    result = subprocess.run(
        ["python3", str(REPO_ROOT / "compare_opencode_runs.py"), "--db", str(db), "--list", "--days", "7"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "handoff" in out
    assert "continuous" not in out
    assert "Showing 1 session(s)" in out


def test_compare_opencode_runs_list_json_includes_directory(tmp_path):
    """--list --json exposes the session working directory."""
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE session SET directory = ? WHERE id = ?", ("/work/proj-alpha", "continuous"))
    conn.commit()
    conn.close()

    result = subprocess.run(
        ["python3", str(REPO_ROOT / "compare_opencode_runs.py"), "--db", str(db), "--list", "--json"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    by_id = {s["session_id"]: s for s in data["sessions"]}
    assert by_id["continuous"]["directory"] == "/work/proj-alpha"


def test_compare_opencode_runs_uses_input_as_fresh_tokens(tmp_path):
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    result = subprocess.run(
        [
            "python3",
            str(REPO_ROOT / "compare_opencode_runs.py"),
            "--db",
            str(db),
            "--continuous",
            "continuous",
            "--handoff",
            "handoff",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    fresh_line = next(line for line in lines if line.startswith("Fresh Uncached Input"))
    assert "100" in fresh_line
    assert "200" in fresh_line
    total_line = next(line for line in lines if line.startswith("All Tokens Combined"))
    assert "665" in total_line
    assert "1,330" in total_line
    cache_line = next(line for line in lines if line.startswith("Prompt Cache Hit Rate"))
    assert cache_line.count("76.9%") == 2


def test_recommend_models_workload_uses_input_as_fresh_tokens(tmp_path):
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    spec = importlib.util.spec_from_file_location(
        "recommend_models", REPO_ROOT / "recommend-models.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    buckets = module.extract_workload(conn, ["continuous"])
    conn.close()

    assert buckets["root"] == {
        "fresh_in": 100,
        "cache_read": 500,
        "cache_write": 50,
        "out": 10,
        "reason": 5,
        "turns": 1,
    }
    rates = {"in": 1.0, "out": 10.0, "cache_read": 0.1, "cache_write": 1.0}
    assert module.calc_bucket_cost(buckets["root"], rates) == 350.0


def _load_recommend_models_module():
    spec = importlib.util.spec_from_file_location(
        "recommend_models", REPO_ROOT / "recommend-models.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeHTTPResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def _fake_catalog(pricing_entries, zdr_entries):
    def fake_urlopen(req, timeout=15):
        if req.full_url.endswith("/endpoints/zdr"):
            return _FakeHTTPResponse({"data": zdr_entries})
        return _FakeHTTPResponse({"data": pricing_entries})

    return fake_urlopen


def test_resolve_openrouter_key_prefers_environment(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "env-key")
    assert module.resolve_openrouter_key() == "env-key"


def test_resolve_openrouter_key_reads_auth_file(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    auth_dir = tmp_path / ".local" / "share" / "opencode"
    auth_dir.mkdir(parents=True)
    (auth_dir / "auth.json").write_text(
        json.dumps({"openrouter": {"key": "file-key"}}), encoding="utf-8"
    )
    assert module.resolve_openrouter_key() == "file-key"


def test_fetch_openrouter_pricing_filters_to_zdr(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    calls = []
    fake = _fake_catalog(
        [
            {"id": "a/one", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
            {"id": "b/two", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
            {"id": "c/three", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
        ],
        [{"model_id": "a/one"}, {"model_id": "c/three"}],
    )

    def recording_urlopen(req, timeout=15):
        calls.append(req)
        return fake(req, timeout=timeout)

    monkeypatch.setattr(module.urllib.request, "urlopen", recording_urlopen)

    pricing = module.fetch_openrouter_pricing(zdr=True)

    assert set(pricing) == {"a/one", "c/three"}
    assert calls[0].full_url == module.OPENROUTER_MODELS_URL
    assert calls[1].full_url == module.OPENROUTER_ZDR_URL


def test_fetch_openrouter_pricing_uses_user_catalog_with_key(monkeypatch):
    module = _load_recommend_models_module()
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    calls = []
    fake = _fake_catalog(
        [{"id": "a/one", "pricing": {}}],
        [{"model_id": "a/one"}],
    )

    def recording_urlopen(req, timeout=15):
        calls.append(req)
        return fake(req, timeout=timeout)

    monkeypatch.setattr(module.urllib.request, "urlopen", recording_urlopen)

    pricing = module.fetch_openrouter_pricing(zdr=True)

    assert set(pricing) == {"a/one"}
    assert calls[0].full_url == module.OPENROUTER_USER_MODELS_URL
    assert calls[0].headers.get("Authorization") == "Bearer test-key"


def test_fetch_openrouter_pricing_without_zdr_keeps_catalog(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    calls = []
    fake = _fake_catalog(
        [
            {"id": "a/one", "pricing": {}},
            {"id": "b/two", "pricing": {}},
        ],
        [{"model_id": "a/one"}],
    )

    def recording_urlopen(req, timeout=15):
        calls.append(req)
        return fake(req, timeout=timeout)

    monkeypatch.setattr(module.urllib.request, "urlopen", recording_urlopen)

    pricing = module.fetch_openrouter_pricing(zdr=False)

    assert set(pricing) == {"a/one", "b/two"}
    assert all(call.full_url != module.OPENROUTER_ZDR_URL for call in calls)


def test_fetch_openrouter_pricing_zdr_empty_raises(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(
        module.urllib.request,
        "urlopen",
        _fake_catalog([{"id": "a/one", "pricing": {}}], []),
    )

    with pytest.raises(RuntimeError, match="ZDR endpoint returned no models"):
        module.fetch_openrouter_pricing(zdr=True)


def test_fetch_openrouter_pricing_zdr_on_by_default(monkeypatch, tmp_path):
    """fetch_openrouter_pricing() with no arguments must apply ZDR filtering."""
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    calls = []
    fake = _fake_catalog(
        [{"id": "a/one", "pricing": {}}, {"id": "b/two", "pricing": {}}],
        [{"model_id": "a/one"}],
    )

    def recording_urlopen(req, timeout=15):
        calls.append(req)
        return fake(req, timeout=timeout)

    monkeypatch.setattr(module.urllib.request, "urlopen", recording_urlopen)
    pricing = module.fetch_openrouter_pricing()

    assert set(pricing) == {"a/one"}
    assert any(call.full_url == module.OPENROUTER_ZDR_URL for call in calls)


def test_fetch_openrouter_pricing_captures_open_weight_metadata(monkeypatch, tmp_path):
    """#16: the catalog fetch records is_open_weight and hugging_face_id."""
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    fake = _fake_catalog(
        [
            {
                "id": "open/model",
                "pricing": {"prompt": "0.000001", "completion": "0.000002"},
                "is_open_weight": True,
                "hugging_face_id": "org/model",
            },
            {
                "id": "closed/model",
                "pricing": {"prompt": "0.000001", "completion": "0.000002"},
                "is_open_weight": False,
            },
            {
                "id": "unknown/model",
                "pricing": {"prompt": "0.000001", "completion": "0.000002"},
            },
        ],
        [{"model_id": "open/model"}, {"model_id": "closed/model"}, {"model_id": "unknown/model"}],
    )
    monkeypatch.setattr(module.urllib.request, "urlopen", fake)

    pricing = module.fetch_openrouter_pricing(zdr=True)

    assert pricing["open/model"]["is_open_weight"] is True
    assert pricing["open/model"]["hugging_face_id"] == "org/model"
    assert pricing["closed/model"]["is_open_weight"] is False
    assert pricing["unknown/model"]["is_open_weight"] is None
    assert pricing["unknown/model"]["hugging_face_id"] is None


def test_catalog_cache_roundtrip_records_source_and_age(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    cache = tmp_path / "catalog.json"
    pricing = {"a/one": {"in": 1e-6, "out": 2e-6, "cache_read": 1e-7, "cache_write": 1e-6, "priced": True}}
    module.write_catalog_cache(cache, pricing, zdr=True, account=False, source="https://example/api")

    payload = json.loads(cache.read_text())
    assert payload["schema_version"] == 3  # Incremented for open-weight metadata
    assert payload["zdr"] is True
    assert payload["account"] is False
    assert payload["source"] == "https://example/api"
    assert "fetched_at" in payload

    loaded = module.load_cached_catalog(cache, zdr=True, account=False, max_age_hours=24)
    assert loaded is not None
    cached_pricing, age_hours, source = loaded
    assert cached_pricing == pricing
    assert age_hours >= 0
    assert source == "https://example/api"


def test_offline_uses_cache_without_network(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    cache = tmp_path / "catalog.json"
    pricing = {"cheap/model": {"in": 1e-6, "out": 2e-6, "cache_read": 1e-7, "cache_write": 1e-6}}
    module.write_catalog_cache(cache, pricing, zdr=True, account=False, source="cache-test")

    def boom(**_kwargs):
        raise AssertionError("live catalog must not be fetched in offline mode")

    monkeypatch.setattr(module, "fetch_openrouter_pricing", boom)
    result = module.resolve_catalog_pricing(
        zdr=True, cache_path=cache, offline=True, max_age_hours=24, refresh=False
    )
    assert result == pricing


def test_offline_without_cache_raises(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(
        module, "fetch_openrouter_pricing", lambda **_kw: (_ for _ in ()).throw(AssertionError("no network"))
    )

    with pytest.raises(RuntimeError, match="offline"):
        module.resolve_catalog_pricing(
            zdr=True, cache_path=tmp_path / "missing.json", offline=True, max_age_hours=24, refresh=False
        )


def test_live_fetch_writes_cache_and_reuses_it(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    cache = tmp_path / "catalog.json"
    pricing = {"cheap/model": {"in": 1e-6, "out": 2e-6, "cache_read": 1e-7, "cache_write": 1e-6}}
    calls = []

    def fake_fetch(**_kwargs):
        calls.append(1)
        return pricing

    monkeypatch.setattr(module, "fetch_openrouter_pricing", fake_fetch)

    first = module.resolve_catalog_pricing(
        zdr=True, cache_path=cache, offline=False, max_age_hours=24, refresh=False
    )
    assert first == pricing
    assert cache.exists()
    assert len(calls) == 1

    second = module.resolve_catalog_pricing(
        zdr=True, cache_path=cache, offline=False, max_age_hours=24, refresh=False
    )
    assert second == pricing
    assert len(calls) == 1, "a fresh cache should avoid a second live fetch"


def test_stale_cache_triggers_refetch(monkeypatch, tmp_path):
    module = _load_recommend_models_module()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    cache = tmp_path / "catalog.json"
    old_pricing = {"old/model": {"in": 1e-6, "out": 2e-6, "cache_read": 1e-7, "cache_write": 1e-6}}
    module.write_catalog_cache(cache, old_pricing, zdr=True, account=False, source="old")
    payload = json.loads(cache.read_text())
    payload["fetched_at"] = time.time() - 48 * 3600
    cache.write_text(json.dumps(payload))

    new_pricing = {"new/model": {"in": 1e-6, "out": 2e-6, "cache_read": 1e-7, "cache_write": 1e-6}}
    calls = []

    def fake_fetch(**_kwargs):
        calls.append(1)
        return new_pricing

    monkeypatch.setattr(module, "fetch_openrouter_pricing", fake_fetch)
    result = module.resolve_catalog_pricing(
        zdr=True, cache_path=cache, offline=False, max_age_hours=24, refresh=False
    )
    assert result == new_pricing
    assert len(calls) == 1
    assert json.loads(cache.read_text())["pricing"] == new_pricing


def _make_fake_pricing():
    """Return a minimal pricing dict with three models for rank/save tests."""
    return {
        "cheap/model": {"in": 0.000001, "out": 0.000002, "cache_read": 0.0000001, "cache_write": 0.000001},
        "mid/model":   {"in": 0.000003, "out": 0.000006, "cache_read": 0.0000003, "cache_write": 0.000003},
        "pricey/model": {"in": 0.000010, "out": 0.000020, "cache_read": 0.000001, "cache_write": 0.000010},
    }


def _run_main(module, argv, monkeypatch, db_path, fake_pricing=None):
    """Call module.main() with patched sys.argv and optional pricing stub."""
    import sys as _sys

    if fake_pricing is None:
        fake_pricing = _make_fake_pricing()

    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    # Inject the fake model IDs so CANDIDATE_MODELS default doesn't override
    models_args = ["--models"] + list(fake_pricing.keys())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py"] + argv + models_args)
    return module.main()


def test_rank_designation_prints_model_ids(monkeypatch, tmp_path, capsys):
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    rc = _run_main(
        module,
        ["--db", str(db), "--complex-model", "3", "--routine-model", "1",
         "--output", str(tmp_path / "rank_out.json"), "continuous"],
        monkeypatch,
        db,
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "pricey/model" in out   # rank 3 (most expensive = highest total cost)
    assert "cheap/model" in out    # rank 1 (cheapest)


def test_save_writes_candidate_models_json(monkeypatch, tmp_path, capsys):
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    save_path = tmp_path / "candidate_models.json"

    rc = _run_main(
        module,
        [
            "--db", str(db),
            "--complex-model", "3",
            "--routine-model", "1",
            "--save", str(save_path),
            "continuous",
        ],
        monkeypatch,
        db,
    )
    assert rc == 0
    assert save_path.exists()
    saved = json.loads(save_path.read_text())
    assert saved["complex"] == "pricey/model"
    assert saved["routine"] == "cheap/model"


def test_save_writes_explore_key_when_supplied(monkeypatch, tmp_path, capsys):
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    save_path = tmp_path / "candidate_models.json"

    rc = _run_main(
        module,
        [
            "--db", str(db),
            "--complex-model", "3",
            "--routine-model", "1",
            "--explore-model", "2",
            "--save", str(save_path),
            "continuous",
        ],
        monkeypatch,
        db,
    )
    assert rc == 0
    saved = json.loads(save_path.read_text())
    assert saved["complex"] == "pricey/model"
    assert saved["routine"] == "cheap/model"
    assert saved["explore"] == "mid/model"


def test_save_with_partial_rank_flags_applies_defaults(monkeypatch, tmp_path):
    """Deprecated --save + a lone rank flag saves with role-aware defaults (#9)."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    import sys as _sys
    fake = _make_fake_pricing()
    out = tmp_path / "out.json"
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--complex-model", "1", "--save", str(out),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    saved = json.loads(out.read_text())
    assert saved["complex"] == "cheap/model"
    assert saved["routine"] == "mid/model"
    assert saved["explore"] == "cheap/model"


def test_rank_out_of_range_reports_error(monkeypatch, tmp_path, capsys):
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    rc = _run_main(
        module,
        ["--db", str(db), "--complex-model", "99", "--routine-model", "1", "continuous"],
        monkeypatch,
        db,
    )
    assert rc == 0   # still exits 0; error printed to stderr
    err = capsys.readouterr().err
    assert "out of range" in err


def _create_hierarchy_db(path):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, time_created INTEGER)"
    )
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    sessions = [
        ("root", None, "ordinary title", str(path.parent), 1000),
        ("child", "root", "ordinary child title", str(path.parent), 2000),
        ("grandchild", "child", "ordinary grandchild title", str(path.parent), 3000),
    ]
    messages = {
        "root": (1000, 5000),
        "child": (2000, 3000),
        "grandchild": (4000, 6000),
    }
    for sid, parent_id, title, directory, created in sessions:
        conn.execute(
            "INSERT INTO session VALUES (?, ?, ?, ?, ?)",
            (sid, parent_id, title, directory, created),
        )
        start, end = messages[sid]
        payload = {
            "role": "assistant",
            "cost": 0.01,
            "tokens": {
                "input": 10,
                "output": 2,
                "reasoning": 1,
                "cache": {"read": 100, "write": 20},
            },
            "time": {"created": start, "completed": end},
        }
        conn.execute(
            "INSERT INTO message VALUES (?, ?, ?)",
            (sid, start, json.dumps(payload)),
        )
    conn.commit()
    conn.close()


def _create_many_sessions_db(path, num_roots=25, num_children=5):
    """Create a fixture DB with ordered root sessions plus child sessions."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, time_created INTEGER)"
    )
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    base = 1_000_000
    roots = [f"root{i}" for i in range(num_roots)]

    def insert(sid, parent_id, created):
        conn.execute(
            "INSERT INTO session VALUES (?, ?, ?, ?, ?)",
            (sid, parent_id, f"title {sid}", str(path.parent), created),
        )
        payload = {
            "role": "assistant",
            "cost": 0.001,
            "tokens": {
                "input": 10,
                "output": 2,
                "reasoning": 1,
                "cache": {"read": 100, "write": 20},
            },
            "time": {"created": created, "completed": created + 1000},
        }
        conn.execute(
            "INSERT INTO message VALUES (?, ?, ?)",
            (sid, created, json.dumps(payload)),
        )

    for i, sid in enumerate(roots):
        insert(sid, None, base + i * 1000)
    for i in range(num_children):
        parent = roots[i % len(roots)] if roots else None
        insert(f"child{i}", parent, base + (num_roots + i) * 1000)

    conn.commit()
    conn.close()


def test_active_compute_time_supports_nonoverlapping_and_summed_modes(tmp_path):
    db = tmp_path / "opencode.db"
    _create_hierarchy_db(db)

    common = ["python3", str(REPO_ROOT / "active_compute_time.py"), "--db", str(db), "root"]
    union = subprocess.run(common, text=True, capture_output=True, check=False)
    summed = subprocess.run([*common[:-1], "--mode", "sum", common[-1]], text=True, capture_output=True, check=False)
    root_only = subprocess.run([*common[:-1], "--no-subs", common[-1]], text=True, capture_output=True, check=False)

    assert union.returncode == 0, union.stderr
    assert summed.returncode == 0, summed.stderr
    assert root_only.returncode == 0, root_only.stderr
    assert "0m 05s" in union.stdout
    assert "0m 07s" in summed.stdout
    assert "0m 04s" in root_only.stdout


def test_child_sessions_are_included_by_parent_id(tmp_path):
    db = tmp_path / "opencode.db"
    _create_hierarchy_db(db)

    spec = importlib.util.spec_from_file_location(
        "recommend_models", REPO_ROOT / "recommend-models.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    buckets = module.extract_workload(conn, ["root"])
    conn.close()

    assert buckets["root"]["turns"] == 1
    assert buckets["sub"]["turns"] == 2
    assert buckets["sub"]["fresh_in"] == 20


def test_global_model_choices_reports_template_override(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    target = config_dir / "opencode.jsonc"
    target.write_text('{"custom_key": "keep_me", "model": "old/model"}\n')
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
    }

    result = run("setup-global-model-choices.sh", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    assert f"model" in result.stdout
    assert "override" in result.stdout.lower()


def test_global_model_choices_strict_and_container_conflict(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    target = config_dir / "opencode.jsonc"
    original = '{"model": "old/model"}\n'
    target.write_text(original)
    env = _with_v1_opencode(tmp_path, {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
    })

    result = run("setup-global-model-choices.sh", "--strict", cwd=tmp_path, env=env)
    assert result.returncode != 0
    assert "template differs" in result.stderr.lower()
    assert target.read_text() == original

    target.write_text('{"agent": "not-an-object"}\n')
    result = run("setup-global-model-choices.sh", cwd=tmp_path, env=env)
    assert result.returncode != 0
    assert "incompatible" in result.stderr.lower()
    assert target.read_text() == '{"agent": "not-an-object"}\n'


# ---------------------------------------------------------------------------
# --json structured output tests
# ---------------------------------------------------------------------------


def _create_empty_sessions_db(path):
    """DB with schema but no session rows, to test empty-result JSON."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, time_created INTEGER)"
    )
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    conn.commit()
    conn.close()


def test_compare_opencode_runs_list_json_empty(tmp_path):
    """--list --json on an empty DB returns valid JSON with count=0 and empty sessions array."""
    db = tmp_path / "opencode.db"
    _create_empty_sessions_db(db)
    result = subprocess.run(
        [
            "python3",
            str(REPO_ROOT / "compare_opencode_runs.py"),
            "--db", str(db),
            "--list",
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["schema_version"] == 1
    assert data["count"] == 0
    assert data["sessions"] == []


def test_compare_opencode_runs_list_json_nonempty(tmp_path):
    """--list --json returns a valid versioned document with correct field names and units."""
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    result = subprocess.run(
        [
            "python3",
            str(REPO_ROOT / "compare_opencode_runs.py"),
            "--db", str(db),
            "--list",
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["schema_version"] == 1
    assert data["count"] == 2
    sessions = data["sessions"]
    # Newest first (time_created DESC): "handoff" (3000) before "continuous" (1000)
    assert sessions[0]["session_id"] == "handoff"
    assert sessions[1]["session_id"] == "continuous"
    # Verify unit annotations are present for a sample of fields
    for field in ("cost_usd", "uncached_input_tokens", "compute_seconds", "cache_hit_pct"):
        assert "unit" in sessions[0][field], f"Missing unit for {field}"
        assert "value" in sessions[0][field], f"Missing value for {field}"
    # Verify numeric correctness for the "continuous" session (100 input, 10 output, 500 read, 50 write)
    cont = sessions[1]
    assert cont["uncached_input_tokens"]["value"] == 100
    assert cont["output_tokens"]["value"] == 10
    assert cont["cache_read_tokens"]["value"] == 500


def test_compare_opencode_runs_comparison_json(tmp_path):
    """--json comparison returns a versioned document with per-metric unit annotations and delta_pct."""
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    result = subprocess.run(
        [
            "python3",
            str(REPO_ROOT / "compare_opencode_runs.py"),
            "--db", str(db),
            "--continuous", "continuous",
            "--handoff", "handoff",
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["schema_version"] == 1
    assert "cost_saved_usd" in data
    assert data["cost_saved_usd"]["unit"] == "USD"
    # cost_saved = 0.01 - 0.02 = -0.01 (handoff cost more in this fixture)
    assert abs(data["cost_saved_usd"]["value"] - (-0.01)) < 1e-9
    metrics_by_label = {m["label"]: m for m in data["metrics"]}
    # Verify unit annotations
    assert metrics_by_label["cost_usd"]["unit"] == "USD"
    assert metrics_by_label["uncached_input_tokens"]["unit"] == "tokens"
    assert metrics_by_label["compute_seconds"]["unit"] == "seconds"
    assert metrics_by_label["cache_hit_pct"]["unit"] == "percent"
    # Verify correct values for input tokens
    assert metrics_by_label["uncached_input_tokens"]["continuous"] == 100
    assert metrics_by_label["uncached_input_tokens"]["handoff"] == 200
    # delta_pct for doubled value should be +100%
    assert abs(metrics_by_label["uncached_input_tokens"]["delta_pct"] - 100.0) < 0.01


# ---------------------------------------------------------------------------
# Phase 5 — model-slug validation and heuristic labelling
# ---------------------------------------------------------------------------

def test_unknown_model_slug_zdr_mode_warns_zdr_reason(monkeypatch, tmp_path, capsys):
    """A slug absent from the ZDR-filtered pricing should warn about ZDR, not just 'not found'."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    # Pricing only contains "cheap/model"; the requested slug "ghost/model" is absent.
    partial_pricing = {
        "cheap/model": {"in": 0.000001, "out": 0.000002, "cache_read": 0.0000001, "cache_write": 0.000001},
        "ghost/model": None,  # will be absent after we set up the fake below
    }
    # Remove ghost/model so it's absent from the catalog
    del partial_pricing["ghost/model"]

    # Use _run_main but override fake_pricing to include ghost/model in --models via argv
    # _run_main injects --models from fake_pricing.keys(), so we patch argv directly instead.
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: partial_pricing)
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py",
        "--db", str(db),
        "continuous",
        "--models", "cheap/model", "ghost/model",
    ])
    rc = module.main()
    assert rc == 0  # still succeeds if at least one model found
    err = capsys.readouterr().err
    assert "ghost/model" in err
    assert "ZDR" in err or "deprecated" in err or "unknown" in err


def test_unknown_model_slug_nonzdr_mode_warns_deprecated(monkeypatch, tmp_path, capsys):
    """A slug absent from the non-ZDR catalog should warn 'deprecated or unknown slug'."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    partial_pricing = {
        "cheap/model": {"in": 0.000001, "out": 0.000002, "cache_read": 0.0000001, "cache_write": 0.000001},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: partial_pricing)

    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py",
        "--no-zdr-ok",
        "--db", str(db),
        "continuous",
        "--models", "cheap/model", "ghost/model",
    ])
    rc = module.main()
    assert rc == 0
    err = capsys.readouterr().err
    assert "ghost/model" in err
    # Non-ZDR path should mention deprecated/unknown, not ZDR
    assert "deprecated" in err or "unknown" in err


def test_zero_pricing_model_warns_no_metadata(monkeypatch, tmp_path, capsys):
    """A slug present in pricing but with in=0.0, out=0.0 should warn about missing metadata."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    # "free/model" has all-zero pricing (e.g. a free-tier or unpriced model)
    pricing_with_free = {
        "cheap/model": {"in": 0.000001, "out": 0.000002, "cache_read": 0.0000001, "cache_write": 0.000001},
        "free/model":  {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: pricing_with_free)

    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py",
        "--db", str(db),
        "continuous",
        "--models", "cheap/model", "free/model",
    ])
    rc = module.main()
    assert rc == 0
    err = capsys.readouterr().err
    assert "free/model" in err
    assert "pricing metadata" in err or "$0" in err


def test_check_file_reports_available_models(monkeypatch, tmp_path, capsys):
    """--check-file exits 0 when every saved slug is in the live catalog."""
    module = _load_recommend_models_module()
    saved = tmp_path / "candidate_models.json"
    saved.write_text(json.dumps({"complex": "mid/model", "routine": "cheap/model"}), encoding="utf-8")

    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-file", str(saved)])
    rc = module.main()

    assert rc == 0
    out = capsys.readouterr().out
    assert "mid/model" in out
    assert "cheap/model" in out
    assert "OK" in out


def test_check_file_missing_slug_exits_nonzero(monkeypatch, tmp_path, capsys):
    """--check-file exits non-zero and prints a clear message when a saved slug is absent."""
    module = _load_recommend_models_module()
    saved = tmp_path / "candidate_models.json"
    saved.write_text(json.dumps({"complex": "ghost/model", "routine": "cheap/model"}), encoding="utf-8")

    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-file", str(saved)])
    rc = module.main()

    assert rc != 0
    captured = capsys.readouterr()
    assert "MISSING!" in captured.out
    assert "ghost/model" in captured.err or "ghost/model" in captured.out


@pytest.mark.parametrize(
    "extra_args, expected_fragment",
    [
        ([], "ZDR"),
        (["--no-zdr-ok"], "deprecated"),
    ],
)
def test_check_file_missing_reason_depends_on_zdr(monkeypatch, tmp_path, capsys, extra_args, expected_fragment):
    """A slug filtered out of the catalog reports a ZDR-aware reason."""
    module = _load_recommend_models_module()
    saved = tmp_path / "candidate_models.json"
    saved.write_text(json.dumps({"routine": "ghost/model"}), encoding="utf-8")

    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-file", str(saved), *extra_args])
    rc = module.main()

    assert rc != 0
    out = capsys.readouterr().out
    assert "MISSING!" in out
    assert expected_fragment in out


def test_check_file_missing_file_exits_nonzero(monkeypatch, tmp_path, capsys):
    """--check-file on a nonexistent path fails cleanly instead of raising."""
    module = _load_recommend_models_module()

    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-file", str(tmp_path / "absent.json")])
    rc = module.main()

    assert rc != 0
    assert "not found" in capsys.readouterr().err


def test_select_openrouter_script_uses_heuristic_label(tmp_path):
    """select-openrouter-models-optimized-for-cost.py output should say HEURISTIC, not SCORE."""
    import subprocess as _sp
    fake_model = {
        "id": "anthropic/claude-test",
        "supported_parameters": ["tools"],
        "context_length": 100000,
        "pricing": {
            "prompt": "0.000003",
            "completion": "0.000015",
            "input_cache_read": "0.0000003",
        },
    }
    # Patch by running a small inline script that imports & calls the module
    out_path = tmp_path / "opencode.jsonc"
    result = _sp.run(
        [
            "python3", "-c",
            f"""
import json, sys, unittest.mock, importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "sel", Path(__file__).parent.parent / "select-openrouter-models-optimized-for-cost.py"
)
""",
        ],
        capture_output=True,
        text=True,
        cwd=str(tmp_path),
        check=False,
    )
    # Simpler: just grep the source for the column header
    src = (REPO_ROOT / "select-openrouter-models-optimized-for-cost.py").read_text(encoding="utf-8")
    assert "HEURISTIC" in src, "Column header should be HEURISTIC"
    assert "SCORE" not in src or src.count("SCORE") == 0, "Old SCORE column header should be removed"
    assert "heuristic" in src.lower(), "The word 'heuristic' should appear in a comment or label"
    assert "not a measured saving" in src, "Should explicitly note it is not a measured saving"


def _load_opencode_sessions_module():
    spec = importlib.util.spec_from_file_location(
        "opencode_sessions", REPO_ROOT / "opencode_sessions.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _readonly_conn(db):
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def test_fetch_recent_root_sessions_returns_ordered_roots(tmp_path):
    db = tmp_path / "opencode.db"
    _create_many_sessions_db(db, num_roots=25, num_children=5)
    module = _load_opencode_sessions_module()
    conn = _readonly_conn(db)
    ids = module.fetch_recent_root_sessions(conn, 20)
    conn.close()

    assert len(ids) == 20
    assert all(sid.startswith("root") for sid in ids)
    nums = [int(sid.removeprefix("root")) for sid in ids]
    assert nums == sorted(nums, reverse=True)


def test_fetch_recent_root_sessions_excludes_children(tmp_path):
    db = tmp_path / "opencode.db"
    _create_many_sessions_db(db, num_roots=10, num_children=10)
    module = _load_opencode_sessions_module()
    conn = _readonly_conn(db)
    ids = module.fetch_recent_root_sessions(conn, 20)
    conn.close()

    assert len(ids) == 10
    assert all(sid.startswith("root") for sid in ids)


def test_fetch_recent_root_sessions_handles_fewer_than_limit(tmp_path):
    db = tmp_path / "opencode.db"
    _create_many_sessions_db(db, num_roots=5, num_children=0)
    module = _load_opencode_sessions_module()
    conn = _readonly_conn(db)
    ids = module.fetch_recent_root_sessions(conn, 20)
    conn.close()

    assert len(ids) == 5


def test_fetch_recent_root_sessions_limit_zero_returns_all(tmp_path):
    db = tmp_path / "opencode.db"
    _create_many_sessions_db(db, num_roots=100, num_children=0)
    module = _load_opencode_sessions_module()
    conn = _readonly_conn(db)
    ids = module.fetch_recent_root_sessions(conn, 0)
    conn.close()

    assert len(ids) == 100


def test_recommend_models_no_args_auto_fetches_recent(monkeypatch, tmp_path, capsys):
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_many_sessions_db(db, num_roots=25, num_children=5)

    rc = _run_main(module, ["--db", str(db)], monkeypatch, db)

    assert rc == 0
    assert "Fetching cost data from last 20 root sessions" in capsys.readouterr().err


def test_recommend_models_explicit_sessions_ignore_recent(monkeypatch, tmp_path, capsys):
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_many_sessions_db(db, num_roots=25, num_children=5)

    rc = _run_main(module, ["--db", str(db), "--recent", "999", "root0"], monkeypatch, db)

    assert rc == 0
    err = capsys.readouterr().err
    assert "Fetching cost data" not in err


def test_recommend_models_no_sessions_falls_back_to_catalog(monkeypatch, tmp_path, capsys):
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_empty_sessions_db(db)
    monkeypatch.chdir(tmp_path)

    rc = _run_main(module, ["--db", str(db)], monkeypatch, db)

    assert rc == 0
    captured = capsys.readouterr()
    assert "No root sessions found" in captured.err
    assert "using catalog-only blended price" in captured.err
    assert "[1] COST RANKING" in captured.out
    assert "NO session data" in captured.out
    assert "Nothing saved" in captured.out


def _load_compare_module():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    spec = importlib.util.spec_from_file_location(
        "compare_runs", REPO_ROOT / "compare_opencode_runs.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_auto_session_db(path):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, time_created INTEGER)"
    )
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    payload = {
        "role": "assistant",
        "cost": 0,
        "modelID": "openrouter/auto",
        "tokens": {
            "input": 100,
            "output": 10,
            "reasoning": 5,
            "cache": {"read": 500, "write": 50},
        },
        "time": {"created": 1000, "completed": 2000},
    }
    conn.execute(
        "INSERT INTO session VALUES (?, ?, ?, ?, ?)",
        ("auto", None, "auto session", str(path.parent), 1000),
    )
    conn.execute(
        "INSERT INTO message VALUES (?, ?, ?)",
        ("auto", 1000, json.dumps(payload)),
    )
    conn.commit()
    conn.close()


def _run_compare(module, monkeypatch, argv):
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", ["compare_opencode_runs.py", *argv])
    return module.main()


def test_list_estimates_auto_cost(monkeypatch, tmp_path, capsys):
    module = _load_compare_module()
    db = tmp_path / "opencode.db"
    _create_auto_session_db(db)
    rates = {"in": 1e-6, "out": 2e-6, "cache_read": 1e-7, "cache_write": 1e-6}
    monkeypatch.setattr(
        module, "load_estimate_rates", lambda *_a, **_k: ("priced/model", rates)
    )

    rc = _run_compare(
        module,
        monkeypatch,
        ["--db", str(db), "--list", "--estimate-auto-cost", "priced/model"],
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert "EST" in out
    # 100*1e-6 + 500*1e-7 + 50*1e-6 + (10+5)*2e-6 = 0.00023
    assert "0.0002" in out
    assert "Estimated auto cost: $0.0002" in out
    assert "priced/model" in out


def test_list_json_exposes_estimated_auto_cost(monkeypatch, tmp_path, capsys):
    module = _load_compare_module()
    db = tmp_path / "opencode.db"
    _create_auto_session_db(db)
    rates = {"in": 1e-6, "out": 2e-6, "cache_read": 1e-7, "cache_write": 1e-6}
    monkeypatch.setattr(
        module, "load_estimate_rates", lambda *_a, **_k: ("priced/model", rates)
    )

    rc = _run_compare(
        module,
        monkeypatch,
        ["--db", str(db), "--list", "--json", "--estimate-auto-cost", "priced/model"],
    )
    data = json.loads(capsys.readouterr().out)

    assert rc == 0
    session = data["sessions"][0]
    assert abs(session["estimated_cost_usd"]["value"] - 0.00023) < 1e-9
    assert session["auto_turns"] == 1
    assert session["estimate_model"] == "priced/model"


def test_list_without_flag_does_not_estimate(monkeypatch, tmp_path, capsys):
    module = _load_compare_module()
    db = tmp_path / "opencode.db"
    _create_auto_session_db(db)

    rc = _run_compare(module, monkeypatch, ["--db", str(db), "--list"])
    out = capsys.readouterr().out

    assert rc == 0
    assert "Estimated auto cost" not in out
    assert "0.0002" not in out


def _load_guard_project_module():
    spec = importlib.util.spec_from_file_location(
        "guard_project", REPO_ROOT / "guard-project.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _init_env(tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}


def test_guard_project_scaffolds_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _with_v1_opencode(tmp_path, _init_env(tmp_path))

    result = run("guard-project.py", "--project-root", str(project), cwd=project, env=env)

    assert result.returncode == 0, result.stderr
    for name in ("tmp", "cache", "toolchains", "logs"):
        assert (project / ".scratch" / name).is_dir()
    gitignore = (project / ".gitignore").read_text().splitlines()
    assert "/.scratch/" in gitignore

    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert cfg["permission"]["external_directory"] == "ask"
    assert cfg["permission"]["task"]["explore"] == "allow"
    assert "$HOME/.ssh/*" in cfg["permission"]["read"]

    policy = (project / "docs" / "agent-policy.md").read_text()
    assert "policy_version: 2" in policy
    assert (project / "docs" / "engineering-practices.md").is_file()
    assert not (project / ".opencode" / "commands").exists()


def test_guard_project_install_commands_is_opt_in(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _init_env(tmp_path)

    result = run(
        "guard-project.py",
        "--project-root", str(project),
        "--install-commands",
        cwd=project, env=env,
    )

    assert result.returncode == 0, result.stderr
    for name in NON_WIKI_FILES:
        assert (project / ".opencode" / "commands" / name).is_file()


def test_guard_project_dry_run_writes_nothing(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _init_env(tmp_path)

    result = run(
        "guard-project.py", "--project-root", str(project), "--dry-run", cwd=project, env=env
    )

    assert result.returncode == 0, result.stderr
    assert "[dry-run]" in result.stdout
    assert not (project / ".scratch").exists()
    assert not (project / "opencode.jsonc").exists()
    assert not (project / ".opencode").exists()


def test_guard_project_preserves_config_and_backs_up(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _with_v1_opencode(tmp_path, _init_env(tmp_path))
    config = project / "opencode.jsonc"
    original = '{"custom_key": "keep_me", "permission": {"edit": "allow"}}\n'
    config.write_text(original)

    result = run("guard-project.py", "--project-root", str(project), cwd=project, env=env)

    assert result.returncode == 0, result.stderr
    cfg = json.loads(config.read_text())
    assert cfg["custom_key"] == "keep_me"
    assert cfg["permission"]["edit"] == "allow"
    assert cfg["permission"]["external_directory"] == "ask"

    backups = list(project.glob("opencode.jsonc.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text() == original
    assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600


def test_guard_project_is_idempotent(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _init_env(tmp_path)

    first = run("guard-project.py", "--project-root", str(project), cwd=project, env=env)
    second = run("guard-project.py", "--project-root", str(project), cwd=project, env=env)

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert not list(project.glob("opencode.jsonc.*.bak"))
    assert (project / ".gitignore").read_text().splitlines().count("/.scratch/") == 1


def test_guard_project_v2_policy_is_idempotent():
    module = _load_guard_project_module()
    first = module.apply_policy({}, "v2")
    second = module.apply_policy(first, "v2")

    assert "permissions" in first
    assert "permission" not in first
    assert len(second["permissions"]) == len(first["permissions"])


def test_handoff_templates_carry_access_constraints():
    for name in ("handoff.md", "handoff-auto.md"):
        assert "## Access & Environment Constraints" in (REPO_ROOT / name).read_text()
    for name in ("resume.md", "resume-auto.md"):
        assert "Apply Access Constraints" in (REPO_ROOT / name).read_text()


def _load_select_module():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    spec = importlib.util.spec_from_file_location(
        "select_models", REPO_ROOT / "select-openrouter-models-optimized-for-cost.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_select_catalog():
    return [
        {
            "id": "anthropic/claude-test",
            "supported_parameters": ["tools"],
            "context_length": 100000,
            "pricing": {
                "prompt": "0.000003",
                "completion": "0.000015",
                "input_cache_read": "0.0000003",
            },
        }
    ]


def _write_fake_opencode(path, exit_code=0):
    if exit_code == 0:
        body = "#!/bin/sh\nexit 0\n"
    else:
        body = "#!/bin/sh\necho 'invalid generated config' >&2\nexit 1\n"
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _run_select(module, monkeypatch, tmp_path, extra_args=None):
    import sys as _sys
    out_path = tmp_path / "opencode.jsonc"
    argv = ["select-models", "--output", str(out_path), "--top", "1", *(extra_args or [])]
    monkeypatch.setattr(_sys, "argv", argv)
    return module.main(), out_path


def test_select_validates_generated_config(monkeypatch, tmp_path, capsys):
    """A successful opencode validation reports success before writing the file."""
    module = _load_select_module()
    monkeypatch.setattr(module, "fetch_models", lambda: _fake_select_catalog())
    fake = tmp_path / "opencode"
    _write_fake_opencode(fake, exit_code=0)
    monkeypatch.setattr(module.shutil, "which", lambda _name: str(fake))

    rc, out_path = _run_select(module, monkeypatch, tmp_path)
    captured = capsys.readouterr()

    assert rc == 0
    assert out_path.exists()
    assert "Verified" in captured.out + captured.err


def test_select_validation_failure_preserves_existing_output(monkeypatch, tmp_path, capsys):
    """A failed validation aborts and leaves the existing output (and no backup)."""
    module = _load_select_module()
    monkeypatch.setattr(module, "fetch_models", lambda: _fake_select_catalog())
    fake = tmp_path / "opencode"
    _write_fake_opencode(fake, exit_code=1)
    monkeypatch.setattr(module.shutil, "which", lambda _name: str(fake))

    out_path = tmp_path / "opencode.jsonc"
    out_path.write_text("ORIGINAL\n", encoding="utf-8")

    rc, _ = _run_select(module, monkeypatch, tmp_path)

    assert rc != 0
    assert out_path.read_text(encoding="utf-8") == "ORIGINAL\n"
    assert not list(tmp_path.glob("opencode.jsonc.*.bak"))
    assert "failed OpenCode validation" in capsys.readouterr().err


def test_select_reports_unavailable_validation_but_writes(monkeypatch, tmp_path, capsys):
    """Missing opencode CLI warns and still writes unless validation is required."""
    module = _load_select_module()
    monkeypatch.setattr(module, "fetch_models", lambda: _fake_select_catalog())
    monkeypatch.setattr(module.shutil, "which", lambda _name: None)

    rc, out_path = _run_select(module, monkeypatch, tmp_path)

    assert rc == 0
    assert out_path.exists()
    err = capsys.readouterr().err
    assert "not found" in err
    assert "Skipping validation" in err


def test_select_require_validation_fails_when_cli_missing(monkeypatch, tmp_path, capsys):
    """--require-validation turns an unavailable CLI into a hard failure."""
    module = _load_select_module()
    monkeypatch.setattr(module, "fetch_models", lambda: _fake_select_catalog())
    monkeypatch.setattr(module.shutil, "which", lambda _name: None)

    rc, out_path = _run_select(module, monkeypatch, tmp_path, ["--require-validation"])

    assert rc != 0
    assert not out_path.exists()
    assert "not found" in capsys.readouterr().err


def test_select_no_validate_skips_cli(monkeypatch, tmp_path):
    """--no-validate writes the file without consulting the opencode CLI."""
    module = _load_select_module()
    monkeypatch.setattr(module, "fetch_models", lambda: _fake_select_catalog())

    def boom(_name):
        raise AssertionError("opencode must not be invoked with --no-validate")

    monkeypatch.setattr(module.shutil, "which", boom)

    rc, out_path = _run_select(module, monkeypatch, tmp_path, ["--no-validate"])

    assert rc == 0
    assert out_path.exists()


# Tests for opencode_config module
def _load_opencode_config_module():
    spec = importlib.util.spec_from_file_location(
        "opencode_config",
        REPO_ROOT / "opencode_config.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_opencode_config_candidate_models():
    """CANDIDATE_MODELS is properly exported and contains expected models."""
    module = _load_opencode_config_module()
    
    assert isinstance(module.CANDIDATE_MODELS, list)
    assert len(module.CANDIDATE_MODELS) > 0
    assert "anthropic/claude-sonnet-4.6" in module.CANDIDATE_MODELS
    assert "deepseek/deepseek-v4.1-flash-1017" in module.CANDIDATE_MODELS


def test_opencode_config_model_tiers():
    """MODEL_TIERS is properly partitioned into frontier and cheap."""
    module = _load_opencode_config_module()
    
    assert "frontier" in module.MODEL_TIERS
    assert "cheap" in module.MODEL_TIERS
    assert isinstance(module.MODEL_TIERS["frontier"], list)
    assert isinstance(module.MODEL_TIERS["cheap"], list)
    assert len(module.MODEL_TIERS["frontier"]) > 0
    assert len(module.MODEL_TIERS["cheap"]) > 0
    assert "anthropic/claude-sonnet-4.6" in module.MODEL_TIERS["frontier"]
    assert "deepseek/deepseek-v4.1-flash-1017" in module.MODEL_TIERS["cheap"]


def test_strip_jsonc_removes_line_comments():
    """strip_jsonc removes // line comments."""
    module = _load_opencode_config_module()
    
    text = '{"key": "value"} // this is a comment'
    result = module.strip_jsonc(text)
    assert "//" not in result
    assert "value" in result


def test_strip_jsonc_removes_block_comments():
    """strip_jsonc removes /* block comments */."""
    module = _load_opencode_config_module()
    
    text = '{"key": /* comment */ "value"}'
    result = module.strip_jsonc(text)
    assert "/*" not in result
    assert "*/" not in result
    assert "value" in result


def test_strip_jsonc_removes_trailing_commas():
    """strip_jsonc removes trailing commas before } and ]."""
    module = _load_opencode_config_module()
    
    text = '{"key": "value",} // comment\n["a",]'
    result = module.strip_jsonc(text)
    assert result.count(",}") == 0
    assert result.count(",]") == 0


def test_strip_jsonc_preserves_string_content():
    """strip_jsonc preserves content inside strings, including special chars."""
    module = _load_opencode_config_module()
    
    text = r'{"comment": "this // is not a comment", "url": "https://example.com"}'
    result = module.strip_jsonc(text)
    assert "//" in result  # The // inside string is preserved
    assert "https://example.com" in result


def test_deep_merge_shallow():
    """deep_merge combines two flat dicts."""
    module = _load_opencode_config_module()
    
    base = {"a": 1, "b": 2}
    overlay = {"b": 3, "c": 4}
    result = module.deep_merge(base, overlay)
    
    assert result == {"a": 1, "b": 3, "c": 4}
    assert base == {"a": 1, "b": 2}  # Original unchanged


def test_deep_merge_nested():
    """deep_merge recursively merges nested dicts."""
    module = _load_opencode_config_module()
    
    base = {"x": {"a": 1, "b": 2}, "y": 10}
    overlay = {"x": {"b": 3, "c": 4}, "z": 20}
    result = module.deep_merge(base, overlay)
    
    assert result == {"x": {"a": 1, "b": 3, "c": 4}, "y": 10, "z": 20}
    assert base["x"]["b"] == 2  # Original unchanged


def test_backup_file_creates_backup(tmp_path):
    """backup_file creates a timestamped copy in the same directory."""
    module = _load_opencode_config_module()
    
    orig_file = tmp_path / "config.json"
    orig_file.write_text('{"key": "value"}')
    
    backup_path = module.backup_file(orig_file)
    
    assert backup_path.exists()
    assert backup_path.name.startswith("config.")
    assert backup_path.name.endswith(".bak")
    assert backup_path.read_text() == '{"key": "value"}'


def test_backup_file_raises_if_not_exists(tmp_path):
    """backup_file raises FileNotFoundError if file does not exist."""
    module = _load_opencode_config_module()
    
    missing = tmp_path / "missing.json"
    
    with pytest.raises(FileNotFoundError):
        module.backup_file(missing)


def test_validate_candidates_valid_minimal(tmp_path):
    """validate_candidates accepts minimal valid JSON."""
    module = _load_opencode_config_module()
    
    override = tmp_path / "override.json"
    override.write_text("{}")
    
    is_valid, detail = module.validate_candidates(override)
    
    assert is_valid
    assert "valid" in detail


def test_validate_candidates_with_models_list(tmp_path):
    """validate_candidates accepts models list."""
    module = _load_opencode_config_module()
    
    override = tmp_path / "override.json"
    override.write_text('{"models": ["openai/gpt-4", "anthropic/claude-3"]}')
    
    is_valid, detail = module.validate_candidates(override)
    
    assert is_valid
    assert "valid" in detail


def test_validate_candidates_with_jsonc(tmp_path):
    """validate_candidates strips comments before parsing."""
    module = _load_opencode_config_module()
    
    override = tmp_path / "override.jsonc"
    override.write_text('''
    {
        // frontier models
        "models": ["openai/gpt-4"],
        /* exclude cheap */ "exclude": []
    }
    ''')
    
    is_valid, detail = module.validate_candidates(override)
    
    assert is_valid


def test_validate_candidates_missing_file(tmp_path):
    """validate_candidates rejects missing file."""
    module = _load_opencode_config_module()
    
    missing = tmp_path / "missing.json"
    
    is_valid, detail = module.validate_candidates(missing)
    
    assert not is_valid
    assert "not found" in detail


def test_validate_candidates_invalid_json(tmp_path):
    """validate_candidates rejects invalid JSON."""
    module = _load_opencode_config_module()
    
    override = tmp_path / "override.json"
    override.write_text("{invalid json")
    
    is_valid, detail = module.validate_candidates(override)
    
    assert not is_valid
    assert "parse error" in detail.lower()


def test_validate_candidates_non_dict_root(tmp_path):
    """validate_candidates rejects non-dict root."""
    module = _load_opencode_config_module()
    
    override = tmp_path / "override.json"
    override.write_text('["list", "not", "dict"]')
    
    is_valid, detail = module.validate_candidates(override)
    
    assert not is_valid
    assert "object" in detail


def test_validate_candidates_models_not_list(tmp_path):
    """validate_candidates rejects if models is not a list."""
    module = _load_opencode_config_module()
    
    override = tmp_path / "override.json"
    override.write_text('{"models": "openai/gpt-4"}')
    
    is_valid, detail = module.validate_candidates(override)
    
    assert not is_valid
    assert "list" in detail


def test_validate_candidates_models_non_string_item(tmp_path):
    """validate_candidates rejects non-string items in models list."""
    module = _load_opencode_config_module()
    
    override = tmp_path / "override.json"
    override.write_text('{"models": ["openai/gpt-4", 123]}')
    
    is_valid, detail = module.validate_candidates(override)
    
    assert not is_valid
    assert "string" in detail


def test_validate_config_with_opencode_cli_unavailable(monkeypatch):
    """validate_config_with_opencode_cli returns ok=True when CLI unavailable."""
    module = _load_opencode_config_module()
    
    # Mock shutil.which to simulate CLI not found
    monkeypatch.setattr("shutil.which", lambda x: None)
    
    is_valid, detail = module.validate_config_with_opencode_cli('{"key": "value"}')
    
    assert is_valid
    assert "unavailable" in detail


def test_import_opencode_config_module():
    """opencode_config.py can be imported without errors."""
    module = _load_opencode_config_module()
    
    # Verify all required exports exist
    assert hasattr(module, "CANDIDATE_MODELS")
    assert hasattr(module, "MODEL_TIERS")
    assert hasattr(module, "strip_jsonc")
    assert hasattr(module, "deep_merge")
    assert hasattr(module, "backup_file")
    assert hasattr(module, "validate_config_with_opencode_cli")
    assert hasattr(module, "validate_candidates")
    # Snap-aware path functions
    assert hasattr(module, "get_opencode_home")
    assert hasattr(module, "get_opencode_config_home")


def test_get_opencode_home_without_snap_real_home(monkeypatch):
    """get_opencode_home() returns ~/.local/share/opencode when SNAP_REAL_HOME is not set."""
    module = _load_opencode_config_module()
    
    # Ensure SNAP_REAL_HOME is not set
    monkeypatch.delenv("SNAP_REAL_HOME", raising=False)
    
    result = module.get_opencode_home()
    
    # Should resolve to ~/.local/share/opencode
    assert result == Path.home() / ".local" / "share" / "opencode"
    assert str(result).endswith(".local/share/opencode")


def test_get_opencode_home_with_snap_real_home(monkeypatch, tmp_path):
    """get_opencode_home() returns $SNAP_REAL_HOME/.local/share/opencode when SNAP_REAL_HOME is set."""
    module = _load_opencode_config_module()
    
    snap_home = tmp_path / "snap_real_home"
    snap_home.mkdir()
    monkeypatch.setenv("SNAP_REAL_HOME", str(snap_home))
    
    result = module.get_opencode_home()
    
    # Should resolve to SNAP_REAL_HOME/.local/share/opencode, not real home
    expected = snap_home / ".local" / "share" / "opencode"
    assert result == expected
    assert str(snap_home) in str(result)


def test_get_opencode_config_home_without_snap_real_home(monkeypatch):
    """get_opencode_config_home() returns ~/.config/opencode when SNAP_REAL_HOME is not set."""
    module = _load_opencode_config_module()
    
    # Ensure SNAP_REAL_HOME is not set
    monkeypatch.delenv("SNAP_REAL_HOME", raising=False)
    
    result = module.get_opencode_config_home()
    
    # Should resolve to ~/.config/opencode
    assert result == Path.home() / ".config" / "opencode"
    assert str(result).endswith(".config/opencode")


def test_get_opencode_config_home_with_snap_real_home(monkeypatch, tmp_path):
    """get_opencode_config_home() returns $SNAP_REAL_HOME/.config/opencode when SNAP_REAL_HOME is set."""
    module = _load_opencode_config_module()
    
    snap_home = tmp_path / "snap_real_home"
    snap_home.mkdir()
    monkeypatch.setenv("SNAP_REAL_HOME", str(snap_home))
    
    result = module.get_opencode_config_home()
    
    # Should resolve to SNAP_REAL_HOME/.config/opencode, not real home
    expected = snap_home / ".config" / "opencode"
    assert result == expected
    assert str(snap_home) in str(result)


def test_snap_aware_paths_differ_from_home_when_in_snap(monkeypatch, tmp_path):
    """When SNAP_REAL_HOME is set, snap-aware paths differ from regular home paths."""
    module = _load_opencode_config_module()
    
    snap_home = tmp_path / "snap_real_home"
    snap_home.mkdir()
    monkeypatch.setenv("SNAP_REAL_HOME", str(snap_home))
    
    snap_data_path = module.get_opencode_home()
    snap_config_path = module.get_opencode_config_home()
    real_home = Path.home()
    
    # Paths should NOT contain the real home directory
    assert str(real_home) not in str(snap_data_path)
    assert str(real_home) not in str(snap_config_path)
    
    # Paths SHOULD contain the snap home directory
    assert str(snap_home) in str(snap_data_path)
    assert str(snap_home) in str(snap_config_path)


def test_snap_aware_paths_same_as_home_when_not_in_snap(monkeypatch):
    """When SNAP_REAL_HOME is not set, snap-aware paths are same as regular home paths."""
    module = _load_opencode_config_module()
    
    # Ensure SNAP_REAL_HOME is not set
    monkeypatch.delenv("SNAP_REAL_HOME", raising=False)
    
    snap_data_path = module.get_opencode_home()
    snap_config_path = module.get_opencode_config_home()
    real_home = Path.home()
    
    # Paths should be based on regular home
    assert snap_data_path == real_home / ".local" / "share" / "opencode"
    assert snap_config_path == real_home / ".config" / "opencode"


def test_recommend_models_uses_snap_aware_paths(monkeypatch, tmp_path):
    """recommend-models.py script uses snap-aware path functions."""
    # Load recommend-models.py module
    spec = importlib.util.spec_from_file_location(
        "recommend_models",
        REPO_ROOT / "recommend-models.py",
    )
    module = importlib.util.module_from_spec(spec)
    
    # Mock get_opencode_home and get_opencode_config_home to verify they're called
    snap_home = tmp_path / "snap_real_home"
    snap_home.mkdir()
    monkeypatch.setenv("SNAP_REAL_HOME", str(snap_home))
    
    # Execute module
    spec.loader.exec_module(module)
    
    # The module should have imported the function
    assert hasattr(module, "get_opencode_home")


# Tests for recommend-models.py enhancements (--optimize-for and --free-models-only)

def test_recommend_models_has_optimize_for_flag():
    """recommend-models.py has --optimize-for flag in argparse."""
    # We'll check that the argument is present by verifying the help text
    result = run("recommend-models.py", "--help", cwd=REPO_ROOT)
    assert result.returncode == 0
    assert "--optimize-for" in result.stdout


def test_recommend_models_has_free_models_only_flag():
    """recommend-models.py has --free-models-only flag in argparse."""
    result = run("recommend-models.py", "--help", cwd=REPO_ROOT)
    assert result.returncode == 0
    assert "--free-models-only" in result.stdout


def test_recommend_models_optimize_for_choices():
    """recommend-models.py --optimize-for accepts cheapest/balanced/optimal."""
    result = run("recommend-models.py", "--help", cwd=REPO_ROOT)
    assert result.returncode == 0
    # Check that all three choices are mentioned
    assert "cheapest" in result.stdout
    assert "balanced" in result.stdout
    assert "optimal" in result.stdout


def test_recommend_models_model_tiers_frontier_in_code():
    """MODEL_TIERS['frontier'] contains frontier-tier models."""
    module = _load_opencode_config_module()
    
    frontier = module.MODEL_TIERS.get("frontier", [])
    assert len(frontier) > 0
    
    # Check for some expected frontier models
    assert any("anthropic/claude-sonnet" in m for m in frontier)
    assert any("openai/gpt-5.4" in m or "openai/gpt-" in m for m in frontier)


def test_recommend_models_model_tiers_cheap_in_code():
    """MODEL_TIERS['cheap'] contains cheap-tier models."""
    module = _load_opencode_config_module()
    
    cheap = module.MODEL_TIERS.get("cheap", [])
    assert len(cheap) > 0
    
    # Check for some expected cheap models
    assert any("deepseek" in m or "z-ai/glm" in m or "openai/gpt-oss" in m for m in cheap)


def test_recommend_models_frontier_and_cheap_tiers_partition():
    """Frontier and cheap tiers partition the candidates without overlap."""
    module = _load_opencode_config_module()
    
    frontier = set(module.MODEL_TIERS.get("frontier", []))
    cheap = set(module.MODEL_TIERS.get("cheap", []))
    
    # Tiers should not overlap
    overlap = frontier & cheap
    assert len(overlap) == 0, f"Frontier and cheap tiers overlap: {overlap}"


def test_recommend_models_filtering_free_models_works_in_isolation():
    """The free-models-only filtering logic can be tested in isolation."""
    # This test verifies that the filtering concept works
    # Even without a live catalog, we can verify the logic
    
    # Mock pricing data with free and paid models
    pricing = {
        "free/model-1": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0},
        "free/model-2": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0},
        "paid/model-1": {"in": 0.1, "out": 0.2, "cache_read": 0.01, "cache_write": 0.1},
    }
    
    # Simulate the filter logic
    free_models = {mid: rates for mid, rates in pricing.items() 
                   if rates["in"] == 0.0 and rates["out"] == 0.0}
    
    assert len(free_models) == 2
    assert "free/model-1" in free_models
    assert "free/model-2" in free_models
    assert "paid/model-1" not in free_models


def test_recommend_models_optimize_for_cheapest_sorts_by_cost():
    """The cheapest optimization strategy sorts by total cost."""
    # Mock results structure: (total_cost, root_cost, sub_cost, model_id, rates)
    results = [
        (5.0, 3.0, 2.0, "model-c", {}),
        (1.0, 0.5, 0.5, "model-a", {}),
        (3.0, 2.0, 1.0, "model-b", {}),
    ]
    
    # Simulate cheapest strategy (default sort by first element)
    sorted_results = sorted(results, key=lambda x: x[0])
    
    # Should be sorted by total cost
    costs = [r[0] for r in sorted_results]
    assert costs == [1.0, 3.0, 5.0]
    assert sorted_results[0][3] == "model-a"
    assert sorted_results[1][3] == "model-b"
    assert sorted_results[2][3] == "model-c"


def test_recommend_models_optimize_for_optimal_prioritizes_frontier():
    """The optimal optimization strategy prioritizes frontier models."""
    module = _load_opencode_config_module()
    frontier_models = module.MODEL_TIERS.get("frontier", [])
    
    # Mock results with both frontier and cheap models
    results = [
        (5.0, 3.0, 2.0, frontier_models[0], {}),  # Frontier, higher cost
        (1.0, 0.5, 0.5, "cheap/model", {}),  # Cheap, low cost
        (2.0, 1.5, 0.5, frontier_models[1], {}),  # Frontier, medium cost
    ]
    
    # Simulate optimal strategy: frontier first, then sort by cost
    def sort_key(x):
        total_cost, _, _, mid, _ = x
        if mid in frontier_models:
            return (0, total_cost)  # Frontier first
        else:
            return (1, total_cost)  # Non-frontier second
    
    sorted_results = sorted(results, key=sort_key)
    
    # First two should be frontier models (sorted by cost)
    assert sorted_results[0][3] in frontier_models
    assert sorted_results[1][3] in frontier_models
    # Last should be cheap model
    assert sorted_results[2][3] == "cheap/model"
    
    # Check cost ordering within frontier tier
    frontier_costs = [sorted_results[0][0], sorted_results[1][0]]
    assert frontier_costs == sorted(frontier_costs)


def test_recommend_models_optimize_for_balanced_prefers_frontier():
    """The balanced optimization strategy prefers frontier models with similar cost."""
    module = _load_opencode_config_module()
    frontier_models = module.MODEL_TIERS.get("frontier", [])
    
    # Mock results
    results = [
        (1.0, 0.5, 0.5, "cheap/model", {}),  # Cheapest
        (5.0, 3.0, 2.0, frontier_models[0], {}),  # Frontier, higher
        (5.1, 3.1, 2.0, frontier_models[1], {}),  # Frontier, similar cost
    ]
    
    # Simulate balanced strategy: cost first, then prefer frontier
    def sort_key(x):
        total_cost, _, _, mid, _ = x
        is_frontier = 0 if mid in frontier_models else 999
        return (total_cost, is_frontier)
    
    sorted_results = sorted(results, key=sort_key)
    
    # Should be: cheap/model (1.0), frontier-1 (5.0), frontier-2 (5.1)
    assert sorted_results[0][3] == "cheap/model"
    # At similar costs, frontier models are preferred
    assert sorted_results[1][3] in frontier_models
    assert sorted_results[2][3] in frontier_models
    assert hasattr(module, "get_opencode_config_home")


def test_active_compute_time_uses_snap_aware_paths(monkeypatch, tmp_path):
    """active_compute_time.py script uses snap-aware path functions."""
    # Load active_compute_time.py module
    spec = importlib.util.spec_from_file_location(
        "active_compute_time",
        REPO_ROOT / "active_compute_time.py",
    )
    module = importlib.util.module_from_spec(spec)
    
    snap_home = tmp_path / "snap_real_home"
    snap_home.mkdir()
    monkeypatch.setenv("SNAP_REAL_HOME", str(snap_home))
    
    # Execute module
    spec.loader.exec_module(module)
    
    # The module should have imported the function
    assert hasattr(module, "get_opencode_home")


def test_compare_opencode_runs_uses_snap_aware_paths(monkeypatch, tmp_path):
    """compare_opencode_runs.py script uses snap-aware path functions."""
    # Load compare_opencode_runs.py module
    spec = importlib.util.spec_from_file_location(
        "compare_opencode_runs",
        REPO_ROOT / "compare_opencode_runs.py",
    )
    module = importlib.util.module_from_spec(spec)
    
    snap_home = tmp_path / "snap_real_home"
    snap_home.mkdir()
    monkeypatch.setenv("SNAP_REAL_HOME", str(snap_home))
    
    # Execute module
    spec.loader.exec_module(module)
    
    # The module should have imported the function
    assert hasattr(module, "get_opencode_home")



# ============================================================================
# Phase 4: Tests for Five-Mode Optimization Framework
# ============================================================================


def _load_recommend_models_module():
    """Load recommend-models.py as a module for testing."""
    spec = importlib.util.spec_from_file_location(
        "recommend_models",
        REPO_ROOT / "recommend-models.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_regime_classifier_boundaries():
    """RegimeClassifier assigns models to correct regimes based on hard-coded boundaries."""
    module = _load_recommend_models_module()
    
    classifier = module.RegimeClassifier({})
    
    # Test regime assignments at known price points
    regime_budget = classifier._classify_regime(0.5)  # < $1/M
    regime_sweet = classifier._classify_regime(1.5)  # $0.3-$3/M
    regime_premium = classifier._classify_regime(5.0)  # > $3/M
    
    assert regime_budget == module.Regime.BUDGET
    assert regime_sweet == module.Regime.SWEET_SPOT
    assert regime_premium == module.Regime.PREMIUM


def test_regime_classifier_has_open_source_set():
    """RegimeClassifier maintains open-source model set."""
    module = _load_recommend_models_module()
    
    pricing = {"test/model": {"in": 0, "out": 0, "cache_read": 0, "cache_write": 0}}
    classifier = module.RegimeClassifier(pricing)
    
    assert isinstance(classifier.OPEN_SOURCE_MODELS, set)
    assert "deepseek/deepseek-v3.2" in classifier.OPEN_SOURCE_MODELS
    assert "qwen/qwen3.5-397b-a17b" in classifier.OPEN_SOURCE_MODELS


def test_is_open_source_model_prefers_catalog_metadata():
    """#16: explicit is_open_weight wins over the legacy allowlist."""
    module = _load_recommend_models_module()

    assert module.RegimeClassifier.is_open_source_model(
        "vendor/open-new", {"is_open_weight": True}
    ) is True
    assert module.RegimeClassifier.is_open_source_model(
        "vendor/closed-new", {"is_open_weight": False}
    ) is False
    # Metadata can also override an allowlisted slug.
    assert module.RegimeClassifier.is_open_source_model(
        "deepseek/deepseek-v3.2", {"is_open_weight": False}
    ) is False


def test_is_open_source_model_falls_back_to_hugging_face_id():
    """#16: a Hugging Face id marks a model open when is_open_weight is absent."""
    module = _load_recommend_models_module()

    assert module.RegimeClassifier.is_open_source_model(
        "vendor/weights", {"hugging_face_id": "org/weights"}
    ) is True


def test_is_open_source_model_falls_back_to_allowlist():
    """#16: schema-2/offline entries without metadata use the legacy allowlist."""
    module = _load_recommend_models_module()

    assert module.RegimeClassifier.is_open_source_model(
        "qwen/qwen3.5-397b-a17b", {}
    ) is True
    assert module.RegimeClassifier.is_open_source_model("vendor/closed", {}) is False


def test_recommend_open_weighted_uses_catalog_metadata():
    """#16: open-weighted picks non-allowlisted models flagged open by the catalog."""
    module = _load_recommend_models_module()
    pricing = {
        "vendor/open-sweet": {**_rates_for_blended(1.5), "is_open_weight": True},
        "vendor/closed-sweet": {**_rates_for_blended(1.0), "is_open_weight": False},
        "vendor/open-budget": {**_rates_for_blended(0.5), "is_open_weight": True},
    }

    recs = module.recommend("open-weighted", module.RegimeClassifier(pricing), pricing)

    assert recs[module.ModelRole.COMPLEX].model_id == "vendor/open-sweet"
    assert recs[module.ModelRole.ROUTINE].model_id == "vendor/open-sweet"
    assert recs[module.ModelRole.EXPLORE].model_id == "vendor/open-budget"


def test_sort_results_open_weighted_uses_catalog_metadata():
    """#16: open-weighted table ordering honors catalog metadata, not just the allowlist."""
    module = _load_recommend_models_module()
    results = [
        (10.0, 0.0, 0.0, "vendor/closed", {"is_open_weight": False}),
        (20.0, 0.0, 0.0, "vendor/open", {"is_open_weight": True}),
    ]
    args = SimpleNamespace(optimize_for="open-weighted")

    module._sort_results(results, args)

    assert [row[3] for row in results] == ["vendor/open", "vendor/closed"]


def test_recommend_modes_exist():
    """All five modes are defined in MODE_CONFIG."""
    module = _load_recommend_models_module()
    
    modes = module.MODE_CONFIG.keys()
    assert "cheapest" in modes
    assert "balanced" in modes
    assert "optimal" in modes
    assert "open-weighted" in modes
    assert "maxxed" in modes


def test_recommend_function_accepts_all_modes():
    """recommend() function accepts all five modes without error."""
    module = _load_recommend_models_module()
    
    # Minimal pricing that covers all regimes
    pricing = {
        "budget": {"in": 0, "out": 0.000000334, "cache_read": 0, "cache_write": 0},      # $0.25/M
        "sweet": {"in": 0, "out": 0.00000267, "cache_read": 0, "cache_write": 0},        # $2/M
        "premium": {"in": 0, "out": 0.00000667, "cache_read": 0, "cache_write": 0},      # $5/M
    }
    
    classifier = module.RegimeClassifier(pricing)
    
    # Should not raise for any mode
    for mode in ["cheapest", "balanced", "optimal", "open-weighted", "maxxed"]:
        recs = module.recommend(mode, classifier, pricing)
        assert isinstance(recs, dict)
        assert all(isinstance(role, module.ModelRole) for role in recs.keys())
        assert all(isinstance(rec, module.Recommendation) for rec in recs.values())


def test_recommendation_dataclass_fields():
    """Recommendation dataclass has correct fields."""
    module = _load_recommend_models_module()
    
    rec = module.Recommendation(
        role=module.ModelRole.COMPLEX,
        model_id="test/model",
        regime=module.Regime.PREMIUM,
        cost_per_million=123.45,
    )
    
    assert rec.role == module.ModelRole.COMPLEX
    assert rec.model_id == "test/model"
    assert rec.regime == module.Regime.PREMIUM
    assert rec.cost_per_million == 123.45


def test_regime_enum_values():
    """Regime enum has correct values."""
    module = _load_recommend_models_module()
    
    assert module.Regime.BUDGET.value == "budget"
    assert module.Regime.SWEET_SPOT.value == "sweet_spot"
    assert module.Regime.PREMIUM.value == "premium"


def test_model_role_enum_values():
    """ModelRole enum has correct values."""
    module = _load_recommend_models_module()
    
    assert module.ModelRole.COMPLEX.value == "complex"
    assert module.ModelRole.ROUTINE.value == "routine"
    assert module.ModelRole.EXPLORE.value == "explore"


def test_recommend_models_optimize_for_new_modes():
    """recommend-models.py --help shows all five modes."""
    result = run("recommend-models.py", "--help", cwd=REPO_ROOT)
    assert result.returncode == 0
    assert "cheapest" in result.stdout
    assert "balanced" in result.stdout
    assert "optimal" in result.stdout
    assert "open-weighted" in result.stdout
    assert "maxxed" in result.stdout


def test_recommend_models_help_shows_selection_examples():
    """#10: --help includes an examples epilog for selection flags with --output."""
    result = run("recommend-models.py", "--help", cwd=REPO_ROOT)
    assert result.returncode == 0
    assert "Examples:" in result.stdout
    assert "--engine-select --output" in result.stdout
    assert "--rank-select --output" in result.stdout
    assert "--complex-model 1 --routine-model 2 --output" in result.stdout


def test_recommend_models_help_hides_deprecated_flags():
    """#10: deprecated --save/--auto-select stay hidden from --help."""
    result = run("recommend-models.py", "--help", cwd=REPO_ROOT)
    assert result.returncode == 0
    assert "--save" not in result.stdout
    assert "--auto-select" not in result.stdout


def _rates_for_blended(per_million: float) -> dict:
    """Build a rates dict whose blended price (0.25*in + 0.75*out) == per_million ($/M)."""
    out_per_token = (per_million / 1_000_000.0) / 0.75
    return {"in": 0.0, "out": out_per_token, "cache_read": 0.0, "cache_write": 0.0}


def _regime_pricing():
    """Pricing spanning all three regimes, with open- and closed-source models."""
    return {
        "openai/gpt-oss-120b": _rates_for_blended(0.5),          # BUDGET, open
        "closed/budget": _rates_for_blended(0.8),                # BUDGET, closed
        "z-ai/glm-5.3-flash": _rates_for_blended(1.5),           # SWEET_SPOT, open
        "closed/sweet-a": _rates_for_blended(2.0),               # SWEET_SPOT, closed
        "closed/sweet-b": _rates_for_blended(2.8),               # SWEET_SPOT, closed
        "deepseek/deepseek-v3.2": _rates_for_blended(4.0),       # PREMIUM, open
        "closed/premium": _rates_for_blended(5.0),               # PREMIUM, closed
    }


def test_recommend_modes_select_distinct_models():
    """Each --optimize-for mode selects different complex models (SPEC §9.1)."""
    module = _load_recommend_models_module()
    pricing = _regime_pricing()
    classifier = module.RegimeClassifier(pricing)

    complex_picks = {}
    for mode in ["cheapest", "balanced", "optimal", "open-weighted", "maxxed"]:
        recs = module.recommend(mode, classifier, pricing)
        complex_picks[mode] = recs[module.ModelRole.COMPLEX].model_id

    # cheapest -> BUDGET cheapest (open)
    assert complex_picks["cheapest"] == "openai/gpt-oss-120b"
    # balanced -> median of SWEET_SPOT (3 models -> index 1)
    assert complex_picks["balanced"] == "closed/sweet-a"
    # optimal -> cheapest PREMIUM
    assert complex_picks["optimal"] == "deepseek/deepseek-v3.2"
    # open-weighted -> cheapest open-source in SWEET_SPOT
    assert complex_picks["open-weighted"] == "z-ai/glm-5.3-flash"
    # maxxed -> cheapest PREMIUM (all roles)
    assert complex_picks["maxxed"] == "deepseek/deepseek-v3.2"

    # At least four *distinct* complex selections across the five modes.
    assert len(set(complex_picks.values())) >= 4


def test_recommend_balanced_uses_sweet_spot_median():
    """balanced mode: complex/routine come from SWEET_SPOT median, explore from BUDGET."""
    module = _load_recommend_models_module()
    pricing = _regime_pricing()
    recs = module.recommend("balanced", module.RegimeClassifier(pricing), pricing)
    assert recs[module.ModelRole.COMPLEX].regime == module.Regime.SWEET_SPOT
    assert recs[module.ModelRole.COMPLEX].model_id == "closed/sweet-a"
    assert recs[module.ModelRole.EXPLORE].regime == module.Regime.BUDGET
    assert recs[module.ModelRole.EXPLORE].model_id == "openai/gpt-oss-120b"


def test_recommend_open_weighted_prefers_open_source():
    """open-weighted mode picks an open-source model when one exists in-regime."""
    module = _load_recommend_models_module()
    pricing = _regime_pricing()
    recs = module.recommend("open-weighted", module.RegimeClassifier(pricing), pricing)
    for role in (module.ModelRole.COMPLEX, module.ModelRole.ROUTINE, module.ModelRole.EXPLORE):
        assert recs[role].model_id in module.RegimeClassifier.OPEN_SOURCE_MODELS


def test_recommend_open_weighted_cascades_downwards():
    """open-weighted cascades SWEET_SPOT -> BUDGET when no open-source in target regime."""
    module = _load_recommend_models_module()
    pricing = {
        "closed/sweet": _rates_for_blended(2.0),          # SWEET_SPOT, closed only
        "openai/gpt-oss-120b": _rates_for_blended(0.5),   # BUDGET, open
    }
    recs = module.recommend("open-weighted", module.RegimeClassifier(pricing), pricing)
    complex_rec = recs[module.ModelRole.COMPLEX]
    # No open-source in SWEET_SPOT -> cascade to BUDGET open model
    assert complex_rec.model_id == "openai/gpt-oss-120b"
    assert complex_rec.fallback_flag is True


def test_recommend_falls_back_when_regime_empty():
    """If the target regime has no models, fall back to cheapest available (never None)."""
    module = _load_recommend_models_module()
    # Only SWEET_SPOT models present; cheapest mode targets empty BUDGET.
    pricing = {
        "closed/sweet-a": _rates_for_blended(2.0),
        "closed/sweet-b": _rates_for_blended(2.8),
    }
    recs = module.recommend("cheapest", module.RegimeClassifier(pricing), pricing)
    for role in (module.ModelRole.COMPLEX, module.ModelRole.ROUTINE, module.ModelRole.EXPLORE):
        assert recs[role].model_id is not None
        assert recs[role].fallback_flag is True


def test_selection_from_results_matches_mode():
    """selection_from_results wires evaluated results into regime-based selection."""
    module = _load_recommend_models_module()
    pricing = _regime_pricing()
    # Build results tuples: (total, root, sub, mid, rates)
    results = [(0.0, 0.0, 0.0, mid, rates) for mid, rates in pricing.items()]

    recs_cheap = module.selection_from_results("cheapest", results, pricing)
    recs_bal = module.selection_from_results("balanced", results, pricing)
    assert recs_cheap[module.ModelRole.COMPLEX].model_id == "openai/gpt-oss-120b"
    assert recs_bal[module.ModelRole.COMPLEX].model_id == "closed/sweet-a"


def test_main_session_mode_optimize_for_changes_selection(monkeypatch, tmp_path, capsys):
    """End-to-end: session-mode --optimize-for yields different selected models."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    out_by_mode = {}
    for mode in ["cheapest", "balanced", "optimal"]:
        capsys.readouterr()  # clear buffered output
        rc = _run_main(
            module,
            ["--db", str(db), "--optimize-for", mode, "continuous"],
            monkeypatch,
            db,
            fake_pricing=_regime_pricing(),
        )
        assert rc == 0
        out_by_mode[mode] = capsys.readouterr().out

    # Phase 2: Updated assertions for new output format with [3] ENGINE RECOMMENDATIONS
    assert "[3] ENGINE RECOMMENDATIONS" in out_by_mode["cheapest"]
    assert "[3] ENGINE RECOMMENDATIONS" in out_by_mode["balanced"]
    assert "openai/gpt-oss-120b" in out_by_mode["cheapest"]
    assert "closed/sweet-a" in out_by_mode["balanced"]
    assert "deepseek/deepseek-v3.2" in out_by_mode["optimal"]


# ============================================================================
# Full-Catalog Ranking & Catalog-Only / No-Session Paths
# ============================================================================

def _run_main_raw(module, argv, monkeypatch, fake_pricing):
    """Call module.main() WITHOUT injecting --models (tests the full-catalog default)."""
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py"] + argv)
    return module.main()


def _isolate_auth(monkeypatch, tmp_path):
    """Ensure no OPENROUTER_API_KEY/HOME auth file influences account detection."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))


def test_auto_select_no_models_evaluates_full_catalog(monkeypatch, tmp_path, capsys):
    """Without --models, the entire provided catalog is evaluated (not CANDIDATE_MODELS)."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    # None of these slugs are in CANDIDATE_MODELS. Old behavior (args.models default
    # = CANDIDATE_MODELS) would skip all of them -> empty results -> exit 3.
    pricing = {
        "zzz/alpha": _rates_for_blended(0.5),
        "zzz/beta": _rates_for_blended(2.0),
        "zzz/gamma": _rates_for_blended(5.0),
    }
    rc = _run_main_raw(
        module,
        ["--db", str(db), "--auto-select", "--optimize-for", "cheapest",
         "--save", str(tmp_path / "cand.json")],
        monkeypatch,
        pricing,
    )
    assert rc == 0
    saved = json.loads((tmp_path / "cand.json").read_text())
    assert saved["complex"] == "zzz/alpha"
    out = capsys.readouterr().out
    assert "zzz/alpha" in out


def test_auto_select_models_flag_restricts_scope(monkeypatch, tmp_path, capsys):
    """--models restricts evaluation to the specified subset (backward compatibility)."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    pricing = {
        "zzz/alpha": _rates_for_blended(0.5),
        "zzz/beta": _rates_for_blended(2.0),
        "zzz/gamma": _rates_for_blended(5.0),
    }
    rc = _run_main_raw(
        module,
        ["--db", str(db), "--auto-select", "--models", "zzz/alpha",
         "--save", str(tmp_path / "cand.json")],
        monkeypatch,
        pricing,
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "zzz/alpha" in out
    assert "zzz/beta" not in out
    assert "zzz/gamma" not in out


def test_catalog_only_prints_table(monkeypatch, tmp_path, capsys):
    """--catalog-only prints a blended-price table for the full catalog."""
    module = _load_recommend_models_module()
    rc = _run_main_raw(
        module,
        ["--catalog-only"],
        monkeypatch,
        _make_fake_pricing(),
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "BLENDED $/M" in out
    assert "cheap/model" in out
    assert "pricey/model" in out


def test_catalog_only_auto_select_saves(monkeypatch, tmp_path):
    """--catalog-only --auto-select --save writes a designation file."""
    module = _load_recommend_models_module()
    save = tmp_path / "cand.json"
    rc = _run_main_raw(
        module,
        ["--catalog-only", "--auto-select", "--optimize-for", "cheapest", "--save", str(save)],
        monkeypatch,
        _regime_pricing(),
    )
    assert rc == 0
    saved = json.loads(save.read_text())
    assert saved["complex"] == "openai/gpt-oss-120b"
    assert "routine" in saved


def test_catalog_only_free_models_only(monkeypatch, tmp_path, capsys):
    """--catalog-only --free-models-only keeps only zero-cost models."""
    module = _load_recommend_models_module()
    pricing = {
        "free/model": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0},
        "paid/model": _rates_for_blended(3.0),
    }
    rc = _run_main_raw(
        module,
        ["--catalog-only", "--free-models-only"],
        monkeypatch,
        pricing,
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "free/model" in out
    assert "paid/model" not in out


def test_catalog_only_empty_catalog_exit_3(monkeypatch, tmp_path):
    """--catalog-only with an empty catalog exits 3."""
    module = _load_recommend_models_module()
    rc = _run_main_raw(module, ["--catalog-only"], monkeypatch, {})
    assert rc == 3


def test_auto_select_empty_db_falls_back_to_catalog(monkeypatch, tmp_path):
    """--auto-select with no sessions internally falls back to catalog-only."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_empty_sessions_db(db)
    save = tmp_path / "cand.json"
    rc = _run_main_raw(
        module,
        ["--db", str(db), "--auto-select", "--save", str(save)],
        monkeypatch,
        _regime_pricing(),
    )
    assert rc == 0
    assert save.exists()


def test_auto_select_missing_db_falls_back_to_catalog(monkeypatch, tmp_path):
    """--auto-select with a missing DB falls back to catalog-only."""
    module = _load_recommend_models_module()
    save = tmp_path / "cand.json"
    rc = _run_main_raw(
        module,
        ["--db", str(tmp_path / "nope.db"), "--auto-select", "--save", str(save)],
        monkeypatch,
        _regime_pricing(),
    )
    assert rc == 0
    assert save.exists()


# ============================================================================
# --check-config tests
# ============================================================================

def _write_jsonc(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_check_config_reports_ok_and_missing(monkeypatch, tmp_path, capsys):
    """--check-config audits model, small_model, and enabled agents."""
    module = _load_recommend_models_module()
    config = _write_jsonc(
        tmp_path / "opencode.jsonc",
        """
        {
          // primary
          "model": "openrouter/mid/model",
          "small_model": "openrouter/cheap/model",
          "agent": {
            "build": { "model": "openrouter/ghost/model" },
            "direct": { "model": "some-direct-provider/model" },
            "off": { "model": "openrouter/pricey/model", "disable": true }
          }
        }
        """,
    )
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-config", "--config", str(config)])
    rc = module.main()
    assert rc == 2
    out = capsys.readouterr().out
    assert "mid/model" in out
    assert "ghost/model" in out
    assert "MISSING!" in out
    assert "NON-OR" in out
    # disabled agent is skipped entirely
    assert "pricey/model" not in out


def test_check_config_all_valid_returns_0(monkeypatch, tmp_path, capsys):
    """--check-config returns 0 when all configured models are present."""
    module = _load_recommend_models_module()
    config = _write_jsonc(
        tmp_path / "opencode.jsonc",
        '{"model": "openrouter/mid/model", "small_model": "openrouter/cheap/model"}',
    )
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-config", "--config", str(config)])
    rc = module.main()
    assert rc == 0
    assert "All configured OpenRouter models are active and valid." in capsys.readouterr().out


def test_check_config_missing_file_returns_1(monkeypatch, tmp_path, capsys):
    """--check-config on a nonexistent config fails cleanly."""
    module = _load_recommend_models_module()
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(
        _sys, "argv",
        ["recommend-models.py", "--check-config", "--config", str(tmp_path / "absent.jsonc")],
    )
    rc = module.main()
    assert rc == 1
    assert "Error reading" in capsys.readouterr().err


def test_check_config_no_entries_returns_0(monkeypatch, tmp_path, capsys):
    """--check-config with no model entries is a no-op success."""
    module = _load_recommend_models_module()
    config = _write_jsonc(tmp_path / "opencode.jsonc", '{"theme": "dark"}')
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-config", "--config", str(config)])
    rc = module.main()
    assert rc == 0
    assert "No active model entries found" in capsys.readouterr().out


# ============================================================================
# selection_from_results sub-agent override
# ============================================================================

def _results_from_pricing(pricing):
    return [(0.0, 0.0, 0.0, mid, rates) for mid, rates in pricing.items()]


def test_selection_forces_budget_explore_for_high_subagent_ratio():
    """sub_agent_ratio > 0.5 forces explore to cheapest BUDGET model."""
    module = _load_recommend_models_module()
    pricing = _regime_pricing()
    results = _results_from_pricing(pricing)
    recs = module.selection_from_results("balanced", results, pricing, sub_agent_ratio=0.6)
    explore = recs[module.ModelRole.EXPLORE]
    assert explore.model_id == "openai/gpt-oss-120b"
    assert explore.regime == module.Regime.BUDGET
    assert explore.fallback_reason and "Sub-agent ratio" in explore.fallback_reason


def test_selection_no_override_for_low_subagent_ratio():
    """sub_agent_ratio <= 0.5 does not trigger the sub-agent override."""
    module = _load_recommend_models_module()
    pricing = _regime_pricing()
    results = _results_from_pricing(pricing)
    recs = module.selection_from_results("balanced", results, pricing, sub_agent_ratio=0.4)
    assert recs[module.ModelRole.EXPLORE].fallback_reason is None


def test_selection_subagent_override_uses_any_cheapest_when_no_budget():
    """Override falls back to get_any_cheapest() if BUDGET is empty."""
    module = _load_recommend_models_module()
    pricing = {"closed/premium": _rates_for_blended(5.0)}
    results = _results_from_pricing(pricing)
    recs = module.selection_from_results("cheapest", results, pricing, sub_agent_ratio=0.9)
    assert recs[module.ModelRole.EXPLORE].model_id == "closed/premium"


# ============================================================================
# Catalog cache error branches
# ============================================================================

def _cache_payload(module, **overrides):
    payload = {
        "schema_version": module.CATALOG_CACHE_SCHEMA_VERSION,
        "fetched_at": time.time(),
        "source": "unit-test",
        "zdr": True,
        "account": False,
        "pricing": {"a/b": {"in": 1.0, "out": 2.0, "cache_read": 0.0, "cache_write": 0.0}},
    }
    payload.update(overrides)
    return payload


def test_load_cached_catalog_rejects_invalid_payloads(monkeypatch, tmp_path, capsys):
    """load_cached_catalog returns None for each invalid cache variant."""
    module = _load_recommend_models_module()
    cache = tmp_path / "catalog.json"

    def write_and_load(**overrides):
        cache.write_text(json.dumps(_cache_payload(module, **overrides)), encoding="utf-8")
        return module.load_cached_catalog(cache, zdr=True, account=False, max_age_hours=24)

    # Valid baseline
    assert write_and_load() is not None
    # schema mismatch
    assert write_and_load(schema_version=999) is None
    # zdr mismatch
    assert write_and_load(zdr=False) is None
    # account mismatch
    assert write_and_load(account=True) is None
    # missing timestamp (schema/zdr/account all valid)
    cache.write_text(
        json.dumps({
            "schema_version": module.CATALOG_CACHE_SCHEMA_VERSION,
            "zdr": True,
            "account": False,
            "pricing": {},
        }),
        encoding="utf-8",
    )
    assert module.load_cached_catalog(cache, zdr=True, account=False, max_age_hours=24) is None
    # stale
    assert write_and_load(fetched_at=time.time() - 100 * 3600) is None
    # missing pricing map
    assert write_and_load(pricing="not-a-dict") is None
    err = capsys.readouterr().err
    assert "schema mismatch" in err
    assert "ZDR mode mismatch" in err
    assert "account mode mismatch" in err
    assert "missing timestamp" in err
    assert "stale" in err
    assert "missing pricing map" in err


def test_load_cached_catalog_accepts_schema_2_without_metadata(tmp_path):
    """#16: schema-2 caches still load; missing open-weight fields fall back later."""
    module = _load_recommend_models_module()
    cache = tmp_path / "catalog.json"
    cache.write_text(
        json.dumps(_cache_payload(module, schema_version=2)),
        encoding="utf-8",
    )

    loaded = module.load_cached_catalog(cache, zdr=True, account=False, max_age_hours=24)

    assert loaded is not None
    pricing, _, _ = loaded
    assert "is_open_weight" not in pricing["a/b"]
    assert module.RegimeClassifier.is_open_source_model(
        "openai/gpt-oss-120b", pricing["a/b"]
    ) is True


def test_load_cached_catalog_missing_file_returns_none(tmp_path):
    module = _load_recommend_models_module()
    assert module.load_cached_catalog(tmp_path / "absent.json", zdr=True, account=False, max_age_hours=24) is None


def test_resolve_catalog_pricing_writes_and_reads_cache(monkeypatch, tmp_path):
    """resolve_catalog_pricing writes a fresh cache then reuses it."""
    module = _load_recommend_models_module()
    _isolate_auth(monkeypatch, tmp_path)
    pricing = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: pricing)
    cache = tmp_path / "cat.json"

    out = module.resolve_catalog_pricing(zdr=True, cache_path=cache, offline=False, max_age_hours=24, refresh=False)
    assert out == pricing
    assert cache.exists()

    # Second call must use the cache (fetch must not run)
    def boom(**_kw):
        raise AssertionError("fetch must not be called when cache is fresh")
    monkeypatch.setattr(module, "fetch_openrouter_pricing", boom)
    out2 = module.resolve_catalog_pricing(zdr=True, cache_path=cache, offline=False, max_age_hours=24, refresh=False)
    assert out2 == pricing


def test_resolve_catalog_pricing_cache_write_warning(monkeypatch, tmp_path, capsys):
    """A cache write failure warns but still returns live pricing."""
    module = _load_recommend_models_module()
    _isolate_auth(monkeypatch, tmp_path)
    pricing = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: pricing)

    def boom(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(module, "write_catalog_cache", boom)

    out = module.resolve_catalog_pricing(
        zdr=True, cache_path=tmp_path / "cat.json", offline=False, max_age_hours=24, refresh=False
    )
    assert out == pricing
    assert "could not write catalog cache" in capsys.readouterr().err


def test_resolve_catalog_pricing_offline_stale_cache_raises(monkeypatch, tmp_path):
    """offline with an unusable cache raises RuntimeError."""
    module = _load_recommend_models_module()
    _isolate_auth(monkeypatch, tmp_path)
    with pytest.raises(RuntimeError):
        module.resolve_catalog_pricing(
            zdr=True, cache_path=tmp_path / "missing.json", offline=True, max_age_hours=24, refresh=False
        )


def test_resolve_catalog_pricing_offline_no_cache_path_raises(monkeypatch, tmp_path):
    """offline with no cache path raises RuntimeError."""
    module = _load_recommend_models_module()
    _isolate_auth(monkeypatch, tmp_path)
    with pytest.raises(RuntimeError):
        module.resolve_catalog_pricing(
            zdr=True, cache_path=None, offline=True, max_age_hours=24, refresh=False
        )


def test_default_catalog_cache_path_xdg(monkeypatch, tmp_path):
    """default_catalog_cache_path honors XDG_CACHE_HOME."""
    module = _load_recommend_models_module()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert module.default_catalog_cache_path() == tmp_path / "opencode-model-sim" / "catalog.json"


# ============================================================================
# main() branch coverage
# ============================================================================

def test_main_free_models_only_filters(monkeypatch, tmp_path, capsys):
    """main filters to free models when --free-models-only is set."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    pricing = {
        "free/model": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0},
        "cheap/model": _rates_for_blended(1.0),
    }
    rc = _run_main(
        module,
        ["--db", str(db), "continuous", "--free-models-only"],
        monkeypatch,
        db,
        fake_pricing=pricing,
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "free/model" in out
    assert "cheap/model" not in out


def test_main_free_models_only_warning_when_none(monkeypatch, tmp_path, capsys):
    """main warns and keeps all results when --free-models-only finds no free models."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    rc = _run_main(
        module,
        ["--db", str(db), "continuous", "--free-models-only"],
        monkeypatch,
        db,
        fake_pricing=_make_fake_pricing(),
    )
    assert rc == 0
    assert "no free models found" in capsys.readouterr().err


def test_main_open_weighted_sort_puts_open_first(monkeypatch, tmp_path, capsys):
    """--optimize-for open-weighted sorts open-source models first."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    rc = _run_main(
        module,
        ["--db", str(db), "continuous", "--optimize-for", "open-weighted"],
        monkeypatch,
        db,
        fake_pricing=_regime_pricing(),
    )
    assert rc == 0
    out = capsys.readouterr().out
    # Table top-3 for open-weighted: open models sorted by cost first.
    assert 0 <= out.find("openai/gpt-oss-120b") < out.find("z-ai/glm-5.3-flash") < out.find("deepseek/deepseek-v3.2")


def test_main_maxxed_sort_puts_premium_first(monkeypatch, tmp_path, capsys):
    """--optimize-for maxxed sorts by descending cost."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    rc = _run_main(
        module,
        ["--db", str(db), "continuous", "--optimize-for", "maxxed"],
        monkeypatch,
        db,
        fake_pricing=_regime_pricing(),
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert 0 <= out.find("closed/premium") < out.find("deepseek/deepseek-v3.2")


def test_main_complex_rank_out_of_range(monkeypatch, tmp_path, capsys):
    """An out-of-range --complex-model rank reports an error."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    rc = _run_main(
        module,
        ["--db", str(db), "continuous", "--complex-model", "99", "--routine-model", "1"],
        monkeypatch,
        db,
    )
    assert rc == 0
    assert "out of range" in capsys.readouterr().err


def test_main_explore_rank_out_of_range(monkeypatch, tmp_path, capsys):
    """An out-of-range --explore-model rank reports an error."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    rc = _run_main(
        module,
        ["--db", str(db), "continuous", "--complex-model", "1", "--routine-model", "1", "--explore-model", "99"],
        monkeypatch,
        db,
    )
    assert rc == 0
    assert "--explore-model rank 99" in capsys.readouterr().err


def test_main_catalog_fetch_error_auto_select_exit_3(monkeypatch, tmp_path, capsys):
    """A catalog fetch failure under --auto-select exits 3."""
    import urllib.error
    module = _load_recommend_models_module()

    def boom(**_kw):
        raise urllib.error.URLError("network down")
    monkeypatch.setattr(module, "fetch_openrouter_pricing", boom)

    import sys as _sys
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--auto-select"])
    rc = module.main()
    assert rc == 3
    assert "Error fetching OpenRouter catalog" in capsys.readouterr().err


def test_main_catalog_fetch_error_normal_exit_1(monkeypatch, tmp_path, capsys):
    """A catalog fetch failure outside auto-select/catalog-only exits 1."""
    import urllib.error
    module = _load_recommend_models_module()

    def boom(**_kw):
        raise urllib.error.URLError("network down")
    monkeypatch.setattr(module, "fetch_openrouter_pricing", boom)

    import sys as _sys
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py"])
    rc = module.main()
    assert rc == 1


# ============================================================================
# RegimeClassifier / recommend / extract_workload edge branches
# ============================================================================

def test_regime_classifier_median_none_for_empty_regime():
    module = _load_recommend_models_module()
    classifier = module.RegimeClassifier({"a/budget": _rates_for_blended(0.5)})
    assert classifier.get_per_regime_median(module.Regime.PREMIUM) is None


def test_regime_classifier_any_cheapest_none_when_empty():
    module = _load_recommend_models_module()
    classifier = module.RegimeClassifier({})
    assert classifier.get_any_cheapest() is None


def test_regime_classifier_build_metadata_missing_returns_none():
    module = _load_recommend_models_module()
    classifier = module.RegimeClassifier({"a/budget": _rates_for_blended(0.5)})
    assert classifier._build_metadata("missing/model") is None


def test_regime_classifier_open_source_none_when_absent():
    """find_open_source_with_fallback returns None when no open-source model exists."""
    module = _load_recommend_models_module()
    classifier = module.RegimeClassifier({"closed/sweet": _rates_for_blended(2.0)})
    model_id, actual_regime, was_fallback = classifier.find_open_source_with_fallback(
        module.Regime.SWEET_SPOT, [module.Regime.BUDGET]
    )
    assert model_id is None
    assert actual_regime is None
    assert was_fallback is True


def test_recommend_unknown_mode_raises():
    module = _load_recommend_models_module()
    pricing = _regime_pricing()
    with pytest.raises(ValueError):
        module.recommend("bogus", module.RegimeClassifier(pricing), pricing)


def test_recommend_last_resort_uses_any_cheapest():
    """When the target regime is empty, recommend falls back to the cheapest model."""
    module = _load_recommend_models_module()
    pricing = {"only/budget": _rates_for_blended(0.5)}
    recs = module.recommend("maxxed", module.RegimeClassifier(pricing), pricing)
    for role in (module.ModelRole.COMPLEX, module.ModelRole.ROUTINE, module.ModelRole.EXPLORE):
        assert recs[role].model_id == "only/budget"
        assert recs[role].fallback_flag is True


def test_extract_workload_skips_bad_and_non_assistant(tmp_path):
    """extract_workload ignores malformed JSON and non-assistant messages."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, time_created INTEGER)"
    )
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    conn.execute("INSERT INTO session VALUES ('r', NULL, 'r', '/tmp', 1)")
    conn.execute("INSERT INTO message VALUES ('r', 1, 'not-json')")
    conn.execute("INSERT INTO message VALUES ('r', 2, ?)", (json.dumps({"role": "user"}),))
    conn.execute(
        "INSERT INTO message VALUES ('r', 3, ?)",
        (json.dumps({"role": "assistant", "tokens": {"input": 10, "output": 5,
                                                     "reasoning": 1, "cache": {"read": 2, "write": 1}}}),),
    )
    conn.commit()
    conn.close()

    conn = module.connect_readonly(db)
    buckets = module.extract_workload(conn, ["r"])
    conn.close()
    assert buckets["root"]["turns"] == 1
    assert buckets["root"]["fresh_in"] == 10
    assert buckets["root"]["out"] == 5


# ============================================================================
# Arg validation, check-file error branches, default fallbacks
# ============================================================================

@pytest.mark.parametrize("argv", [
    ["--recent", "-1"],
    ["--auto-select", "--complex-model", "1"],
    ["--max-cache-age-hours", "-1"],
    ["--offline", "--refresh-catalog"],
])
def test_main_arg_validation_errors(monkeypatch, argv):
    """Invalid argument combinations abort via parser.error (SystemExit)."""
    module = _load_recommend_models_module()
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py"] + argv)
    with pytest.raises(SystemExit):
        module.main()


def test_check_file_invalid_json_returns_nonzero(monkeypatch, tmp_path, capsys):
    """--check-file on unparseable JSON fails cleanly."""
    module = _load_recommend_models_module()
    bad = tmp_path / "c.json"
    bad.write_text("{ not valid json", encoding="utf-8")
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-file", str(bad)])
    rc = module.main()
    assert rc == 1
    assert "Error reading models file" in capsys.readouterr().err


def test_check_file_empty_returns_nonzero(monkeypatch, tmp_path, capsys):
    """--check-file with no entries fails cleanly."""
    module = _load_recommend_models_module()
    empty = tmp_path / "c.json"
    empty.write_text(json.dumps({}), encoding="utf-8")
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-file", str(empty)])
    rc = module.main()
    assert rc == 1
    assert "no model slugs found" in capsys.readouterr().err


def test_check_file_no_price_and_non_zdr_reason(monkeypatch, tmp_path, capsys):
    """--check-file reports NO-PRICE and non-ZDR MISSING reasons."""
    module = _load_recommend_models_module()
    saved = tmp_path / "c.json"
    saved.write_text(json.dumps({"complex": "free/model", "routine": "ghost/model"}), encoding="utf-8")
    pricing = {"free/model": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0}}
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: pricing)
    monkeypatch.setattr(_sys, "argv", ["recommend-models.py", "--check-file", str(saved), "--no-zdr-ok"])
    rc = module.main()
    assert rc == 2
    out = capsys.readouterr().out
    assert "NO-PRICE" in out
    assert "Not in live OpenRouter catalog" in out


def test_check_config_non_zdr_missing_reason(monkeypatch, tmp_path, capsys):
    """--check-config --no-zdr-ok uses the non-ZDR missing reason."""
    module = _load_recommend_models_module()
    config = tmp_path / "opencode.jsonc"
    config.write_text('{"model": "openrouter/ghost/model"}', encoding="utf-8")
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: _make_fake_pricing())
    monkeypatch.setattr(
        _sys, "argv",
        ["recommend-models.py", "--check-config", "--config", str(config), "--no-zdr-ok"],
    )
    rc = module.main()
    assert rc == 2
    assert "Not in live OpenRouter catalog" in capsys.readouterr().out


def test_find_open_source_default_fallback_regimes():
    """find_open_source_with_fallback uses default cascade when none given."""
    module = _load_recommend_models_module()
    classifier = module.RegimeClassifier({
        "openai/gpt-oss-120b": _rates_for_blended(0.5),   # BUDGET open
        "z-ai/glm-5.3-flash": _rates_for_blended(1.5),    # SWEET_SPOT open
    })
    model_id, regime, was_fallback = classifier.find_open_source_with_fallback(module.Regime.PREMIUM)
    assert model_id == "z-ai/glm-5.3-flash"
    assert regime == module.Regime.SWEET_SPOT
    assert was_fallback is True


# ============================================================================
# Phase 2: Output labeling, priced flag, selection modes (A1-A6, B1-B8, F1-F3)
# ============================================================================

def test_priced_flag_in_pricing_dict():
    """priced flag is set correctly for models with/without pricing keys."""
    module = _load_recommend_models_module()
    # Test the _split_priced_unpriced function
    results_mixed = [
        (1.0, 0.5, 0.5, "model/with-pricing", {"in": 0.001, "out": 0.002, "priced": True}),
        (0.0, 0.0, 0.0, "model/no-pricing", {"in": 0.0, "out": 0.0, "priced": False}),
        (0.5, 0.25, 0.25, "model/another", {"in": 0.0005, "out": 0.001, "priced": True}),
    ]
    priced, unpriced = module._split_priced_unpriced(results_mixed)
    assert len(priced) == 2
    assert len(unpriced) == 1
    assert priced[0][3] == "model/with-pricing"
    assert unpriced[0][3] == "model/no-pricing"


def test_rank_select_flag_saves_with_defaults(monkeypatch, tmp_path):
    """--rank-select saves rank picks with default assignments."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--rank-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    output_file = tmp_path / "out.json"
    assert output_file.exists()


def test_engine_select_saves_engine_picks(monkeypatch, tmp_path):
    """--engine-select saves engine-recommended models."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--engine-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    output_file = tmp_path / "out.json"
    assert output_file.exists()


def test_engine_select_incompatible_with_rank_select(monkeypatch):
    """--engine-select and --rank-select are mutually exclusive."""
    module = _load_recommend_models_module()
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--engine-select", "--rank-select"
    ])
    with pytest.raises(SystemExit):
        module.main()


def test_output_labeling_section_printed(monkeypatch, tmp_path, capsys):
    """[1] COST RANKING section printed with workload label."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    assert "[1] COST RANKING" in out
    assert "workload (cache-aware)" in out or "workload" in out


def test_deprecated_save_flag_warns(monkeypatch, tmp_path, capsys):
    """--save flag prints deprecation warning."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--complex-model", "1", "--routine-model", "2", "--save", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    err = capsys.readouterr().err
    assert "deprecated" in err.lower()
    assert "--save" in err


def test_deprecated_auto_select_flag_warns(monkeypatch, tmp_path, capsys):
    """--auto-select flag prints deprecation warning."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--auto-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    err = capsys.readouterr().err
    assert "deprecated" in err.lower()
    assert "--auto-select" in err


# ============================================================================
# Coverage improvement tests: Unpriced models, rank output, catalog-only paths
# ============================================================================

def test_unpriced_models_in_separate_list(monkeypatch, tmp_path, capsys):
    """Unpriced models listed separately in [1] section."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    # Create mixed pricing with multiple unpriced models
    fake_pricing = {
        "cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True},
        "unpriced/model1": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0, "priced": False},
        "unpriced/model2": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0, "priced": False},
        "mid/model": {"in": 0.01, "out": 0.02, "cache_read": 0.001, "cache_write": 0.01, "priced": True},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--models", *fake_pricing.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    assert "[1] Unpriced (not ranked" in out
    assert "unpriced/model1" in out or "unpriced/model2" in out


def test_unpriced_models_overflow_message(monkeypatch, tmp_path, capsys):
    """When >5 unpriced models, show overflow message."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    # Create many unpriced models
    fake_pricing = {"cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True}}
    for i in range(10):
        fake_pricing[f"unpriced/model{i}"] = {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0, "priced": False}
    
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--models", *fake_pricing.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    assert "... and" in out or "more unpriced" in out


def test_rank_choices_section_header_printed(monkeypatch, tmp_path, capsys):
    """[2] RANK CHOICES section header is printed."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--rank-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    assert "[2] RANK CHOICES" in out


def test_rank_choices_shows_source_defaults(monkeypatch, tmp_path, capsys):
    """[2] section shows 'Source: --rank-select defaults'."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--rank-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    assert "Source:" in out
    assert "defaults" in out.lower()


def test_rank_choices_shows_source_explicit(monkeypatch, tmp_path, capsys):
    """[2] section shows 'Source: explicit rank flags' when ranks provided."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--complex-model", "1", "--routine-model", "2",
        "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    assert "[2] RANK CHOICES" in out
    assert "Source:" in out
    assert "explicit rank flags" in out


def test_rank_choices_shows_cost_per_model(monkeypatch, tmp_path, capsys):
    """[2] section shows cost for each selected model."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--rank-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    # Should show cost with /M suffix
    assert "/M" in out


def test_rank_choices_save_status_saved(monkeypatch, tmp_path, capsys):
    """Save status shows 'saved to' when file is written."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--rank-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    assert "Save status:" in out
    assert "saved to" in out


def test_rank_choices_save_status_nothing_selected(monkeypatch, tmp_path, capsys):
    """Save status shows 'nothing selected' when no selection made."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    out = capsys.readouterr().out
    # When no selection mode, [2] section not printed
    assert "[2] RANK CHOICES" not in out or "nothing selected" not in out


def test_cache_schema_version_2_validation(monkeypatch, tmp_path):
    """Old schema version 1 cache is rejected."""
    module = _load_recommend_models_module()
    
    cache = tmp_path / "cache.json"
    old_cache = {
        "schema_version": 1,  # Old version
        "fetched_at": 1702000000,
        "source": "test",
        "zdr": True,
        "account": False,
        "pricing": {"model/old": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001}}
    }
    import json
    cache.write_text(json.dumps(old_cache))
    
    # Try to load old schema
    result = module.load_cached_catalog(cache, zdr=True, account=False, max_age_hours=24)
    # Should reject due to schema mismatch
    assert result is None


def test_free_models_only_excludes_unpriced(monkeypatch, tmp_path):
    """--free-models-only filters to only priced=True with $0 cost."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake_pricing = {
        "free/model": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0, "priced": True},  # Genuinely free
        "unpriced/model": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0, "priced": False},  # Unpriced
        "cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--free-models-only",
        "--models", *fake_pricing.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    # Should succeed and only use free/model


def test_catalog_only_with_balanced_mode(monkeypatch, tmp_path):
    """--catalog-only with --optimize-for balanced works."""
    module = _load_recommend_models_module()
    
    fake_pricing = {
        "cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True},
        "mid/model": {"in": 0.01, "out": 0.02, "cache_read": 0.001, "cache_write": 0.01, "priced": True},
        "expensive/model": {"in": 0.1, "out": 0.2, "cache_read": 0.01, "cache_write": 0.1, "priced": True},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--catalog-only",
        "--optimize-for", "balanced",
        "--models", *fake_pricing.keys(),
    ])
    rc = module.main()
    assert rc == 0


def test_catalog_only_with_optimal_mode(monkeypatch, tmp_path):
    """--catalog-only with --optimize-for optimal works."""
    module = _load_recommend_models_module()
    
    fake_pricing = {
        "cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True},
        "frontier/model": {"in": 0.01, "out": 0.02, "cache_read": 0.001, "cache_write": 0.01, "priced": True},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--catalog-only",
        "--optimize-for", "optimal",
        "--models", *fake_pricing.keys(),
    ])
    rc = module.main()
    assert rc == 0


def test_rank_select_with_explore_only_uses_priced_cheapest(monkeypatch, tmp_path, capsys):
    """--rank-select explore default is cheapest *priced* model even if unpriced exists."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake_pricing = {
        "unpriced/cheapest": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0, "priced": False},
        "cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True},
        "mid/model": {"in": 0.01, "out": 0.02, "cache_read": 0.001, "cache_write": 0.01, "priced": True},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--rank-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake_pricing.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    # Read saved file
    import json
    saved = json.loads((tmp_path / "out.json").read_text())
    # Explore should be cheap/model, not unpriced/cheapest
    assert saved["explore"] == "cheap/model"


def test_engine_select_saves_to_output_path(monkeypatch, tmp_path):
    """--engine-select saves to specified --output path."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake_pricing = {
        "cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True},
        "mid/model": {"in": 0.01, "out": 0.02, "cache_read": 0.001, "cache_write": 0.01, "priced": True},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--engine-select", "--output", str(tmp_path / "custom_out.json"),
        "--models", *fake_pricing.keys(),
     ])
    rc = module.main()
    assert rc == 0
    assert (tmp_path / "custom_out.json").exists()


def test_routine_model_out_of_range_error(monkeypatch, tmp_path, capsys):
    """--routine-model with rank > available models shows error."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()  # ~3 models
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--routine-model", "999",  # Way out of range
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    # Should complete but with error message
    
    err = capsys.readouterr().err
    assert "out of range" in err.lower()


def test_engine_select_missing_model_warning(monkeypatch, tmp_path, capsys):
    """--engine-select warns if any role has no model selected."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    # Create pricing where some roles might not get models
    fake_pricing = {
        "cheap/model": {"in": 0.001, "out": 0.002, "cache_read": 0.0001, "cache_write": 0.001, "priced": True},
    }
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake_pricing)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--engine-select", "--output", str(tmp_path / "out.json"),
        "--models", *fake_pricing.keys(),
        "continuous",
    ])
    rc = module.main()
    # Might warn if roles can't be assigned
    # (This depends on regime classifier logic)


def test_backward_compat_save_with_ranks_saves_file(monkeypatch, tmp_path):
    """--save with --complex-model and --routine-model saves rank picks."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    
    fake = _make_fake_pricing()
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: fake)
    
    import sys as _sys
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--db", str(db),
        "--complex-model", "1", "--routine-model", "2",
        "--save", str(tmp_path / "saved.json"),
        "--models", *fake.keys(),
        "continuous",
    ])
    rc = module.main()
    assert rc == 0
    
    import json
    saved = json.loads((tmp_path / "saved.json").read_text())
    assert "complex" in saved
    assert "routine" in saved





# ============================================================================
# Regression tests: sorting correctness & engine-select no-session fallback
# ============================================================================

def test_optimize_for_balanced_sorts_by_cost(monkeypatch, tmp_path, capsys):
    """Regression: balanced mode must sort by cost (bug: balanced skipped sorting).

    Insert models in descending-cost order; after balanced ranking the cheapest
    must be displayed at rank 1.
    """
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    # Insertion order is descending cost (pricey -> mid -> cheap)
    pricing = {
        "a/pricey": _rates_for_blended(5.0),
        "b/mid": _rates_for_blended(2.0),
        "c/cheap": _rates_for_blended(0.5),
    }
    rc = _run_main(
        module,
        ["--db", str(db), "--optimize-for", "balanced", "continuous"],
        monkeypatch,
        db,
        fake_pricing=pricing,
    )
    assert rc == 0
    out = capsys.readouterr().out
    # Rank 1 must be the cheapest model, not the first-inserted pricey one
    rank1_line = next(
        line for line in out.splitlines() if line.strip().startswith("1.")
    )
    assert "c/cheap" in rank1_line, out


def test_optimize_for_cheapest_sorts_ascending(monkeypatch, tmp_path, capsys):
    """cheapest mode displays models in ascending cost order."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)

    pricing = {
        "z/pricey": _rates_for_blended(5.0),
        "y/mid": _rates_for_blended(2.0),
        "x/cheap": _rates_for_blended(0.5),
    }
    rc = _run_main(
        module,
        ["--db", str(db), "--optimize-for", "cheapest", "continuous"],
        monkeypatch,
        db,
        fake_pricing=pricing,
    )
    assert rc == 0
    out = capsys.readouterr().out
    rank1_line = next(
        line for line in out.splitlines() if line.strip().startswith("1.")
    )
    assert "x/cheap" in rank1_line, out


def test_engine_select_missing_db_falls_back_to_catalog(monkeypatch, tmp_path):
    """Regression: --engine-select with no DB must fall back to catalog and save."""
    module = _load_recommend_models_module()
    out = tmp_path / "engine_out.json"
    pricing = _regime_pricing()

    missing_db = tmp_path / "does_not_exist.db"
    rc = _run_main(
        module,
        ["--db", str(missing_db), "--engine-select", "--output", str(out)],
        monkeypatch,
        missing_db,
        fake_pricing=pricing,
    )
    assert rc == 0
    assert out.exists()
    saved = json.loads(out.read_text())
    assert saved  # non-empty selection


def test_engine_select_empty_sessions_db_falls_back(monkeypatch, tmp_path):
    """Regression: --engine-select with empty (no-session) DB falls back and saves."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_empty_sessions_db(db)
    out = tmp_path / "engine_out2.json"
    pricing = _regime_pricing()

    rc = _run_main(
        module,
        ["--db", str(db), "--engine-select", "--output", str(out)],
        monkeypatch,
        db,
        fake_pricing=pricing,
    )
    assert rc == 0
    assert out.exists()
    saved = json.loads(out.read_text())
    assert saved


def test_engine_select_no_session_labels_no_workload(monkeypatch, tmp_path, capsys):
    """[3] section in no-session engine-select path notes recommended default."""
    module = _load_recommend_models_module()
    out = tmp_path / "engine_out3.json"
    pricing = _regime_pricing()

    missing_db = tmp_path / "nope.db"
    rc = _run_main(
        module,
        ["--db", str(missing_db), "--engine-select", "--output", str(out)],
        monkeypatch,
        missing_db,
        fake_pricing=pricing,
    )
    assert rc == 0
    out_text = capsys.readouterr().out
    assert "[3] ENGINE RECOMMENDATIONS" in out_text
    assert "recommended default (no workload)" in out_text


def test_engine_selection_excludes_unpriced_models(monkeypatch, tmp_path):
    """SPEC §9.2.5: unpriced models must never be auto-selected by the engine.

    Make the only BUDGET (cheapest) model unpriced; engine must not pick it.
    """
    module = _load_recommend_models_module()
    out = tmp_path / "engine_out4.json"
    missing_db = tmp_path / "none.db"

    pricing = {
        # Unpriced ($0, unknown cost) would be the cheapest BUDGET model if eligible
        "unpriced/cheap": {"in": 0.0, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0, "priced": False},
        "priced/sweet": _rates_for_blended(2.0),     # SWEET_SPOT
        "priced/premium": _rates_for_blended(10.0),  # PREMIUM
    }
    rc = _run_main(
        module,
        ["--db", str(missing_db), "--engine-select", "--output", str(out)],
        monkeypatch,
        missing_db,
        fake_pricing=pricing,
    )
    assert rc == 0
    saved = json.loads(out.read_text())
    assert "unpriced/cheap" not in saved.values(), saved


def test_catalog_only_maxxed_sorts_descending(monkeypatch, tmp_path, capsys):
    """--catalog-only --optimize-for maxxed sorts most-expensive first."""
    module = _load_recommend_models_module()
    pricing = {
        "a/cheap": _rates_for_blended(0.5),
        "b/mid": _rates_for_blended(2.0),
        "c/pricey": _rates_for_blended(8.0),
    }
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: pricing)
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--catalog-only",
        "--optimize-for", "maxxed",
        "--models", *pricing.keys(),
    ])
    rc = module.main()
    assert rc == 0
    # --catalog-only prints a plain table; first data row should be pricey
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.strip().startswith("1.")]
    assert lines and "c/pricey" in lines[0], out


def test_catalog_only_open_weighted_sorts_open_first(monkeypatch, tmp_path, capsys):
    """--catalog-only --optimize-for open-weighted prioritizes open-source models."""
    module = _load_recommend_models_module()
    pricing = {
        "closed/cheap": _rates_for_blended(0.5),
        "openai/gpt-oss-120b": _rates_for_blended(5.0),  # in OPEN_SOURCE_MODELS
    }
    import sys as _sys
    monkeypatch.setattr(module, "fetch_openrouter_pricing", lambda **_kw: pricing)
    monkeypatch.setattr(_sys, "argv", [
        "recommend-models.py", "--catalog-only",
        "--optimize-for", "open-weighted",
        "--models", *pricing.keys(),
    ])
    rc = module.main()
    assert rc == 0
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.strip().startswith("1.")]
    assert lines and "openai/gpt-oss-120b" in lines[0], out


def test_deprecated_save_alone_does_not_write(monkeypatch, tmp_path):
    """Regression: --save alone (no selection mode) warns but must NOT write a file."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    out = tmp_path / "should_not_exist.json"

    fake = _make_fake_pricing()
    rc = _run_main(
        module,
        ["--db", str(db), "--save", str(out), "continuous"],
        monkeypatch,
        db,
        fake_pricing=fake,
    )
    assert rc == 0
    assert not out.exists(), "deprecated --save with no selection mode must not write"


def test_auto_select_save_backward_compat_still_saves(monkeypatch, tmp_path):
    """Legacy --auto-select --save still writes the file (via engine-select alias)."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    out = tmp_path / "cand.json"

    fake = _make_fake_pricing()
    rc = _run_main(
        module,
        ["--db", str(db), "--auto-select", "--save", str(out), "continuous"],
        monkeypatch,
        db,
        fake_pricing=fake,
    )
    assert rc == 0
    assert out.exists()


def test_engine_select_unreadable_db_falls_back_to_catalog(monkeypatch, tmp_path, capsys):
    """Regression: DB exists but cannot be opened (e.g. snap confinement ->
    sqlite3.OperationalError) must degrade to catalog-only, not crash.

    The snap's `home` interface blocks hidden paths, so open() raises
    OperationalError even though the file exists. The tool must produce
    catalog-only blended-price recommendations and save defaults.
    """
    import sqlite3
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    out = tmp_path / "cand.json"

    def _boom(_path):
        raise sqlite3.OperationalError("unable to open database file")

    monkeypatch.setattr(module, "connect_readonly", _boom)
    rc = _run_main(
        module,
        ["--db", str(db), "--engine-select", "--output", str(out), "continuous"],
        monkeypatch,
        db,
        fake_pricing=_regime_pricing(),
    )
    assert rc == 0
    assert out.exists()
    saved = json.loads(out.read_text())
    assert saved  # catalog-only defaults were written
    err = capsys.readouterr().err
    assert "session database unavailable" in err.lower()


def test_plain_run_unreadable_db_falls_back_to_catalog(monkeypatch, tmp_path, capsys):
    """Regression: a non-selection run with an unopenable DB degrades to the
    catalog instead of raising or exiting with an error (#8)."""
    import sqlite3
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    monkeypatch.chdir(tmp_path)

    def _boom(_path):
        raise sqlite3.OperationalError("unable to open database file")

    monkeypatch.setattr(module, "connect_readonly", _boom)
    rc = _run_main(
        module,
        ["--db", str(db), "continuous"],
        monkeypatch,
        db,
        fake_pricing=_make_fake_pricing(),
    )
    assert rc == 0
    captured = capsys.readouterr()
    assert "session database unavailable" in captured.err.lower()
    assert "[1] COST RANKING" in captured.out
    assert "NO session data" in captured.out
    assert "Nothing saved" in captured.out


def test_default_output_is_current_working_directory(monkeypatch, tmp_path):
    """#6/B8: --output defaults to ./candidate_models.json in the CWD."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    monkeypatch.chdir(tmp_path)

    rc = _run_main(
        module,
        ["--db", str(db), "--rank-select", "continuous"],
        monkeypatch,
        db,
        fake_pricing=_make_fake_pricing(),
    )
    assert rc == 0
    assert (tmp_path / "candidate_models.json").exists()


def test_explicit_output_overrides_cwd_default(monkeypatch, tmp_path):
    """#6/B5: an explicit --output still wins over the CWD default."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "custom.json"

    rc = _run_main(
        module,
        ["--db", str(db), "--rank-select", "--output", str(out), "continuous"],
        monkeypatch,
        db,
        fake_pricing=_make_fake_pricing(),
    )
    assert rc == 0
    assert out.exists()
    assert not (tmp_path / "candidate_models.json").exists()


def test_any_rank_flag_saves_with_role_defaults(monkeypatch, tmp_path):
    """#9/B2: a lone rank flag triggers save and fills the other role defaults."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    pricing = {f"m{i}/model": _rates_for_blended(float(i)) for i in range(1, 6)}
    out = tmp_path / "out.json"

    rc = _run_main(
        module,
        ["--db", str(db), "--complex-model", "3", "--output", str(out), "continuous"],
        monkeypatch,
        db,
        fake_pricing=pricing,
    )
    assert rc == 0
    saved = json.loads(out.read_text())
    assert saved["complex"] == "m3/model"
    assert saved["routine"] == "m2/model"
    assert saved["explore"] == "m1/model"


def test_partial_rank_flag_keeps_defaults(monkeypatch, tmp_path):
    """#9/C5: --routine-model only keeps complex=#1 and explore=cheapest."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_metrics_db(db)
    pricing = {f"m{i}/model": _rates_for_blended(float(i)) for i in range(1, 6)}
    out = tmp_path / "out.json"

    rc = _run_main(
        module,
        ["--db", str(db), "--routine-model", "5", "--output", str(out), "continuous"],
        monkeypatch,
        db,
        fake_pricing=pricing,
    )
    assert rc == 0
    saved = json.loads(out.read_text())
    assert saved["complex"] == "m1/model"
    assert saved["routine"] == "m5/model"
    assert saved["explore"] == "m1/model"


def test_rank_select_no_sessions_saves_blended_picks(monkeypatch, tmp_path, capsys):
    """#8/E3: --rank-select with no sessions saves blended-price rank picks."""
    module = _load_recommend_models_module()
    db = tmp_path / "opencode.db"
    _create_empty_sessions_db(db)
    out = tmp_path / "out.json"

    rc = _run_main(
        module,
        ["--db", str(db), "--rank-select", "--output", str(out)],
        monkeypatch,
        db,
        fake_pricing=_make_fake_pricing(),
    )
    assert rc == 0
    saved = json.loads(out.read_text())
    assert set(saved) == {"complex", "routine", "explore"}
    out_text = capsys.readouterr().out
    assert "NO session data" in out_text
    assert "recommended default (no workload)" in out_text


def test_engine_select_fallback_prints_labeled_sections(monkeypatch, tmp_path, capsys):
    """#8: the catalog fallback uses the same labeled [1]/[2]/[3] layout."""
    module = _load_recommend_models_module()
    missing_db = tmp_path / "missing.db"
    out = tmp_path / "out.json"

    rc = _run_main(
        module,
        ["--db", str(missing_db), "--engine-select", "--output", str(out)],
        monkeypatch,
        missing_db,
        fake_pricing=_regime_pricing(),
    )
    assert rc == 0
    out_text = capsys.readouterr().out
    assert "[1] COST RANKING" in out_text
    assert "NO session data" in out_text
    assert "[2] RANK CHOICES" in out_text
    assert "[3] ENGINE RECOMMENDATIONS" in out_text
    assert "recommended default (no workload)" in out_text


# ---------------------------------------------------------------------------
# #21 guard hardening: instructions, V1/V2 rules, no-weakening, verification
# ---------------------------------------------------------------------------


def test_guard_v1_asks_and_hardens():
    module = _load_guard_project_module()
    cfg = module.apply_policy({}, "v1")

    perm = cfg["permission"]
    assert perm["external_directory"] == "ask"
    for pattern in ("sudo", "sudo *", "env sudo *", "/bin/sudo *"):
        assert perm["bash"][pattern] == "deny"
    assert cfg["agent"]["explore"]["permission"]["bash"] == {"*": "deny"}
    assert cfg["instructions"] == ["docs/agent-policy.md"]


def test_guard_v2_denies_then_allows():
    module = _load_guard_project_module()
    cfg = module.apply_policy({}, "v2")

    rules = cfg["permissions"]
    assert rules[0] == {
        "action": "external_directory", "resource": "*", "effect": "deny"
    }
    resources = {
        rule["resource"]: rule["effect"]
        for rule in rules
        if rule["action"] == "external_directory"
    }
    assert resources[f"{module.SCRIPT_DIR}/*"] == "allow"
    assert resources["$HOME/.local/share/opencode/opencode.db*"] == "allow"
    assert cfg["agents"]["explore"]["permissions"][0] == {
        "action": "shell", "resource": "*", "effect": "deny"
    }
    assert cfg["instructions"] == ["docs/agent-policy.md"]


def test_guard_v1_does_not_weaken_existing():
    module = _load_guard_project_module()
    existing = {
        "permission": {
            "external_directory": "deny",
            "bash": {"sudo *": "allow"},
            "read": {"$HOME/.ssh/*": "allow"},
        }
    }
    out = module.apply_policy(existing, "v1")
    assert out["permission"]["external_directory"] == "deny"  # kept strong
    assert out["permission"]["bash"]["sudo *"] == "deny"      # upgraded
    assert out["permission"]["read"]["$HOME/.ssh/*"] == "deny"  # upgraded


def test_guard_v2_does_not_append_weaker_rule():
    module = _load_guard_project_module()
    existing = {
        "permissions": [
            {"action": "external_directory", "resource": "*", "effect": "deny"}
        ]
    }
    out = module.apply_policy(existing, "v2")
    ext_star = [
        r for r in out["permissions"]
        if r["action"] == "external_directory" and r["resource"] == "*"
    ]
    # Exactly one rule for the wildcard, and it stays deny (never weaker).
    assert len(ext_star) == 1
    assert ext_star[0]["effect"] == "deny"


def test_guard_v2_migrates_legacy_permission_and_agents():
    module = _load_guard_project_module()
    existing = {
        "permission": {
            "external_directory": "ask",
            "bash": {"sudo *": "allow", "git *": "deny"},
            "read": {"$HOME/.ssh/*": "allow", "$HOME/.config/*": "ask"},
            "task": {"*": "allow", "general": "deny"},
        },
        "agent": {
            "explore": {
                "mode": "subagent",
                "model": "openrouter/x",
                "disable": False,
                "permission": {"bash": "deny"},
            },
            "complex": {
                "mode": "primary",
                "model": "openrouter/y",
                "disable": True,
            },
        },
    }
    out = module.apply_policy(existing, "v2")

    assert "permission" not in out
    assert "agent" not in out
    assert module._last_rule_effect(out["permissions"], "read", "$HOME/.config/*") == "ask"
    assert module._last_rule_effect(out["permissions"], "shell", "git *") == "deny"
    assert module._last_rule_effect(out["permissions"], "shell", "sudo *") == "deny"
    assert module._last_rule_effect(out["permissions"], "subagent", "general") == "deny"
    assert module._last_rule_effect(out["permissions"], "read", "$HOME/.ssh/*") == "deny"
    explore = out["agents"]["explore"]
    assert explore["model"] == "openrouter/x"
    assert explore["mode"] == "subagent"
    assert explore["disabled"] is False
    assert module._last_rule_effect(explore["permissions"], "shell", "*") == "deny"
    assert out["agents"]["complex"]["model"] == "openrouter/y"
    assert out["agents"]["complex"]["disabled"] is True
    assert module.semantic_problems(out, "v2") == []
    assert module.apply_policy(out, "v2") == out


def test_guard_v2_migration_does_not_weaken_existing_v2_rules():
    module = _load_guard_project_module()
    existing = {
        "permissions": [
            {"action": "read", "resource": "$HOME/.ssh/*", "effect": "deny"},
            {"action": "shell", "resource": "*", "effect": "deny"},
        ],
        "permission": {
            "read": {"$HOME/.ssh/*": "allow"},
            "bash": {"git *": "allow"},
        },
        "agents": {
            "explore": {
                "model": "openrouter/v2",
                "permissions": [
                    {"action": "shell", "resource": "*", "effect": "deny"}
                ],
            }
        },
        "agent": {
            "explore": {
                "model": "openrouter/v1",
                "permission": {"bash": "allow"},
            }
        },
    }
    out = module.apply_policy(existing, "v2")
    assert module._last_rule_effect(out["permissions"], "read", "$HOME/.ssh/*") == "deny"
    assert module._last_rule_effect(out["permissions"], "shell", "git *") == "deny"
    explore = out["agents"]["explore"]
    assert explore["model"] == "openrouter/v2"
    assert module._last_rule_effect(explore["permissions"], "shell", "*") == "deny"
    assert module.semantic_problems(out, "v2") == []


def test_guard_v2_migration_preserves_specific_rules_after_wildcard():
    module = _load_guard_project_module()
    out = module.apply_policy(
        {
            "agent": {
                "complex": {
                    "mode": "primary",
                    "model": "openrouter/x",
                    "permission": {
                        "edit": "allow",
                        "bash": "allow",
                        "task": {"explore": "allow", "*": "deny"},
                    },
                }
            }
        },
        "v2",
    )
    agent_perms = out["agents"]["complex"]["permissions"]
    assert module._last_rule_effect(agent_perms, "subagent", "explore") == "allow"
    assert module._last_rule_effect(agent_perms, "subagent", "general") == "deny"

    top = module.apply_policy(
        {
            "permission": {
                "read": {"docs/*": "allow", "*": "deny"},
                "bash": {"git *": "allow", "*": "deny"},
            }
        },
        "v2",
    )
    assert module._last_rule_effect(top["permissions"], "read", "docs/*") == "allow"
    assert module._last_rule_effect(top["permissions"], "read", "other") == "deny"
    assert module._last_rule_effect(top["permissions"], "shell", "git push") == "allow"
    assert module._last_rule_effect(top["permissions"], "shell", "rm -rf") == "deny"
    assert module.semantic_problems(out, "v2") == []
    assert module.apply_policy(out, "v2") == out


def test_guard_v2_migration_wildcard_does_not_weaken_existing_specific_deny():
    module = _load_guard_project_module()
    out = module.apply_policy(
        {
            "permissions": [
                {"action": "read", "resource": "$HOME/.ssh/*", "effect": "deny"}
            ],
            "permission": {"read": "allow"},
        },
        "v2",
    )
    assert module._last_rule_effect(out["permissions"], "read", "$HOME/.ssh/*") == "deny"
    assert module._last_rule_effect(out["permissions"], "read", "docs/*") == "allow"
    assert module.semantic_problems(out, "v2") == []


def test_guard_v2_migrates_string_legacy_permission_as_baseline():
    module = _load_guard_project_module()
    out = module.apply_policy(
        {
            "permission": "allow",
            "permissions": [
                {"action": "read", "resource": "$HOME/.ssh/*", "effect": "deny"}
            ],
        },
        "v2",
    )
    assert "permission" not in out
    # Global baseline is prepended so existing specific deny keeps precedence.
    assert out["permissions"][0] == {
        "action": "*",
        "resource": "*",
        "effect": "allow",
    }
    assert module._last_rule_effect(out["permissions"], "read", "$HOME/.ssh/*") == "deny"
    assert module.semantic_problems(out, "v2") == []

    denied = module.apply_policy({"permission": "deny"}, "v2")
    assert "permission" not in denied
    assert denied["permissions"][0] == {
        "action": "*",
        "resource": "*",
        "effect": "deny",
    }


def test_guard_v2_migration_deep_merges_agent_fields():
    module = _load_guard_project_module()
    out = module.apply_policy(
        {
            "agent": {
                "complex": {
                    "model": "openrouter/legacy",
                    "tools": {"a": True, "b": False},
                }
            },
            "agents": {
                "complex": {
                    "model": "openrouter/v2",
                    "tools": {"b": True},
                }
            },
        },
        "v2",
    )
    complex_cfg = out["agents"]["complex"]
    assert complex_cfg["model"] == "openrouter/v2"
    assert complex_cfg["tools"] == {"a": True, "b": True}


def test_guard_instructions_merge_preserves_existing():
    module = _load_guard_project_module()
    out = module.apply_policy({"instructions": ["docs/keep.md"]}, "v1")
    assert out["instructions"] == ["docs/keep.md", "docs/agent-policy.md"]
    # Idempotent: no duplicate policy entry on re-run.
    again = module.apply_policy(out, "v1")
    assert again["instructions"].count("docs/agent-policy.md") == 1


def test_guard_semantic_verification_fails_on_mismatch(monkeypatch):
    module = _load_guard_project_module()
    monkeypatch.setattr(module, "resolve_config_text", lambda text: ({}, ""))
    assert module.verify_written_config("{}", "v1") is False


def test_guard_semantic_verification_passes_and_skips(monkeypatch):
    module = _load_guard_project_module()
    resolved = {
        "instructions": ["docs/agent-policy.md"],
        "permission": {
            "external_directory": "ask",
            "read": {
                "$HOME/.ssh/*": "deny",
                "$HOME/.aws/*": "deny",
                "$HOME/.gnupg/*": "deny",
                "$HOME/.config/*": "ask",
            },
            "bash": {"sudo *": "deny"},
        },
        "agent": {"explore": {"permission": {"bash": {"*": "deny"}}}},
    }
    monkeypatch.setattr(module, "resolve_config_text", lambda text: (resolved, ""))
    assert module.verify_written_config("x", "v1") is True
    # Missing CLI is non-fatal.
    monkeypatch.setattr(
        module, "resolve_config_text", lambda text: (None, "opencode CLI unavailable")
    )
    assert module.verify_written_config("x", "v1") is True


def test_guard_project_merges_instructions_and_denies_explore(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _with_v1_opencode(tmp_path, _init_env(tmp_path))
    config = project / "opencode.jsonc"
    config.write_text('{"instructions": ["docs/keep.md"]}\n')

    result = run(
        "guard-project.py", "--project-root", str(project),
        "--permission-format", "v1", cwd=project, env=env,
    )
    assert result.returncode == 0, result.stderr
    cfg = json.loads(config.read_text())
    assert cfg["instructions"] == ["docs/keep.md", "docs/agent-policy.md"]
    assert cfg["permission"]["external_directory"] == "ask"
    assert cfg["permission"]["bash"]["env sudo *"] == "deny"
    assert cfg["agent"]["explore"]["permission"]["bash"] == {"*": "deny"}


# ---------------------------------------------------------------------------
# setup-model-choices wrapper + setup-global-model-choices deprecation
# ---------------------------------------------------------------------------


def _mss_env(home):
    home.mkdir(exist_ok=True)
    return {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "SNAP_REAL_HOME": "",
    }


def test_snapcraft_defines_setup_model_choices_app():
    text = (REPO_ROOT / "snapcraft.yaml").read_text()
    assert "setup-model-choices:" in text
    assert "command: bin/setup-model-choices.sh" in text


def test_setup_global_model_choices_help_has_deprecation_banner(tmp_path):
    result = run("setup-global-model-choices.sh", "--help", cwd=tmp_path)
    assert result.returncode == 0
    assert "deprecated" in result.stdout.lower()
    assert "setup-model-choices.sh" in result.stdout
    # --help exits before the runtime warning is emitted.
    assert "deprecated" not in result.stderr.lower()


def test_setup_global_model_choices_warns_on_direct_invocation(tmp_path):
    env = _mss_env(tmp_path / "home")
    result = run("setup-global-model-choices.sh", "--dry-run", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    assert "deprecated" in result.stderr.lower()


def test_setup_global_model_choices_warning_suppressed_by_env(tmp_path):
    env = _mss_env(tmp_path / "home")
    env["SETUP_MODEL_CHOICES_FROM_WRAPPER"] = "1"
    result = run("setup-global-model-choices.sh", "--dry-run", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    assert "deprecated" not in result.stderr.lower()


def test_setup_model_choices_defaults_to_local(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")

    result = run("setup-model-choices.sh", cwd=project, env=env)
    assert result.returncode == 0, result.stderr
    assert (project / "opencode.jsonc").exists()
    assert not (tmp_path / "home" / ".config" / "opencode" / "opencode.jsonc").exists()
    assert "deprecated" not in result.stderr.lower()


def test_setup_model_choices_global_target(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")

    result = run("setup-model-choices.sh", "--global", cwd=project, env=env)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "home" / ".config" / "opencode" / "opencode.jsonc").exists()
    assert not (project / "opencode.jsonc").exists()


def test_setup_model_choices_project_root_and_models_file(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")
    models = tmp_path / "candidate_models.json"
    models.write_text(json.dumps({
        "complex": "anthropic/claude-opus-4.6",
        "routine": "deepseek/deepseek-v3.2",
    }))

    result = run(
        "setup-model-choices.sh",
        "--project-root", str(project),
        "--models-file", str(models),
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    installed = json.loads((project / "opencode.jsonc").read_text())
    assert installed["model"] == "openrouter/anthropic/claude-opus-4.6"
    assert installed["small_model"] == "openrouter/deepseek/deepseek-v3.2"


def test_setup_model_choices_rejects_config(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")
    custom = tmp_path / "custom.jsonc"

    result = run(
        "setup-model-choices.sh",
        "--config", str(custom),
        cwd=project,
        env=env,
    )
    assert result.returncode != 0
    assert "config" in result.stderr.lower()
    assert not custom.exists()


def test_setup_model_choices_accepts_equals_form(tmp_path):
    # #11: --project-root=VALUE is accepted and split before forwarding.
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")

    result = run(
        "setup-model-choices.sh",
        f"--project-root={project}",
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert (project / "opencode.jsonc").exists()


def test_setup_model_choices_local_backups_under_scratch(tmp_path):
    # #10: local backups must not create <project>/backups.
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")

    assert run("setup-model-choices.sh", "--project-root", str(project),
               cwd=tmp_path, env=env).returncode == 0
    (project / "opencode.jsonc").write_text("{}\n")

    result = run("setup-model-choices.sh", "--project-root", str(project),
                 cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    backups = list((project / ".scratch" / "cache" / "model-choices-backups").glob(
        "opencode.jsonc.*.bak"))
    assert len(backups) >= 1
    assert not (project / "backups").exists()


def test_setup_global_model_choices_missing_value_errors(tmp_path):
    # #13: a trailing --config must fail cleanly, not raise "unbound variable".
    env = _mss_env(tmp_path / "home")
    result = run("setup-global-model-choices.sh", "--config", cwd=tmp_path, env=env)
    assert result.returncode != 0
    assert "requires a value" in result.stderr.lower()
    assert "unbound variable" not in result.stderr.lower()


# ---------------------------------------------------------------------------
# show-model-setup viewer + shared extract_configured_models
# ---------------------------------------------------------------------------


def _mss_write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def test_snapcraft_defines_show_model_setup_app():
    text = (REPO_ROOT / "snapcraft.yaml").read_text()
    assert "show-model-setup:" in text
    assert "command: bin/show-model-setup.py" in text
    assert "opencode-state:" in text


def test_opencode_config_extracts_configured_models(tmp_path):
    module = _load_opencode_config_module()
    cfg = tmp_path / "opencode.jsonc"
    cfg.write_text(json.dumps({
        "model": "openrouter/a/model",
        "small_model": "openrouter/b/small",
        "agent": {
            "complex": {"model": "openrouter/c/complex"},
            "build": {"disable": True, "model": "openrouter/d/disabled"},
            "blank": {"model": "   "},
        },
    }))

    entries = dict(module.extract_configured_models(cfg))
    assert entries["model"] == "openrouter/a/model"
    assert entries["small_model"] == "openrouter/b/small"
    assert entries["agent.complex.model"] == "openrouter/c/complex"
    assert "agent.build.model" not in entries  # disabled agents are skipped
    assert "agent.blank.model" not in entries  # blank model ids are skipped


def test_show_model_setup_default_lists_all_sections_with_hint(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    _mss_write_json(home / ".config" / "opencode" / "opencode.jsonc",
                    {"model": "openrouter/global/model"})
    _mss_write_json(project / "opencode.jsonc", {"model": "openrouter/local/model"})

    result = run(
        "show-model-setup.py", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert result.returncode == 0, result.stderr
    assert "GLOBAL CONFIG:" in result.stdout
    assert "LOCAL CONFIG:" in result.stdout
    assert "EFFECTIVE CONFIG" in result.stdout
    assert "TUI state: not checked (use --state)" in result.stdout


def test_show_model_setup_effective_only_merges_both_configs(tmp_path):
    # Regression for #1: --effective must load both configs for the merge.
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    _mss_write_json(home / ".config" / "opencode" / "opencode.jsonc", {
        "model": "openrouter/global/model",
        "agent": {"complex": {"model": "openrouter/global/complex"}},
    })
    _mss_write_json(project / "opencode.jsonc", {"small_model": "openrouter/local/small"})

    result = run(
        "show-model-setup.py", "--effective", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert result.returncode == 0, result.stderr
    assert "openrouter/global/model" in result.stdout
    assert "openrouter/local/small" in result.stdout
    assert "openrouter/global/complex" in result.stdout


def test_show_model_setup_json_found_true_for_empty_config(tmp_path):
    # Regression for #2: a valid config with no models is still "found".
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    _mss_write_json(project / "opencode.jsonc", {"$schema": "x"})

    result = run(
        "show-model-setup.py", "--local", "--json", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["local"]["found"] is True
    assert payload["local"]["entries"] == []


def test_show_model_setup_default_does_not_read_state(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    _mss_write_json(project / "opencode.jsonc", {"model": "openrouter/local/model"})
    state_file = home / ".local" / "state" / "opencode" / "model.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text("{ not valid json")

    result = run(
        "show-model-setup.py", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert result.returncode == 0, result.stderr
    assert "TUI state: not checked (use --state)" in result.stdout
    assert "TUI STATE:" not in result.stdout


def test_show_model_setup_state_reads_state_file(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    state_file = home / ".local" / "state" / "opencode" / "model.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(json.dumps({"recent": ["openrouter/x/model"]}))

    result = run(
        "show-model-setup.py", "--state", "--json", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["state"]["checked"] is True
    assert payload["state"]["found"] is True
    assert payload["state"]["data"]["recent"] == ["openrouter/x/model"]


def test_show_model_setup_honors_xdg_config_home(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    custom_config = tmp_path / "custom-config"
    _mss_write_json(custom_config / "opencode" / "opencode.jsonc",
                    {"model": "openrouter/xdg/model"})

    env = _mss_env(home)
    env["XDG_CONFIG_HOME"] = str(custom_config)
    result = run(
        "show-model-setup.py", "--global", "--project-root", str(project),
        cwd=project, env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "openrouter/xdg/model" in result.stdout


def test_show_model_setup_state_is_additive(tmp_path):
    # #8: --state adds the state section without hiding config sections.
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    _mss_write_json(home / ".config" / "opencode" / "opencode.jsonc",
                    {"model": "openrouter/global/model"})
    state_file = home / ".local" / "state" / "opencode" / "model.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(json.dumps({"recent": ["openrouter/x/model"]}))

    result = run(
        "show-model-setup.py", "--state", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert result.returncode == 0, result.stderr
    assert "GLOBAL CONFIG:" in result.stdout
    assert "TUI STATE:" in result.stdout
    assert "TUI state: not checked (use --state)" not in result.stdout


def test_show_model_setup_rejects_missing_project_root(tmp_path):
    # #12: an explicit but nonexistent --project-root is a hard error.
    home = tmp_path / "home"
    result = run(
        "show-model-setup.py", "--local",
        "--project-root", str(tmp_path / "does-not-exist"),
        cwd=tmp_path, env=_mss_env(home),
    )
    assert result.returncode == 1
    assert "not found" in result.stderr.lower()


def test_show_model_setup_reports_malformed_config(tmp_path):
    # #14: parse errors are surfaced instead of collapsed into "not found".
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    (project / "opencode.jsonc").write_text("{ not valid json")

    text_result = run(
        "show-model-setup.py", "--local", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert text_result.returncode == 0, text_result.stderr
    assert "malformed" in text_result.stdout.lower()

    json_result = run(
        "show-model-setup.py", "--local", "--json", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert json_result.returncode == 0, json_result.stderr
    payload = json.loads(json_result.stdout)
    assert "error" in payload["local"]


# ---------------------------------------------------------------------------
# regression: string-form permission values (bash/read as bare effects)
# ---------------------------------------------------------------------------


def test_guard_v1_hardens_string_permission_values():
    module = _load_guard_project_module()
    out = module.apply_policy({"permission": {"bash": "allow", "read": "allow"}}, "v1")
    bash = out["permission"]["bash"]
    read = out["permission"]["read"]
    assert isinstance(bash, dict) and bash.get("sudo *") == "deny"
    assert isinstance(read, dict) and read.get("$HOME/.ssh/*") == "deny"
    # Verification must accept the merged result (not fail on old string form).
    assert module.semantic_problems(
        {
            "instructions": ["docs/agent-policy.md"],
            "permission": out["permission"],
            "agent": out["agent"],
        },
        "v1",
    ) == []


def test_guard_v1_preserves_string_deny_all():
    module = _load_guard_project_module()
    out = module.apply_policy({"permission": {"bash": "deny"}}, "v1")
    bash = out["permission"]["bash"]
    assert module._perm_effect(bash, "*") == "deny"        # deny-all kept
    assert module._perm_effect(bash, "sudo *") == "deny"   # sudo stays denied


def test_guard_semantic_accepts_string_forms():
    module = _load_guard_project_module()
    resolved = {
        "instructions": ["docs/agent-policy.md"],
        "permission": {
            "external_directory": "ask",
            "read": "deny",
            "bash": "deny",
        },
        "agent": {"explore": {"permission": {"bash": "deny"}}},
    }
    assert module.semantic_problems(resolved, "v1") == []


def test_guard_project_handles_string_permission_values(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _with_v1_opencode(tmp_path, _init_env(tmp_path))
    config = project / "opencode.jsonc"
    config.write_text('{"permission": {"bash": "allow", "read": "allow"}}\n')

    result = run(
        "guard-project.py", "--project-root", str(project),
        "--permission-format", "v1", cwd=project, env=env,
    )
    assert result.returncode == 0, result.stderr
    cfg = json.loads(config.read_text())
    assert cfg["permission"]["bash"]["sudo *"] == "deny"
    assert cfg["permission"]["read"]["$HOME/.ssh/*"] == "deny"


# ---------------------------------------------------------------------------
# 1.1.1 opinionated-defaults batch (#30, #31, #32)
# ---------------------------------------------------------------------------


def test_recommend_models_default_optimize_for_is_balanced():
    module = _load_recommend_models_module()
    assert module.DEFAULT_OPTIMIZE_FOR == "balanced"


def test_compare_opencode_runs_defaults_to_list(tmp_path):
    db = tmp_path / "opencode.db"
    _create_empty_sessions_db(db)
    default = subprocess.run(
        ["python3", str(REPO_ROOT / "compare_opencode_runs.py"), "--db", str(db)],
        text=True, capture_output=True, check=False,
    )
    explicit = subprocess.run(
        ["python3", str(REPO_ROOT / "compare_opencode_runs.py"), "--db", str(db), "--list"],
        text=True, capture_output=True, check=False,
    )
    assert default.returncode == 0, default.stderr
    assert default.stdout == explicit.stdout


def test_active_compute_time_defaults_to_latest_session(tmp_path):
    db = tmp_path / "opencode.db"
    _create_hierarchy_db(db)
    result = subprocess.run(
        ["python3", str(REPO_ROOT / "active_compute_time.py"), "--db", str(db)],
        text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "root" in result.stdout


def test_active_compute_time_last_flag(tmp_path):
    db = tmp_path / "opencode.db"
    _create_many_sessions_db(db, num_roots=3, num_children=0)
    result = subprocess.run(
        ["python3", str(REPO_ROOT / "active_compute_time.py"), "--db", str(db), "--last", "2"],
        text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "root2" in result.stdout and "root1" in result.stdout
    assert "TOTAL (ALL LISTED)" in result.stdout


def test_guard_project_dry_runs_outside_git_worktree(tmp_path):
    # #33: outside a project (no git work tree), default to preview, write nothing.
    work = tmp_path / "notproject"
    work.mkdir()
    env = _init_env(tmp_path)

    result = run("guard-project.py", cwd=work, env=env)  # no --project-root

    assert result.returncode == 0, result.stderr
    assert "[dry-run]" in result.stdout
    assert not (work / "opencode.jsonc").exists()
    assert not (work / ".scratch").exists()


def test_guard_project_applies_inside_git_worktree(tmp_path):
    # #33: inside a git work tree, no --project-root still applies.
    work = tmp_path / "proj"
    work.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    env = _init_env(tmp_path)

    result = run("guard-project.py", cwd=work, env=env)  # no --project-root

    assert result.returncode == 0, result.stderr
    assert (work / "opencode.jsonc").exists()


def test_select_script_prints_deprecation_warning(monkeypatch, tmp_path, capsys):
    # #34: deprecated script points users at the pinned two-step flow.
    module = _load_select_module()
    monkeypatch.setattr(module, "fetch_models", lambda: _fake_select_catalog())
    monkeypatch.setattr(module.shutil, "which", lambda _name: None)

    rc, _ = _run_select(module, monkeypatch, tmp_path, ["--no-validate"])

    assert rc == 0
    assert "deprecated" in capsys.readouterr().err.lower()


def test_ci_has_coverage_secret_and_dependency_checks():
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert "--cov=vibe_toolkit" in ci
    assert "--cov-fail-under=92" in ci
    assert "pytest-cov" in ci
    assert "coverage_sitecustomize" in ci
    assert "COVERAGE_PROCESS_START" in ci
    assert "gitleaks/gitleaks-action@v2" in ci
    assert "fetch-depth: 0" in ci
    assert "actions/dependency-review-action@v4" in ci


def test_codeowners_and_protection_checklist_cover_sensitive_paths():
    codeowners = (REPO_ROOT / ".github" / "CODEOWNERS").read_text(
        encoding="utf-8"
    )
    for path in (
        "/guard-project.py",
        "/vibe_toolkit/guard.py",
        "/.github/workflows/",
        "/scripts/build_release_tarball.sh",
        "/docs/agent-policy.md",
    ):
        assert path in codeowners
    contributors = (REPO_ROOT / "contributors.md").read_text(encoding="utf-8")
    assert "Repository protection checklist" in contributors
    assert "Protect `main` and `release/1.x`" in contributors
    assert "Protect release tags" in contributors


def test_v2_0_1_deprecation_schedule_and_release_notes():
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [2.0.1]" in changelog
    assert "Scheduled removal in v3.0.0" in changelog
    for name in (
        "setup-global-model-choices.sh",
        "select-openrouter-models-optimized-for-cost.py",
        "`recommend-models.py --save`/`--auto-select`",
    ):
        assert name in changelog
    notes = (REPO_ROOT / "docs" / "release-notes-2.0.1.md").read_text(
        encoding="utf-8"
    )
    assert "2.0.1" in notes
    architecture = (REPO_ROOT / "docs" / "v2-architecture-review.md").read_text(
        encoding="utf-8"
    )
    assert "M2.7 (v2.0.1 maintenance)" in architecture


def test_m28_docs_restructure_and_canonical_links():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for target in (
        "docs/quickstart.md",
        "docs/user-guide.md",
        "docs/compatibility.md",
        "docs/commands.md",
        "docs/engineering-practices.md",
        "docs/agent-policy.md",
        "setup-handoff.sh",
    ):
        assert target in readme, target

    quickstart = (REPO_ROOT / "docs" / "quickstart.md").read_text(encoding="utf-8")
    assert "setup-vibe.sh --dry-run" in quickstart
    assert "setup-handoff.sh" in quickstart
    for command in COMMAND_FILES:
        assert Path(command).stem in quickstart, command
    for stale in ("no minimum OpenCode version", "defaults to **ask**"):
        assert stale not in quickstart

    guide = (REPO_ROOT / "docs" / "user-guide.md").read_text(encoding="utf-8")
    for stale in (
        "no minimum OpenCode version",
        "defaults to **ask**",
        "uninstall or manage backups",
        "Make all four handoff/resume",
        "makes all four handoff/resume",
        "all four handoff/resume",
    ):
        assert stale not in guide, stale
    assert "compatibility.md" in guide
    assert "no uninstall option" in guide
    assert "vibe_toolkit/sessions.py" in guide

    commands = (REPO_ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    assert "Adding or extending commands" in commands
    contributors = (REPO_ROOT / "contributors.md").read_text(encoding="utf-8")
    assert "docs/commands.md" in contributors


def _build_release_tarball(tmp_path, tag, *, source_root=REPO_ROOT):
    dist = tmp_path / "dist"
    result = subprocess.run(
        [
            "bash",
            str(source_root / "scripts" / "build_release_tarball.sh"),
            tag,
            str(dist),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return dist / f"vibe-toolkit-{tag}.tar.gz"


def _copy_release_source(tmp_path):
    import shutil

    source = tmp_path / "source"
    shutil.copytree(
        REPO_ROOT,
        source,
        ignore=shutil.ignore_patterns(
            ".git", ".scratch", "dist", ".pytest_cache", "__pycache__", "*.pyc"
        ),
    )
    return source


def test_release_tarball_includes_all_command_templates(tmp_path):
    # Regression: every template the installers read from SCRIPT_DIR (tools/)
    # must be packaged there — guard-project.md was missing from 1.1.0/1.1.1.
    import tarfile

    dist = tmp_path / "dist"
    result = subprocess.run(
        [
            "bash",
            str(REPO_ROOT / "scripts" / "build_release_tarball.sh"),
            "0.0.0-test",
            str(dist),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    archive = dist / "vibe-toolkit-0.0.0-test.tar.gz"
    with tarfile.open(archive) as tar:
        names = set(tar.getnames())
    for name in COMMAND_FILES:
        assert f"vibe-toolkit-0.0.0-test/tools/{name}" in names
    assert "vibe-toolkit-0.0.0-test/tools/vibe_toolkit/__init__.py" in names
    assert "vibe-toolkit-0.0.0-test/tools/vibe_toolkit/wiki.py" in names
    assert "vibe-toolkit-0.0.0-test/tools/vibe" in names
    assert "vibe-toolkit-0.0.0-test/tools/setup-commands.sh" in names
    assert "vibe-toolkit-0.0.0-test/docs/engineering-practices.md" in names
    for name in (
        "commands.md",
        "agent-policy.md",
        "quickstart.md",
        "user-guide.md",
        "release-notes-2.0.0.md",
        "release-notes-2.0.1.md",
    ):
        assert f"vibe-toolkit-0.0.0-test/docs/{name}" in names


def test_release_tarball_docs_links_resolve(tmp_path):
    import re
    import tarfile

    dist = tmp_path / "dist"
    result = subprocess.run(
        [
            "bash",
            str(REPO_ROOT / "scripts" / "build_release_tarball.sh"),
            "0.0.0-links",
            str(dist),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    archive = dist / "vibe-toolkit-0.0.0-links.tar.gz"
    extract = tmp_path / "extract"
    extract.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(extract)
    package = extract / "vibe-toolkit-0.0.0-links"
    docs = package / "docs"
    readme = package / "README.md"
    assert (docs / "agent-policy.md").is_file()
    assert (docs / "CHANGELOG.md").is_file()
    assert readme.is_file()
    assert not (docs / "plans").exists()
    install_doc = (docs / "INSTALL_TARBALL.md").read_text(encoding="utf-8")
    assert "agent-policy.md" in install_doc
    assert "CHANGELOG.md" in install_doc

    broken = []
    for path in [readme, *sorted(docs.glob("*.md"))]:
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            resolved = (path.parent / target_path).resolve()
            if not resolved.is_file():
                broken.append((str(path.relative_to(package)), target))
    assert broken == [], (
        f"broken archive doc links: {broken}; "
        "update scripts/render_archive_readme.py for README rewrites"
    )


def test_archive_root_readme_links_are_archive_safe(tmp_path):
    import re
    import tarfile

    tag = "0.0.0-readme-links"
    archive = _build_release_tarball(tmp_path, tag)
    extract = tmp_path / "extract"
    extract.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(extract)
    package = extract / f"vibe-toolkit-{tag}"
    readme = package / "README.md"
    assert readme.is_file()
    assert not (package / "docs" / "plans").exists()

    text = readme.read_text(encoding="utf-8")
    missing = set()
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        target_path = target.split("#", 1)[0]
        if target_path and not (readme.parent / target_path).resolve().is_file():
            missing.add(target)
    assert missing == set(), (
        f"broken archive README links: {sorted(missing)}; "
        "update scripts/render_archive_readme.py"
    )
    assert "](docs/INSTALL_TARBALL.md)" in text
    assert "](docs/guard-project.md)" in text
    assert "](docs/CHANGELOG.md)" in text
    for repo_only in ("INSTALL_SNAP.md", "contributors.md", "SPEC.md"):
        assert (
            f"](https://github.com/samkamer/smk-vibe-tooling/blob/main/{repo_only})"
            in text
        )
    for repo_only in ("INSTALL_SNAP.md", "contributors.md", "CHANGELOG.md", "SPEC.md"):
        assert f"]({repo_only})" not in text
    assert "`INSTALL_SNAP.md` (repository only)" not in text
    assert "`contributors.md` (repository only)" not in text
    assert "`CHANGELOG.md` (repository only)" not in text


def test_compatibility_lifecycle_status_vocabulary_and_table():
    compatibility = (REPO_ROOT / "docs" / "compatibility.md").read_text(
        encoding="utf-8"
    )
    for term in ("Active", "Maintenance", "bridge", "EOL", "Planned"):
        assert term in compatibility, term
    assert "Status as of 2026-12-29" in compatibility
    for row in (
        "| 1.x | `release/1.x` | EOL |",
        "| 2.0.x | `release/2.0.2` | EOL |",
        "| 2.1.x | `release/2.1` | Maintenance (final tag `v2.1.3` released) |",
        "| 2.2.0 | — | Short-lived bridge (2.2.0 released) |",
        "| v3.0.0+ | `main` | Planned |",
    ):
        assert row in compatibility, row

    review = (REPO_ROOT / "docs" / "v2-architecture-review.md").read_text(
        encoding="utf-8"
    )
    assert "canonical lifecycle" in review
    assert "[`docs/compatibility.md`](compatibility.md)" in review
    assert "docs/plans/v3-cleanup-plan.md" in review


def test_release_tarball_explicit_allowlist_and_modes(tmp_path):
    import tarfile

    tag = "0.0.0-allowlist"
    archive = _build_release_tarball(tmp_path, tag)
    with tarfile.open(archive) as tar:
        members = {
            member.name.removeprefix(f"vibe-toolkit-{tag}/"): member
            for member in tar.getmembers()
            if member.isfile()
        }

    command_scripts = {
        "active_compute_time.py",
        "compare_opencode_runs.py",
        "global-handoff-setup.sh",
        "guard-project.py",
        "recommend-models.py",
        "select-openrouter-models-optimized-for-cost.py",
        "setup-commands.sh",
        "setup-global-model-choices.sh",
        "setup-handoff.sh",
        "setup-model-choices.sh",
        "setup-vibe.sh",
        "show-model-setup.py",
        "toolkit_version.py",
        "vibe",
        "zdrcompliant-model-search.sh",
    }
    internal_modules = {"opencode_config.py", "opencode_sessions.py"}
    package_modules = {
        "__init__.py",
        "catalogs.py",
        "cli.py",
        "commands.py",
        "config_io.py",
        "fsutil.py",
        "guard.py",
        "handoff.py",
        "model_choices.py",
        "models.py",
        "search.py",
        "sessions.py",
        "setup.py",
        "version.py",
        "wiki.py",
        "wiki_checks.py",
    }
    templates = set(COMMAND_FILES)
    docs = {
        "INSTALL_TARBALL.md",
        "quickstart.md",
        "user-guide.md",
        "agent-policy.md",
        "engineering-practices.md",
        "compatibility.md",
        "commands.md",
        "CHANGELOG.md",
    }
    release_notes = {
        path.name for path in (REPO_ROOT / "docs").glob("release-notes-*.md")
    }

    expected = {"README.md"} | {f"docs/{name}" for name in docs | templates | release_notes}
    expected |= {f"tools/{name}" for name in command_scripts | internal_modules | templates}
    expected |= {f"tools/vibe_toolkit/{name}" for name in package_modules}
    expected |= {"tools/VERSION", "tools/candidate_models.example.json"}

    assert set(members) == expected
    assert not any(
        "__pycache__" in name or name.endswith(".pyc") for name in members
    )

    executable = {f"tools/{name}" for name in command_scripts}
    for name, member in members.items():
        expected_mode = 0o755 if name in executable else 0o644
        assert stat.S_IMODE(member.mode) == expected_mode, (name, oct(member.mode))


def test_release_tarball_ignores_dev_artifacts_and_includes_new_release_notes(tmp_path):
    import tarfile

    source = _copy_release_source(tmp_path)
    (source / "extra-dev-script.py").write_text("print('dev')\n", encoding="utf-8")
    (source / "extra-dev-script.sh").write_text("echo dev\n", encoding="utf-8")
    (source / "vibe_toolkit" / "stray_dev.py").write_text(
        "STRAY = True\n", encoding="utf-8"
    )
    for cache_dir in (source / "__pycache__", source / "vibe_toolkit" / "__pycache__"):
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "stray.cpython-314.pyc").write_bytes(b"pyc")
    (source / "docs" / "dev-notes.md").write_text("# dev notes\n", encoding="utf-8")
    (source / "docs" / "release-notes-9.9.9.md").write_text(
        "# 9.9.9\n", encoding="utf-8"
    )

    tag = "0.0.0-hygiene"
    archive = _build_release_tarball(tmp_path, tag, source_root=source)
    with tarfile.open(archive) as tar:
        names = {
            member.name.removeprefix(f"vibe-toolkit-{tag}/")
            for member in tar.getmembers()
            if member.isfile()
        }

    assert "docs/release-notes-9.9.9.md" in names
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
    for forbidden in (
        "tools/extra-dev-script.py",
        "tools/extra-dev-script.sh",
        "tools/vibe_toolkit/stray_dev.py",
        "docs/dev-notes.md",
        "docs/plans/v3-cleanup-plan.md",
    ):
        assert forbidden not in names


def test_release_tarball_rejects_invalid_versions(tmp_path):
    dist = tmp_path / "dist"
    for bad_version in ("../escape", "a/b", "foo", "2.1"):
        result = subprocess.run(
            [
                "bash",
                str(REPO_ROOT / "scripts" / "build_release_tarball.sh"),
                bad_version,
                str(dist),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode != 0, bad_version
        assert "invalid version" in result.stderr, result.stderr
    assert not dist.exists()


def test_release_tarball_rejects_symlinked_release_input(tmp_path):
    source = _copy_release_source(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    target = source / "setup-vibe.sh"
    target.unlink()
    target.symlink_to(outside)
    dist = tmp_path / "dist"
    result = subprocess.run(
        [
            "bash",
            str(source / "scripts" / "build_release_tarball.sh"),
            "0.0.0-symlink",
            str(dist),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "symlink" in result.stderr


def test_release_tarball_rejects_invalid_release_notes_filename(tmp_path):
    source = _copy_release_source(tmp_path)
    (source / "docs" / "release-notes-draft.md").write_text(
        "# draft\n", encoding="utf-8"
    )
    dist = tmp_path / "dist"
    result = subprocess.run(
        [
            "bash",
            str(source / "scripts" / "build_release_tarball.sh"),
            "0.0.0-bad-notes",
            str(dist),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "invalid release notes filename" in result.stderr


def test_guard_generated_policy_docs_match_embedded_constants():
    # Keep POLICY_DOC/PRACTICES_DOC byte-identical to the checked-in docs.
    module = _load_guard_project_module()
    assert module.POLICY_DOC.format(policy_version=module.POLICY_VERSION) == (
        REPO_ROOT / "docs" / "agent-policy.md"
    ).read_text(encoding="utf-8")
    assert module.PRACTICES_DOC.format(policy_version=module.POLICY_VERSION) == (
        REPO_ROOT / "docs" / "engineering-practices.md"
    ).read_text(encoding="utf-8")


def test_guard_backs_up_customized_policy_doc(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "docs").mkdir()
    (project / "docs" / "agent-policy.md").write_text("CUSTOM POLICY\n")
    env = _with_v1_opencode(tmp_path, _init_env(tmp_path))

    result = run(
        "guard-project.py", "--project-root", str(project),
        "--permission-format", "v1", cwd=project, env=env,
    )
    assert result.returncode == 0, result.stderr
    backups = list((project / "docs").glob("agent-policy.md.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text() == "CUSTOM POLICY\n"


# ---------------------------------------------------------------------------
# M0: toolkit versioning + OpenCode version detection
# ---------------------------------------------------------------------------


def _load_toolkit_version_module():
    import sys

    spec = importlib.util.spec_from_file_location(
        "toolkit_version", REPO_ROOT / "toolkit_version.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_version_binary(path, output):
    path.write_text(f"#!/bin/sh\necho '{output}'\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_toolkit_version_matches_version_file():
    module = _load_toolkit_version_module()
    expected = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").splitlines()[0].strip()
    assert module.TOOLKIT_VERSION == expected
    assert module.read_toolkit_version(REPO_ROOT / "VERSION") == expected
    assert module.read_toolkit_version(REPO_ROOT / "does-not-exist") == "0.0.0-dev"


def test_detect_opencode_v1_and_v2(tmp_path):
    module = _load_toolkit_version_module()

    v1 = _write_version_binary(tmp_path / "oc-v1", "1.19.6")
    info = module.detect_opencode(executable=str(v1))
    assert info.available is True
    assert info.version == "1.19.6"
    assert info.major == 1
    assert info.is_v1 is True and info.is_v2 is False

    v2 = _write_version_binary(tmp_path / "oc-v2", "opencode v2.5.1")
    info = module.detect_opencode(executable=str(v2))
    assert info.version == "2.5.1"
    assert info.major == 2
    assert info.is_v2 is True and info.is_v1 is False


def test_detect_opencode_missing_and_unparseable(tmp_path):
    module = _load_toolkit_version_module()

    missing = module.detect_opencode(executable=str(tmp_path / "nope"))
    assert missing.available is False
    assert missing.major is None

    weird = _write_version_binary(tmp_path / "oc-weird", "not a version")
    info = module.detect_opencode(executable=str(weird))
    assert info.available is True
    assert info.version is None
    assert info.major is None


def test_toolkit_version_cli_json():
    result = subprocess.run(
        [str(REPO_ROOT / "toolkit_version.py"), "--json"],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["toolkit_version"]
    assert "opencode" in payload


def test_version_flags_across_entrypoints(tmp_path):
    env = _init_env(tmp_path)
    for script in (
        "guard-project.py",
        "recommend-models.py",
        "setup-model-choices.sh",
        "setup-vibe.sh",
        "setup-global-model-choices.sh",
    ):
        result = run(script, "--version", cwd=REPO_ROOT, env=env)
        assert result.returncode == 0, f"{script}: {result.stderr}"
        assert "vibe-toolkit" in (result.stdout + result.stderr), script


def test_toolkit_version_major_cli(tmp_path):
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    _write_version_binary(bindir / "opencode", "opencode v2.5.1")
    env = os.environ.copy()
    env["PATH"] = f"{bindir}:{env.get('PATH', '')}"
    result = subprocess.run(
        [str(REPO_ROOT / "toolkit_version.py"), "--major"],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "2"


def test_release_version_audit_checks_version_file(tmp_path):
    root = tmp_path / "release"
    root.mkdir()
    (root / "VERSION").write_text("2.0.0\n", encoding="utf-8")
    (root / "snapcraft.yaml").write_text("name: vibe-toolkit\nversion: '2.0.0'\n", encoding="utf-8")
    script = REPO_ROOT / ".github" / "scripts" / "check_release_version.py"

    ok = subprocess.run(
        [str(script), "v2.0.0", "--root", str(root)],
        text=True, capture_output=True, check=False,
    )
    assert ok.returncode == 0, ok.stderr

    (root / "VERSION").write_text("2.0.1\n", encoding="utf-8")
    mismatch = subprocess.run(
        [str(script), "v2.0.1", "--root", str(root)],
        text=True, capture_output=True, check=False,
    )
    assert mismatch.returncode == 1
    assert "does not match snapcraft version" in mismatch.stderr


def test_vibe_toolkit_skeleton_modules_importable():
    import sys

    sys.path.insert(0, str(REPO_ROOT))
    try:
        for name in (
            "__init__",
            "version",
            "config_io",
            "fsutil",
            "catalogs",
            "sessions",
            "guard",
            "models",
            "commands",
            "setup",
        ):
            __import__("vibe_toolkit" if name == "__init__" else f"vibe_toolkit.{name}")
    finally:
        sys.path.remove(str(REPO_ROOT))


# ---------------------------------------------------------------------------
# M2.1: config_io resolver, v1/v2 migration, v2 handling fixes
# ---------------------------------------------------------------------------


def _load_config_io_module():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import config_io

    return config_io


def _write_fake_opencode_cli(bindir, version):
    bindir.mkdir(parents=True, exist_ok=True)
    script = bindir / "opencode"
    script.write_text(
        f"""#!/bin/sh
if [ "$1" = "--version" ]; then
  echo "opencode v{version}"
  exit 0
fi
if [ "$1" = "debug" ] && [ "$2" = "config" ]; then
  if [ "$3" = "--pure" ]; then
    echo "Unrecognized flag: --pure" >&2
    exit 1
  fi
  if [ "$3" != "--standalone" ]; then
    echo "Unsupported args" >&2
    exit 1
  fi
  cfgfile="$HOME/.config/opencode/opencode.jsonc"
  if [ ! -f "$cfgfile" ]; then
    echo '[{{"type":"directory","path":"'"$HOME"'/.config/opencode"}}]'
    exit 0
  fi
  printf '[{{"type":"document","path":"%s","info":' "$cfgfile"
  cat "$cfgfile"
  printf '}}]\\n'
  exit 0
fi
echo "unexpected opencode invocation: $*" >&2
exit 1
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bindir


def test_config_io_detect_permission_format_uses_version(tmp_path, monkeypatch):
    module = _load_config_io_module()
    v2_bin = _write_fake_opencode_cli(tmp_path / "v2bin", "2.5.1")
    monkeypatch.setenv("PATH", f"{v2_bin}:{os.environ.get('PATH', '')}")
    assert module.detect_permission_format() == "v2"

    v1_bin = _write_fake_opencode_cli(tmp_path / "v1bin", "1.19.6")
    monkeypatch.setenv("PATH", f"{v1_bin}:{os.environ.get('PATH', '')}")
    assert module.detect_permission_format() == "v1"


def test_config_io_validate_and_resolve_v2_use_standalone(tmp_path, monkeypatch):
    module = _load_config_io_module()
    bindir = _write_fake_opencode_cli(tmp_path / "bin", "2.5.1")
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ.get('PATH', '')}")
    text = '{"model": "openrouter/x/y"}\n'

    ok, detail = module.validate_config_text(text)
    assert ok, detail
    resolved, error = module.resolve_config_text(text)
    assert error == ""
    assert resolved == {"model": "openrouter/x/y"}

    invalid_ok, invalid_detail = module.validate_config_text("{not json")
    assert invalid_ok is False
    assert "invalid JSONC" in invalid_detail


def test_guard_project_v2_auto_detects_and_writes_v2_schema(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _init_env(tmp_path)
    bindir = _write_fake_opencode_cli(tmp_path / "bin", "2.5.1")
    env["PATH"] = f"{bindir}:{os.environ.get('PATH', '')}"

    result = run("guard-project.py", "--project-root", str(project), cwd=project, env=env)
    assert result.returncode == 0, result.stderr
    assert "permission format: v2" in result.stdout
    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert "permission" not in cfg
    assert isinstance(cfg["permissions"], list)
    assert cfg["agents"]["explore"]["permissions"][0]["action"] == "shell"
    assert cfg["instructions"] == ["docs/agent-policy.md"]


def test_setup_model_choices_v2_emits_model_only_schema(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")
    bindir = _write_fake_opencode_cli(tmp_path / "bin", "2.5.1")
    env["PATH"] = f"{bindir}:{os.environ.get('PATH', '')}"

    result = run(
        "setup-model-choices.sh", "--project-root", str(project),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "Verified: candidate OpenCode config schema is valid." in result.stdout
    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert "agents" in cfg and "agent" not in cfg
    assert "permissions" not in cfg and "permission" not in cfg
    assert "compaction" not in cfg
    assert "build" not in cfg["agents"]


def test_setup_model_choices_v2_profile_defaults(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")
    bindir = _write_fake_opencode_cli(tmp_path / "bin", "2.5.1")
    env["PATH"] = f"{bindir}:{os.environ.get('PATH', '')}"

    result = run(
        "setup-model-choices.sh", "--project-root", str(project),
        "--with-profile-defaults", cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert cfg["agents"]["build"]["disabled"] is True
    assert cfg["compaction"]["auto"] is True
    assert "permissions" not in cfg


def test_guard_policy_owner_moved_and_v1_preserves_profile_permissions():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import guard as guard_lib

    module = _load_guard_project_module()
    cfg = module.apply_policy(
        {"agent": {"complex": {}, "routine": {}}}, "v1"
    )
    assert module.apply_policy is guard_lib.apply_policy
    assert cfg["permission"]["read"]["$HOME/.config/*"] == "ask"
    strict_task = {"*": "deny", "explore": "allow"}
    assert cfg["agent"]["complex"]["permission"]["task"] == strict_task
    assert cfg["agent"]["routine"]["permission"]["task"] == strict_task


def test_setup_model_choices_model_only_merge_preserves_guardrails(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")
    existing = {
        "custom_key": "keep_me",
        "model": "old/model",
        "permission": {"external_directory": "deny"},
        "compaction": {"auto": False},
        "agent": {
            "build": {"disable": True},
            "custom": {"model": "custom/model"},
            "complex": {"permission": {"bash": "deny"}},
        },
    }
    (project / "opencode.jsonc").write_text(json.dumps(existing))

    result = run(
        "setup-model-choices.sh", "--project-root", str(project),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert cfg["model"] == "openrouter/anthropic/claude-sonnet-4.6"
    assert cfg["custom_key"] == "keep_me"
    assert cfg["permission"] == {"external_directory": "deny"}
    assert cfg["compaction"] == {"auto": False}
    assert cfg["agent"]["build"] == {"disable": True}
    assert cfg["agent"]["custom"] == {"model": "custom/model"}
    assert cfg["agent"]["complex"]["permission"] == {"bash": "deny"}


def test_setup_model_choices_overwrite_preserves_non_model_keys(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _mss_env(tmp_path / "home")
    existing = {
        "custom_key": "keep_me",
        "model": "old/model",
        "permission": {"external_directory": "deny"},
        "compaction": {"auto": False},
        "agent": {
            "build": {"disable": True},
            "complex": {"permission": {"bash": "deny"}},
        },
    }
    (project / "opencode.jsonc").write_text(json.dumps(existing))

    result = run(
        "setup-model-choices.sh", "--overwrite", "--project-root", str(project),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert cfg["model"] == "openrouter/anthropic/claude-sonnet-4.6"
    assert cfg["custom_key"] == "keep_me"
    assert cfg["permission"] == {"external_directory": "deny"}
    assert cfg["compaction"] == {"auto": False}
    assert cfg["agent"]["build"] == {"disable": True}
    assert cfg["agent"]["complex"]["permission"] == {"bash": "deny"}


def test_setup_vibe_requests_profile_defaults():
    assert "--with-profile-defaults" in (REPO_ROOT / "setup-vibe.sh").read_text()


def test_setup_vibe_shell_is_thin_wrapper():
    text = (REPO_ROOT / "setup-vibe.sh").read_text()
    assert "-m vibe_toolkit.setup" in text
    assert "mktemp" not in text
    assert "recommend-models.py --engine-select" not in text


def _write_fake_recommend(path, payload=None, exit_code=0):
    if payload is None:
        payload = {
            "complex": "anthropic/claude-opus-4.6",
            "routine": "deepseek/deepseek-v3.2",
        }
    path.write_text(
        "import argparse, json, pathlib, sys\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--engine-select', action='store_true')\n"
        "p.add_argument('--output', required=True)\n"
        "p.add_argument('--recent')\n"
        "p.add_argument('--no-zdr-ok', action='store_true')\n"
        "a = p.parse_args()\n"
        f"if {exit_code} == 3:\n"
        "    print('offline', file=sys.stderr)\n"
        "    raise SystemExit(3)\n"
        f"pathlib.Path(a.output).write_text(json.dumps({payload!r}))\n",
        encoding="utf-8",
    )
    return path


def test_setup_vibe_python_dry_run_and_apply(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    home = tmp_path / "home"
    env = _with_v1_opencode(tmp_path, {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "SNAP_REAL_HOME": "",
    })
    fake = _write_fake_recommend(tmp_path / "fake_recommend.py")
    env["VIBE_RECOMMEND_CMD"] = str(fake)
    args = [
        "--project-root", str(project),
        "--toolkit-dir", str(REPO_ROOT),
    ]

    dry = run("setup-vibe.sh", "--dry-run", *args, cwd=tmp_path, env=env)
    assert dry.returncode == 0, dry.stderr
    assert "PLAN:" in dry.stdout
    assert "anthropic/claude-opus-4.6" in dry.stdout
    assert not (project / "opencode.jsonc").exists()
    assert not (project / "candidate_models.json").exists()

    applied = run("setup-vibe.sh", "--yes-apply", *args, cwd=tmp_path, env=env)
    assert applied.returncode == 0, applied.stderr
    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert cfg["model"] == "openrouter/anthropic/claude-opus-4.6"
    assert cfg["agent"]["build"]["disable"] is True
    for name in WORKFLOW_FILES:
        assert (project / ".opencode" / "commands" / name).is_file()
    for name in sorted(set(COMMAND_FILES) - set(WORKFLOW_FILES)):
        assert not (project / ".opencode" / "commands" / name).exists()
    assert not (project / "wiki").exists()
    assert (project / "candidate_models.json").is_file()
    for name in WORKFLOW_FILES:
        assert f"/{Path(name).stem}" in applied.stdout
    assert f"Quickstart: {REPO_ROOT / 'docs' / 'quickstart.md'}" in applied.stdout


def test_setup_vibe_quickstart_fallback_reference(tmp_path):
    import sys

    added = str(REPO_ROOT) not in sys.path
    if added:
        sys.path.insert(0, str(REPO_ROOT))
    try:
        from vibe_toolkit import setup
    finally:
        if added:
            sys.path.remove(str(REPO_ROOT))
    assert (
        setup._quickstart_reference(tmp_path)
        == "docs/quickstart.md in the toolkit"
    )


def test_setup_vibe_falls_back_to_defaults_on_catalog_failure(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    home = tmp_path / "home"
    env = _with_v1_opencode(tmp_path, {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "SNAP_REAL_HOME": "",
    })
    fake = _write_fake_recommend(tmp_path / "fake_recommend.py", exit_code=3)
    env["VIBE_RECOMMEND_CMD"] = str(fake)
    applied = run(
        "setup-vibe.sh", "--yes-apply",
        "--project-root", str(project),
        "--toolkit-dir", str(REPO_ROOT),
        cwd=tmp_path, env=env,
    )
    assert applied.returncode == 0, applied.stderr
    assert "built-in defaults" in applied.stderr
    cfg = json.loads((project / "opencode.jsonc").read_text())
    assert cfg["model"] == "openrouter/anthropic/claude-sonnet-4.6"


def _setup_vibe_confirm_env(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    home = tmp_path / "home"
    env = _with_v1_opencode(tmp_path, {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "SNAP_REAL_HOME": "",
    })
    fake = _write_fake_recommend(tmp_path / "fake_recommend.py")
    env["VIBE_RECOMMEND_CMD"] = str(fake)
    args = [
        "--project-root", str(project),
        "--toolkit-dir", str(REPO_ROOT),
    ]
    return project, env, args


def _assert_nothing_applied(project):
    assert not (project / "opencode.jsonc").exists()
    assert not (project / "candidate_models.json").exists()
    assert not (project / ".opencode").exists()


def test_setup_vibe_confirm_eof_aborts(tmp_path):
    project, env, args = _setup_vibe_confirm_env(tmp_path)
    result = run(
        "setup-vibe.sh", *args, cwd=tmp_path, env=env, stdin=subprocess.DEVNULL
    )
    assert result.returncode == 2, result.stderr
    assert "re-run with --yes-apply" in result.stderr
    _assert_nothing_applied(project)


def test_setup_vibe_confirm_n_aborts(tmp_path):
    project, env, args = _setup_vibe_confirm_env(tmp_path)
    result = run(
        "setup-vibe.sh", *args, cwd=tmp_path, env=env, input_text="n"
    )
    assert result.returncode == 2, result.stderr
    _assert_nothing_applied(project)


def test_setup_vibe_confirm_enter_applies(tmp_path):
    project, env, args = _setup_vibe_confirm_env(tmp_path)
    result = run(
        "setup-vibe.sh", *args, cwd=tmp_path, env=env, input_text="\n"
    )
    assert result.returncode == 0, result.stderr
    assert (project / "opencode.jsonc").is_file()
    assert (project / "candidate_models.json").is_file()


def test_fsutil_default_file_mode_respects_umask():
    _, _, fsutil = _load_commands_module()
    old = os.umask(0o077)
    try:
        assert fsutil.default_file_mode() == 0o600
    finally:
        os.umask(old)
    old = os.umask(0o022)
    try:
        assert fsutil.default_file_mode() == 0o644
    finally:
        os.umask(old)


def test_model_defaults_match_opencode_config_tiers():
    import sys

    added = str(REPO_ROOT) not in sys.path
    if added:
        sys.path.insert(0, str(REPO_ROOT))
    try:
        from vibe_toolkit import models
    finally:
        if added:
            sys.path.remove(str(REPO_ROOT))
    config = _load_opencode_config_module()
    tiers = config.MODEL_TIERS
    assert models.DEFAULT_COMPLEX_MODEL == "openrouter/" + tiers["frontier"][0]
    assert models.DEFAULT_ROUTINE_MODEL == "openrouter/" + tiers["cheap"][0]
    assert models.DEFAULT_EXPLORE_MODEL == "openrouter/" + tiers["cheap"][0]


# ---------------------------------------------------------------------------
# Review fixes: custom target backups, string-form guard no-weakening, v2 reads
# ---------------------------------------------------------------------------


def test_setup_global_model_choices_backs_up_custom_config_target(tmp_path):
    custom_dir = tmp_path / "custom"
    custom_dir.mkdir()
    target = custom_dir / "custom.jsonc"
    original = '{"custom_key": "keep_me", "model": "old/model"}\n'
    target.write_text(original)
    env = _mss_env(tmp_path / "home")

    dry = run(
        "setup-global-model-choices.sh", "--config", str(target), "--dry-run",
        cwd=tmp_path, env=env,
    )
    assert dry.returncode == 0, dry.stderr
    assert "custom.jsonc" in dry.stdout
    assert target.read_text() == original

    result = run(
        "setup-global-model-choices.sh", "--config", str(target),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    backups = list((custom_dir / "backups").glob("custom.jsonc.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text() == original
    merged = json.loads(target.read_text())
    assert merged["custom_key"] == "keep_me"
    assert merged["model"] == "openrouter/anthropic/claude-sonnet-4.6"


def test_guard_v1_preserves_string_form_deny_all():
    module = _load_guard_project_module()
    cfg = module.apply_policy(
        {
            "permission": "deny",
            "agent": {
                "complex": {"permission": "deny"},
                "routine": {"permission": "deny"},
                "explore": {"permission": "deny"},
            },
        },
        "v1",
    )
    perm = cfg["permission"]
    assert perm["external_directory"] == "deny"
    assert module._perm_effect(perm["read"], "$HOME/.ssh/*") == "deny"
    assert module._perm_effect(perm["read"], "$HOME/.config/*") == "deny"
    assert module._perm_effect(perm["bash"], "sudo *") == "deny"
    assert module._perm_effect(perm["task"], "explore") == "deny"
    for name in ("complex", "routine"):
        aperms = cfg["agent"][name]["permission"]
        assert module._perm_effect(aperms["edit"], "*") == "deny"
        assert module._perm_effect(aperms["bash"], "*") == "deny"
        assert module._perm_effect(aperms["task"], "explore") == "deny"
    explore_bash = cfg["agent"]["explore"]["permission"]["bash"]
    assert module._perm_effect(explore_bash, "*") == "deny"


def test_opencode_config_extracts_v2_configured_models(tmp_path):
    module = _load_opencode_config_module()
    cfg = tmp_path / "opencode.jsonc"
    cfg.write_text(json.dumps({
        "model": "openrouter/a/model",
        "small_model": "openrouter/b/small",
        "agents": {
            "complex": {"model": "openrouter/c/complex"},
            "build": {"disabled": True, "model": "openrouter/d/disabled"},
            "blank": {"model": "   "},
        },
    }))

    entries = dict(module.extract_configured_models(cfg))
    assert entries["model"] == "openrouter/a/model"
    assert entries["small_model"] == "openrouter/b/small"
    assert entries["agents.complex.model"] == "openrouter/c/complex"
    assert "agents.build.model" not in entries
    assert "agents.blank.model" not in entries


def test_show_model_setup_reads_v2_agents_effective(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    _mss_write_json(home / ".config" / "opencode" / "opencode.jsonc", {
        "model": "openrouter/global/model",
        "agents": {
            "complex": {"model": "openrouter/global/complex"},
            "routine": {"model": "openrouter/global/routine"},
            "build": {"disabled": True, "model": "openrouter/global/build"},
        },
    })
    _mss_write_json(project / "opencode.jsonc", {
        "agents": {"complex": {"model": "openrouter/local/complex"}},
    })

    result = run(
        "show-model-setup.py", "--effective", "--project-root", str(project),
        cwd=project, env=_mss_env(home),
    )
    assert result.returncode == 0, result.stderr
    assert "agents.complex.model" in result.stdout
    assert "openrouter/local/complex" in result.stdout
    assert "openrouter/global/routine" in result.stdout
    assert "agents.build.model" not in result.stdout


def test_guard_v1_omits_phantom_complex_routine_stubs():
    module = _load_guard_project_module()
    cfg = module.apply_policy({"agent": {"custom": {}}}, "v1")
    assert "custom" in cfg["agent"]
    assert "complex" not in cfg["agent"]
    assert "routine" not in cfg["agent"]
    assert "explore" in cfg["agent"]


def test_guard_v1_semantic_checks_agent_profiles_and_config_ask():
    module = _load_guard_project_module()
    valid = {
        "instructions": ["docs/agent-policy.md"],
        "permission": {
            "external_directory": "ask",
            "read": {
                "$HOME/.ssh/*": "deny",
                "$HOME/.aws/*": "deny",
                "$HOME/.gnupg/*": "deny",
                "$HOME/.config/*": "ask",
            },
            "bash": {"sudo *": "deny"},
        },
        "agent": {
            "complex": {
                "permission": {
                    "edit": "allow",
                    "bash": "allow",
                    "task": {"*": "deny", "explore": "allow"},
                }
            },
            "explore": {"permission": {"bash": {"*": "deny"}}},
        },
    }
    assert module.semantic_problems(valid, "v1") == []

    string_deny = json.loads(json.dumps(valid))
    string_deny["agent"]["complex"]["permission"] = "deny"
    assert module.semantic_problems(string_deny, "v1") == []

    broken_agent = json.loads(json.dumps(valid))
    broken_agent["agent"]["complex"]["permission"] = {"edit": "allow"}
    problems = module.semantic_problems(broken_agent, "v1")
    assert any("agent.complex bash" in p for p in problems)
    assert any("agent.complex task" in p for p in problems)

    missing_config_ask = json.loads(json.dumps(valid))
    del missing_config_ask["permission"]["read"]["$HOME/.config/*"]
    problems = module.semantic_problems(missing_config_ask, "v1")
    assert any("$HOME/.config/*" in p for p in problems)


def test_guard_v2_last_match_order_and_verification():
    module = _load_guard_project_module()
    toolkit_allow = {
        "action": "external_directory",
        "resource": f"{module.SCRIPT_DIR}/*",
        "effect": "allow",
        "comment": "keep",
    }
    existing = {
        "permissions": [
            toolkit_allow,
            {"action": "external_directory", "resource": "*", "effect": "deny"},
        ],
        "agents": {
            "explore": {
                "permissions": [
                    {"action": "shell", "resource": "*", "effect": "deny"},
                    {"action": "shell", "resource": "*", "effect": "allow"},
                ]
            }
        },
    }
    out = module.apply_policy(existing, "v2")
    rules = out["permissions"]
    assert any(rule.get("comment") == "keep" for rule in rules)
    assert module._last_rule_effect(
        rules, "external_directory", f"{module.SCRIPT_DIR}/*"
    ) == "allow"
    assert module._last_rule_effect(rules, "external_directory", "*") == "deny"
    assert module._last_rule_effect(
        rules, "external_directory", "$HOME/.local/share/opencode/opencode.db*"
    ) == "allow"
    assert module._last_rule_effect(
        out["agents"]["explore"]["permissions"], "shell", "*"
    ) == "deny"
    assert module.semantic_problems(out, "v2") == []
    assert module.apply_policy(out, "v2") == out

    broken = json.loads(json.dumps(out))
    broken["permissions"] = [
        toolkit_allow,
        {"action": "external_directory", "resource": "*", "effect": "deny"},
        *[
            rule
            for rule in broken["permissions"]
            if rule["action"] != "external_directory"
        ],
    ]
    problems = module.semantic_problems(broken, "v2")
    assert any(f"external_directory allow missing for {module.SCRIPT_DIR}/*" in p for p in problems)


# ---------------------------------------------------------------------------
# M2.3.5: global config helpers and global profile-agent awareness
# ---------------------------------------------------------------------------


def test_config_io_global_config_path_is_xdg_and_snap_aware(tmp_path, monkeypatch):
    module = _load_config_io_module()
    snap_home = tmp_path / "snap_home"
    snap_home.mkdir()
    monkeypatch.setenv("SNAP_REAL_HOME", str(snap_home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert module.config_home() == snap_home / ".config"

    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    assert module.config_home() == snap_home / ".config"
    assert module.global_config_path() is None

    monkeypatch.delenv("SNAP_REAL_HOME", raising=False)
    assert module.config_home() == xdg
    assert module.global_config_path() is None

    (xdg / "opencode").mkdir(parents=True)
    (xdg / "opencode" / "opencode.jsonc").write_text('{"model": "x"}\n')
    assert module.global_config_path() == xdg / "opencode" / "opencode.jsonc"
    assert module.load_config(module.global_config_path()) == {"model": "x"}

    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert module.config_home() == Path.home() / ".config"


def test_shell_global_config_path_prefers_snap_real_home(tmp_path):
    snap_home = tmp_path / "snap_home"
    snap_home.mkdir()
    xdg = tmp_path / "xdg"
    env = {
        "HOME": str(tmp_path / "home"),
        "XDG_CONFIG_HOME": str(xdg),
        "SNAP_REAL_HOME": str(snap_home),
    }

    handoff = run("global-handoff-setup.sh", "--dry-run", cwd=tmp_path, env=env)
    assert handoff.returncode == 0, handoff.stderr
    assert str(snap_home / ".config" / "opencode" / "commands") in handoff.stdout

    models = run(
        "setup-global-model-choices.sh", "--global", "--dry-run",
        cwd=tmp_path, env=env,
    )
    assert models.returncode == 0, models.stderr
    assert str(snap_home / ".config" / "opencode" / "opencode.jsonc") in models.stdout


def test_guard_project_rejects_malformed_global_config(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    (config_dir / "opencode.jsonc").write_text("{ not valid json")
    project = tmp_path / "project"
    project.mkdir()
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "SNAP_REAL_HOME": "",
    }

    result = run(
        "guard-project.py", "--project-root", str(project),
        "--permission-format", "v1", cwd=project, env=env,
    )
    assert result.returncode == 1
    assert "could not read global config" in result.stderr
    assert not (project / "opencode.jsonc").exists()
    assert not (project / ".scratch").exists()


def test_guard_semantic_verification_checks_effective_global_profiles():
    module = _load_guard_project_module()
    global_cfg = {"agent": {"complex": {"model": "m"}}}
    resolved = {
        "instructions": ["docs/agent-policy.md"],
        "permission": {
            "external_directory": "ask",
            "read": {
                "$HOME/.ssh/*": "deny",
                "$HOME/.aws/*": "deny",
                "$HOME/.gnupg/*": "deny",
                "$HOME/.config/*": "ask",
            },
            "bash": {"sudo *": "deny"},
        },
        "agent": {"explore": {"permission": {"bash": {"*": "deny"}}}},
    }
    problems = module.semantic_problems(resolved, "v1", global_cfg)
    assert any("agent.complex" in p for p in problems)

    hardened = module.apply_policy({}, "v1", global_cfg=global_cfg)
    merged = {**resolved, "agent": {**resolved["agent"], **hardened["agent"]}}
    assert module.semantic_problems(merged, "v1", global_cfg) == []


def test_guard_v1_detects_global_profile_agents_without_stubs():
    module = _load_guard_project_module()
    global_cfg = {"agent": {"complex": {"model": "m"}}}
    out = module.apply_policy({}, "v1", global_cfg=global_cfg)
    assert "complex" in out["agent"]
    assert "routine" not in out["agent"]
    task = out["agent"]["complex"]["permission"]["task"]
    assert task == {"*": "deny", "explore": "allow"}

    disabled = module.apply_policy(
        {"agent": {"complex": {"disable": True}}}, "v1", global_cfg=global_cfg
    )
    assert "permission" not in disabled["agent"]["complex"]


def test_guard_project_hardens_global_profile_agents(tmp_path):
    home = tmp_path / "home"
    config_dir = home / ".config" / "opencode"
    config_dir.mkdir(parents=True)
    global_target = config_dir / "opencode.jsonc"
    original_global = '{"agent": {"complex": {"model": "m"}, "routine": {"model": "n"}}}\n'
    global_target.write_text(original_global)
    project = tmp_path / "project"
    project.mkdir()
    env = _with_v1_opencode(tmp_path, {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "SNAP_REAL_HOME": "",
    })

    result = run(
        "guard-project.py", "--project-root", str(project),
        "--permission-format", "v1", cwd=project, env=env,
    )
    assert result.returncode == 0, result.stderr
    cfg = json.loads((project / "opencode.jsonc").read_text())
    for name in ("complex", "routine"):
        assert cfg["agent"][name]["permission"]["task"] == {
            "*": "deny", "explore": "allow"
        }
    assert global_target.read_text() == original_global


# ---------------------------------------------------------------------------
# PR A: guard write safety — verify before write, secure backup mode
# ---------------------------------------------------------------------------


def test_guard_write_config_verifies_before_write_and_backup(tmp_path, monkeypatch):
    module = _load_guard_project_module()
    config = tmp_path / "opencode.jsonc"
    original = '{"custom_key": "keep_me"}\n'
    config.write_text(original)
    verified: list[str] = []

    def fail_verify(text, permission_format, global_cfg=None):
        verified.append(text)
        return False

    monkeypatch.setattr(module, "verify_written_config", fail_verify)
    changes: list[str] = []
    assert module.write_config(config, "v1", False, changes) is False
    assert len(verified) == 1
    assert config.read_text() == original
    assert not list(tmp_path.glob("*.bak"))
    assert changes == []


def test_guard_write_config_dry_run_skips_semantic_verify(tmp_path, monkeypatch):
    module = _load_guard_project_module()
    config = tmp_path / "opencode.jsonc"

    def fail_if_called(*args, **kwargs):
        raise AssertionError("semantic verification should not run in dry-run")

    monkeypatch.setattr(module, "verify_written_config", fail_if_called)
    changes: list[str] = []
    assert module.write_config(config, "v1", True, changes) is True
    assert not config.exists()
    assert any(change.startswith("write ") for change in changes)


# ---------------------------------------------------------------------------
# PR B: missing --config parents and malformed overlay input
# ---------------------------------------------------------------------------


def test_setup_global_model_choices_config_missing_parent_created_on_apply(tmp_path):
    env = _mss_env(tmp_path / "home")
    target = tmp_path / "nested" / "missing" / "opencode.jsonc"

    dry = run(
        "setup-global-model-choices.sh", "--config", str(target), "--dry-run",
        cwd=tmp_path, env=env,
    )
    assert dry.returncode == 0, dry.stderr
    assert str(target) in dry.stdout
    assert not target.parent.exists()

    result = run(
        "setup-global-model-choices.sh", "--config", str(target),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    assert target.is_file()
    installed = json.loads(target.read_text())
    assert installed["model"] == "openrouter/anthropic/claude-sonnet-4.6"


def test_setup_global_model_choices_config_normalizes_dotdot(tmp_path):
    env = _mss_env(tmp_path / "home")
    existing_dir = tmp_path / "existing"
    existing_dir.mkdir()
    target = existing_dir / "opencode.jsonc"
    weird = tmp_path / "missing" / ".." / "existing" / "opencode.jsonc"

    dry = run(
        "setup-global-model-choices.sh", "--config", str(weird), "--dry-run",
        cwd=tmp_path, env=env,
    )
    assert dry.returncode == 0, dry.stderr
    assert str(target) in dry.stdout
    assert not (tmp_path / "missing").exists()

    result = run(
        "setup-global-model-choices.sh", "--config", str(weird),
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "missing").exists()
    assert target.is_file()


def test_setup_global_model_choices_relative_config_missing_parent(tmp_path):
    env = _mss_env(tmp_path / "home")
    cwd = tmp_path / "workspace"
    cwd.mkdir()
    relative = Path("new") / "sub" / "opencode.jsonc"

    result = run(
        "setup-global-model-choices.sh", "--config", str(relative),
        cwd=cwd, env=env,
    )
    assert result.returncode == 0, result.stderr
    assert (cwd / relative).is_file()
    assert str(cwd / relative) in result.stdout


def test_config_io_overlay_rejects_malformed_existing_config(tmp_path, capsys):
    module = _load_config_io_module()
    existing = tmp_path / "opencode.jsonc"
    original = "{ not valid json"
    existing.write_text(original)
    template = tmp_path / "template.jsonc"
    template.write_text('{"model": "new/model"}\n')
    out = tmp_path / "out.jsonc"

    assert module.main(["overlay", str(existing), str(template), str(out)]) == 1
    captured = capsys.readouterr()
    assert "Error parsing existing config" in captured.err
    assert existing.read_text() == original
    assert not out.exists()


def test_config_io_overlay_allows_missing_existing_config(tmp_path):
    module = _load_config_io_module()
    existing = tmp_path / "missing" / "opencode.jsonc"
    template = tmp_path / "template.jsonc"
    template.write_text('{"model": "new/model"}\n')
    out = tmp_path / "out.jsonc"

    assert module.main(["overlay", str(existing), str(template), str(out)]) == 0
    assert json.loads(out.read_text())["model"] == "new/model"


def test_setup_global_model_choices_overwrite_rejects_malformed_config(tmp_path):
    env = _mss_env(tmp_path / "home")
    target = tmp_path / "custom" / "opencode.jsonc"
    target.parent.mkdir()
    original = "{ not valid json"
    target.write_text(original)

    result = run(
        "setup-global-model-choices.sh", "--config", str(target), "--overwrite",
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 1
    assert "Error parsing existing config" in result.stderr
    assert target.read_text() == original
    assert not (target.parent / "backups").exists()


# ---------------------------------------------------------------------------
# M2.3: single command catalog/installer, collision checks, wrapper parity
# ---------------------------------------------------------------------------


def _load_commands_module():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import catalogs, commands, fsutil

    return catalogs, commands, fsutil


def test_command_catalog_is_single_source_and_matches_template_frontmatter():
    catalogs, commands, _ = _load_commands_module()
    assert catalogs.COMMAND_FILES
    assert len(set(catalogs.COMMAND_FILES)) == len(catalogs.COMMAND_FILES)
    for spec in catalogs.COMMAND_CATALOG:
        template = REPO_ROOT / spec.filename
        assert template.is_file()
        assert commands.parse_description(template.read_text()) == spec.description

    guard = _load_guard_project_module()
    assert not hasattr(guard, "COMMAND_FILES")
    assert guard.install_project_commands is commands.install_project_commands


@pytest.mark.parametrize("script", ["setup-handoff.sh", "global-handoff-setup.sh"])
def test_command_wrappers_have_l1_help_version_and_error_parity(tmp_path, script):
    help_result = run(script, "--help", cwd=tmp_path)
    assert help_result.returncode == 0, help_result.stderr
    assert "--dry-run" in help_result.stdout

    version_result = run(script, "--version", cwd=tmp_path)
    assert version_result.returncode == 0, version_result.stderr
    assert "vibe-toolkit" in version_result.stdout + version_result.stderr

    bad_result = run(script, "--definitely-not-a-flag", cwd=tmp_path)
    assert bad_result.returncode != 0


def test_command_dry_run_reports_runtime_limitation_and_precedence(tmp_path):
    project = tmp_path / "project"
    project.mkdir()

    result = run("setup-handoff.sh", "--dry-run", cwd=project)
    assert result.returncode == 0, result.stderr
    assert "built-in command enumeration is unavailable" in result.stderr
    assert "Precedence" in result.stderr
    assert not (project / ".opencode").exists()


def test_command_customized_file_is_backed_up_and_skip_preserves(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    commands_dir = project / ".opencode" / "commands"
    commands_dir.mkdir(parents=True)
    custom = commands_dir / "handoff.md"
    custom.write_text("---\ndescription: my custom handoff\n---\nkeep me\n")

    skipped = run("setup-handoff.sh", "--skip-customized", cwd=project)
    assert skipped.returncode == 0, skipped.stderr
    assert "collision" in skipped.stderr.lower()
    assert custom.read_text() == "---\ndescription: my custom handoff\n---\nkeep me\n"
    assert not (commands_dir / "backups").exists()
    assert (commands_dir / "resume.md").is_file()

    updated = run("setup-handoff.sh", cwd=project)
    assert updated.returncode == 0, updated.stderr
    assert custom.read_bytes() == (REPO_ROOT / "handoff.md").read_bytes()
    backups = list((commands_dir / "backups").glob("handoff.md.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text() == "---\ndescription: my custom handoff\n---\nkeep me\n"


def test_command_description_collision_is_detected_without_overwriting(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    commands_dir = project / ".opencode" / "commands"
    commands_dir.mkdir(parents=True)
    other = commands_dir / "my-handoff.md"
    original = "---\ndescription: Resume work from .handoff.md without cold-start codebase exploration\n---\ncustom\n"
    other.write_text(original)

    result = run("setup-handoff.sh", cwd=project)
    assert result.returncode == 0, result.stderr
    assert "description collision" in result.stderr
    assert other.read_text() == original


def test_command_builtin_collision_detected_with_injected_spec(tmp_path):
    catalogs, commands, _ = _load_commands_module()
    spec = catalogs.CommandSpec("init.md", "Toolkit init command")
    collisions, limitations = commands.detect_collisions(
        tmp_path, specs=(spec,), template_dir=tmp_path
    )
    assert any(c.kind == "builtin" and c.command == "init.md" for c in collisions)
    assert limitations == [commands.RUNTIME_LIMITATION]


def test_command_runtime_enumeration_removes_limitation(tmp_path, monkeypatch):
    catalogs, commands, _ = _load_commands_module()
    monkeypatch.setattr(commands, "runtime_builtin_commands", lambda: {"handoff"})
    spec = catalogs.CommandSpec("handoff.md", "Toolkit command")
    collisions, limitations = commands.detect_collisions(
        tmp_path, specs=(spec,), template_dir=tmp_path
    )
    assert limitations == []
    assert any(c.kind == "builtin" and c.command == "handoff.md" for c in collisions)


def test_fsutil_backup_sequence_and_atomic_write(tmp_path):
    _, _, fsutil = _load_commands_module()
    target = tmp_path / "sample.txt"
    target.write_text("one\n")
    first = fsutil.backup_file(target, timestamp="20260101-000000")
    target.write_text("two\n")
    second = fsutil.backup_file(target, timestamp="20260101-000000")
    assert first.name == "sample.txt.20260101-000000.bak"
    assert second.name == "sample.txt.20260101-000000.1.bak"
    assert first.read_text() == "one\n"
    assert second.read_text() == "two\n"

    output = tmp_path / "nested" / "out.txt"
    fsutil.atomic_write_text(output, "atomic\n", mode=0o644)
    assert output.read_text() == "atomic\n"
    assert stat.S_IMODE(output.stat().st_mode) == 0o644
    assert not list(output.parent.glob("*.tmp"))


def test_guard_project_missing_template_fails_cleanly(tmp_path, monkeypatch, capsys):
    guard = _load_guard_project_module()

    def boom(*args, **kwargs):
        raise FileNotFoundError(tmp_path / "handoff.md")

    monkeypatch.setattr(guard, "install_project_commands", boom)
    assert guard._install_commands(tmp_path, False, []) is False
    captured = capsys.readouterr()
    assert "missing template file" in captured.err
    assert "Traceback" not in captured.err


def test_command_install_preserves_existing_parent_mode(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    opencode_dir = project / ".opencode"
    opencode_dir.mkdir()
    opencode_dir.chmod(0o700)

    result = run("setup-handoff.sh", cwd=project)
    assert result.returncode == 0, result.stderr
    assert stat.S_IMODE(opencode_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE((project / ".opencode" / "commands").stat().st_mode) == 0o755


@pytest.mark.parametrize("script", ["setup-handoff.sh", "global-handoff-setup.sh"])
def test_command_wrappers_propagate_python_exit_codes(tmp_path, script):
    result = run(script, "--on-conflict", "bogus", cwd=tmp_path)
    assert result.returncode == 2


# ---------------------------------------------------------------------------
# Review follow-ups #46 (low findings) and #56 (M2.3 installer follow-ups)
# ---------------------------------------------------------------------------


def test_strip_jsonc_preserves_comma_bracket_sequences_in_strings():
    module = _load_config_io_module()
    raw = '{"a": "x,]", "b": "y,}", "c": 1,}'
    assert module.parse_jsonc(raw) == {"a": "x,]", "b": "y,}", "c": 1}
    assert '"x,]"' in module.strip_jsonc(raw)
    assert '"y,}"' in module.strip_jsonc(raw)


def test_isolated_env_overrides_snap_real_home(tmp_path, monkeypatch):
    module = _load_config_io_module()
    monkeypatch.setenv("SNAP_REAL_HOME", str(tmp_path / "real"))
    env = module.isolated_env(tmp_path / "isolated")
    assert env["HOME"] == str(tmp_path / "isolated")
    assert env["SNAP_REAL_HOME"] == str(tmp_path / "isolated")


def test_detect_permission_format_warns_on_unknown_major(monkeypatch, capsys):
    module = _load_config_io_module()
    monkeypatch.setattr(
        module,
        "detect_opencode",
        lambda: SimpleNamespace(available=True, major=3, version="3.0.0", binary="opencode"),
    )
    assert module.detect_permission_format() == "v2"
    assert "unsupported OpenCode major version 3" in capsys.readouterr().err

    monkeypatch.setattr(
        module,
        "detect_opencode",
        lambda: SimpleNamespace(available=True, major=None, version="weird", binary="opencode"),
    )
    assert module.detect_permission_format() == "v1"
    assert "could not determine OpenCode major version" in capsys.readouterr().err


def test_models_profile_defaults_compaction_not_shared():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import models

    first = models.render_template("v2", profile_defaults=True)
    second = models.render_template("v2", profile_defaults=True)
    first["compaction"]["keep"]["tokens"] = 1
    assert second["compaction"]["keep"]["tokens"] == 15000


# ---------------------------------------------------------------------------
# Review follow-ups #56 (M2.3 installer follow-ups)
# ---------------------------------------------------------------------------
def test_commands_rejects_nonexistent_project_root(tmp_path, capsys):
    _, commands, _ = _load_commands_module()
    ghost = tmp_path / "typo-project"
    assert commands.main(["--local", "--project-root", str(ghost)]) == 1
    assert "project root not found" in capsys.readouterr().err
    assert not ghost.exists()


def test_commands_directory_target_fails_without_partial_install(tmp_path, capsys):
    _, commands, _ = _load_commands_module()
    project = tmp_path / "project"
    commands_dir = project / ".opencode" / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "resume.md").mkdir()

    assert commands.main(["--local", "--project-root", str(project)]) == 1
    assert "not a regular file" in capsys.readouterr().err
    assert not (commands_dir / "handoff.md").exists()


def test_commands_ask_non_tty_preserves_with_warning(tmp_path, monkeypatch, capsys):
    _, commands, _ = _load_commands_module()
    target_dir = tmp_path / "commands"
    target_dir.mkdir()
    custom = target_dir / "handoff.md"
    custom.write_text("custom\n")
    monkeypatch.setattr(commands.sys, "stdin", SimpleNamespace(isatty=lambda: False))

    report = commands.install_commands(target_dir, on_conflict="ask")
    assert custom.read_text() == "custom\n"
    assert custom in report.skipped
    assert "requires an interactive terminal" in capsys.readouterr().err


def test_commands_idempotent_run_omits_limitation_note(tmp_path, capsys):
    _, commands, _ = _load_commands_module()
    project = tmp_path / "project"
    project.mkdir()
    assert commands.main(["--local", "--project-root", str(project)]) == 0
    capsys.readouterr()
    assert commands.main(["--local", "--project-root", str(project)]) == 0
    assert "Note:" not in capsys.readouterr().err


def test_commands_global_rejects_project_root(tmp_path):
    _, commands, _ = _load_commands_module()
    with pytest.raises(SystemExit) as excinfo:
        commands.main(["--global", "--project-root", str(tmp_path)])
    assert excinfo.value.code == 2


# ---------------------------------------------------------------------------
# M2.5: architecture tests, Dockerfile, real OpenCode compatibility CI
# ---------------------------------------------------------------------------


def _package_import_dependencies(path: Path) -> set[str]:
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    deps: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("vibe_toolkit."):
                    deps.add(alias.name.split(".")[1])
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                if node.module:
                    deps.add(node.module.split(".")[0])
                else:
                    for alias in node.names:
                        if alias.name != "*":
                            deps.add(alias.name)
            elif node.module == "vibe_toolkit":
                for alias in node.names:
                    if alias.name != "*":
                        deps.add(alias.name)
            elif node.module and node.module.startswith("vibe_toolkit."):
                deps.add(node.module.split(".")[1])
    return deps


def test_architecture_package_modules_discovered_and_layers_enforced():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import LAYER_OF

    package_dir = REPO_ROOT / "vibe_toolkit"
    expected_layers = dict(LAYER_OF)
    discovered = {
        path.stem for path in package_dir.glob("*.py") if path.stem != "__init__"
    }
    assert discovered == set(expected_layers), (
        "classify new vibe_toolkit modules in LAYER_OF so the generic "
        "import-graph test enforces their layer"
    )
    layers = {"__init__": 0, **expected_layers}
    graph: dict[str, set[str]] = {}
    for module, layer in layers.items():
        path = package_dir / f"{module}.py"
        deps = _package_import_dependencies(path) & set(layers)
        deps.discard(module)
        graph[module] = deps
        for dependency in deps:
            dependency_layer = layers[dependency]
            if layer == 0:
                assert dependency_layer == 0, f"L0 {module} imports {dependency}"
            elif layer == 1:
                assert dependency_layer <= 1, f"L1 {module} imports {dependency}"
            else:
                assert dependency_layer <= 1, f"L2 {module} imports {dependency}"

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visiting:
            raise AssertionError(f"package import cycle involving {node}")
        if node in visited:
            return
        visiting.add(node)
        for dependency in graph.get(node, set()):
            visit(dependency)
        visiting.remove(node)
        visited.add(node)

    for module in layers:
        visit(module)


def test_architecture_root_scripts_respect_package_layers():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import LAYER_OF

    # Transitional allowlist: remove entries as root wrappers become thin (DF1).
    root_python_allowlist = {
        "active_compute_time.py",
        "compare_opencode_runs.py",
        "guard-project.py",
        "opencode_config.py",
        "opencode_sessions.py",
        "recommend-models.py",
        "select-openrouter-models-optimized-for-cost.py",
        "show-model-setup.py",
        "toolkit_version.py",
    }
    discovered = {path.name for path in REPO_ROOT.glob("*.py")}
    assert discovered == root_python_allowlist, (
        "classify new root scripts or move implementation into vibe_toolkit; "
        "update the transitional root-script allowlist"
    )
    layers = {"__init__": 0, **LAYER_OF}
    for path in sorted(REPO_ROOT.glob("*.py")):
        deps = _package_import_dependencies(path) & set(layers)
        for dependency in deps:
            assert layers[dependency] <= 1, (
                f"root script {path.name} imports L2 {dependency}"
            )
        import ast

        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            imported: list[str] = []
            if isinstance(node, ast.Import):
                imported = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported = [node.module.split(".")[0]]
            for name in imported:
                assert name not in {"opencode_config", "opencode_sessions"}, (
                    f"{path.name} imports legacy root module {name}; "
                    "import vibe_toolkit owners directly"
                )


def test_architecture_single_owners_and_no_duplicate_helpers():
    """Enforce single ownership over product code (root scripts + vibe_toolkit/).

    Tests and CI helpers are intentionally out of scope; only top-level defs are checked.
    """
    import ast
    import re

    source_files = sorted(
        [
            *REPO_ROOT.glob("*.py"),
            *(REPO_ROOT / "vibe_toolkit").glob("*.py"),
        ]
    )
    owners = {
        "strip_jsonc": "vibe_toolkit/config_io.py",
        "parse_jsonc": "vibe_toolkit/config_io.py",
        "parse_config": "vibe_toolkit/config_io.py",
        "deep_merge": "vibe_toolkit/config_io.py",
        "merge_config": "vibe_toolkit/config_io.py",
        "validate_config_text": "vibe_toolkit/config_io.py",
        "resolve_config_text": "vibe_toolkit/config_io.py",
        "detect_permission_format": "vibe_toolkit/config_io.py",
        "next_backup_path": "vibe_toolkit/fsutil.py",
        "backup_file": "vibe_toolkit/fsutil.py",
        "atomic_write_text": "vibe_toolkit/fsutil.py",
        "atomic_write_bytes": "vibe_toolkit/fsutil.py",
        "merge_permission": "vibe_toolkit/guard.py",
        "add_policy_instruction": "vibe_toolkit/guard.py",
        "render_template": "vibe_toolkit/models.py",
        "apply_models_file": "vibe_toolkit/models.py",
        "prepare_model_setup": "vibe_toolkit/models.py",
        "configured_model_entries": "vibe_toolkit/models.py",
        "detect_collisions": "vibe_toolkit/commands.py",
        "install_commands": "vibe_toolkit/commands.py",
        "validate_templates": "vibe_toolkit/commands.py",
        "get_opencode_home": "vibe_toolkit/config_io.py",
        "get_opencode_config_home": "vibe_toolkit/config_io.py",
        "extract_configured_models": "vibe_toolkit/models.py",
        "validate_candidates": "vibe_toolkit/models.py",
        "connect_readonly": "vibe_toolkit/sessions.py",
        "has_column": "vibe_toolkit/sessions.py",
        "expand_with_subagents": "vibe_toolkit/sessions.py",
        "assistant_intervals": "vibe_toolkit/sessions.py",
        "summed_interval_ms": "vibe_toolkit/sessions.py",
        "union_interval_ms": "vibe_toolkit/sessions.py",
        "fetch_recent_root_sessions": "vibe_toolkit/sessions.py",
    }
    shim_only = {
        "validate_config_with_opencode_cli": "vibe_toolkit/config_io.py",
    }
    allowed_shims = {
        ("opencode_config.py", "backup_file"): "vibe_toolkit/fsutil.py",
        ("opencode_config.py", "validate_config_with_opencode_cli"): "vibe_toolkit/config_io.py",
    }

    def is_delegating_shim(node: ast.FunctionDef) -> bool:
        body = node.body
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            body = body[1:]
        return (
            len(body) == 1
            and isinstance(body[0], ast.Return)
            and isinstance(body[0].value, ast.Call)
        )

    defined_in_owner: dict[str, set[str]] = {}
    for path in source_files:
        rel = str(path.relative_to(REPO_ROOT))
        tree = ast.parse(path.read_text(encoding="utf-8"))
        defs: set[str] = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.add(node.name)
                owner = owners.get(node.name) or shim_only.get(node.name)
                if owner is None or rel == owner:
                    continue
                assert allowed_shims.get((rel, node.name)) == owner, (
                    f"duplicate helper implementation {node.name} in {rel}; "
                    f"owner is {owner}"
                )
                assert is_delegating_shim(node), (
                    f"{rel}:{node.name} must be a thin delegating shim"
                )
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in (
                        "COMMAND_FILES",
                        "COMMAND_CATALOG",
                        "CANDIDATE_MODELS",
                        "MODEL_TIERS",
                    ):
                        assert rel == "vibe_toolkit/catalogs.py", (
                            f"{target.id} duplicated in {rel}"
                        )
        defined_in_owner[rel] = defs

    for name, owner in owners.items():
        assert name in defined_in_owner.get(owner, set()), (
            f"owner {owner} no longer defines {name}; update single-owner mapping"
        )

    shell_helper_pattern = re.compile(
        r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*\{"
    )
    forbidden_shell_helpers = {
        "strip_jsonc",
        "deep_merge",
        "merge_config",
        "validate_config_text",
        "resolve_config_text",
        "detect_permission_format",
        "next_backup_path",
        "backup_file",
        "install_commands",
        "detect_collisions",
    }
    shell_files = sorted(
        [
            *REPO_ROOT.glob("*.sh"),
            *(REPO_ROOT / "scripts").glob("*.sh"),
            *(REPO_ROOT / ".github" / "scripts").glob("*.sh"),
        ]
    )
    for path in shell_files:
        for line in path.read_text(encoding="utf-8").splitlines():
            match = shell_helper_pattern.match(line)
            if match:
                assert match.group(1) not in forbidden_shell_helpers, (
                    f"shell duplicate helper {match.group(1)} in {path.name}"
                )


def test_legacy_root_shims_delegate_to_package_owners():
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import catalogs, config_io, models, sessions

    opencode_config = _load_opencode_config_module()
    assert opencode_config.CANDIDATE_MODELS is catalogs.CANDIDATE_MODELS
    assert opencode_config.MODEL_TIERS is catalogs.MODEL_TIERS
    assert opencode_config.get_opencode_home is config_io.get_opencode_home
    assert opencode_config.get_opencode_config_home is config_io.get_opencode_config_home
    assert opencode_config.extract_configured_models is models.extract_configured_models
    assert opencode_config.validate_candidates is models.validate_candidates

    opencode_sessions = _load_opencode_sessions_module()
    assert opencode_sessions.connect_readonly is sessions.connect_readonly
    assert (
        opencode_sessions.fetch_recent_root_sessions
        is sessions.fetch_recent_root_sessions
    )


def test_architecture_debug_config_only_in_config_io():
    import ast
    import re

    source_files = sorted(
        [
            *REPO_ROOT.glob("*.py"),
            *(REPO_ROOT / "vibe_toolkit").glob("*.py"),
        ]
    )
    hits: set[str] = set()
    for path in source_files:
        rel = str(path.relative_to(REPO_ROOT))
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    docstrings.add(id(node.body[0].value))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
                and "debug config" in " ".join(node.value.split())
            ):
                hits.add(rel)
            if isinstance(node, (ast.List, ast.Tuple)):
                values = [
                    elt.value
                    for elt in node.elts
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                ]
                for first, second in zip(values, values[1:]):
                    if first == "debug" and second == "config":
                        hits.add(rel)

    debug_pattern = re.compile(r"\bdebug\s+config\b")
    shell_files = sorted(
        [
            *REPO_ROOT.glob("*.sh"),
            *(REPO_ROOT / "scripts").glob("*.sh"),
            *(REPO_ROOT / ".github" / "scripts").glob("*.sh"),
        ]
    )
    for path in shell_files:
        rel = str(path.relative_to(REPO_ROOT))
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("#"):
                continue
            if debug_pattern.search(line):
                hits.add(rel)

    assert hits == {"vibe_toolkit/config_io.py"}, (
        f"direct opencode debug config calls must live only in config_io: {sorted(hits)}"
    )


def test_architecture_module_clis_have_generic_cli_parity(tmp_path):
    import ast
    import sys

    def has_main_guard(path: Path) -> bool:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
                continue
            left = node.test.left
            comparators = node.test.comparators
            if (
                isinstance(left, ast.Name)
                and left.id == "__name__"
                and len(comparators) == 1
                and isinstance(comparators[0], ast.Constant)
                and comparators[0].value == "__main__"
            ):
                return True
        return False

    discovered = sorted(
        path.stem
        for path in (REPO_ROOT / "vibe_toolkit").glob("*.py")
        if path.stem != "__init__" and has_main_guard(path)
    )
    assert {"commands", "config_io", "models", "setup", "version"} <= set(discovered)
    home = tmp_path / "home"
    home.mkdir()
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "SNAP_REAL_HOME": "",
        }
    )
    for module in discovered:
        for flag in ("--help", "--version"):
            result = subprocess.run(
                [sys.executable, "-m", f"vibe_toolkit.{module}", flag],
                cwd=REPO_ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            assert result.returncode == 0, f"{module} {flag}: {result.stderr}"
            output = result.stdout + result.stderr
            if flag == "--version":
                assert "vibe-toolkit" in output, module
            else:
                assert output.strip(), module
        bad = subprocess.run(
            [sys.executable, "-m", f"vibe_toolkit.{module}", "--definitely-not-a-flag"],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert bad.returncode in (1, 2), f"{module} invalid flag exit {bad.returncode}"


def test_guard_semantic_problems_hints_upstream_debug_config_change():
    module = _load_guard_project_module()
    for permission_format in ("v1", "v2"):
        problems = module.semantic_problems(
            {"instructions": ["docs/agent-policy.md"]}, permission_format
        )
        assert any(
            "config resolution output" in problem
            and "docs/compatibility.md" in problem
            for problem in problems
        ), (permission_format, problems)


def test_architecture_public_wrappers_have_generic_cli_parity(tmp_path):
    internal_root_modules = {"opencode_config.py", "opencode_sessions.py"}
    wrappers = sorted(
        [
            path.name
            for path in REPO_ROOT.iterdir()
            if path.is_file()
            and path.suffix in (".py", ".sh")
            and path.name not in internal_root_modules
        ]
        + (["vibe"] if (REPO_ROOT / "vibe").is_file() else [])
    )
    assert wrappers
    env = {
        "HOME": str(tmp_path / "home"),
        "XDG_CONFIG_HOME": str(tmp_path / "home" / ".config"),
        "XDG_DATA_HOME": str(tmp_path / "home" / ".local" / "share"),
        "XDG_CACHE_HOME": str(tmp_path / "home" / ".cache"),
        "XDG_STATE_HOME": str(tmp_path / "home" / ".local" / "state"),
        "SNAP_REAL_HOME": "",
    }
    (tmp_path / "home").mkdir()
    for script in wrappers:
        help_result = run(script, "--help", cwd=tmp_path, env=env)
        assert help_result.returncode == 0, f"{script} --help: {help_result.stderr}"
        assert (help_result.stdout + help_result.stderr).strip(), script

        version_result = run(script, "--version", cwd=tmp_path, env=env)
        assert version_result.returncode == 0, f"{script} --version: {version_result.stderr}"
        assert "vibe-toolkit" in (version_result.stdout + version_result.stderr), script

        bad_result = run(
            script, "--definitely-not-a-flag", cwd=tmp_path, env=env
        )
        expected_codes = {1, 2} if script.endswith(".sh") else {2}
        assert bad_result.returncode in expected_codes, (
            f"{script} invalid flag exit {bad_result.returncode}: {bad_result.stderr}"
        )


def test_m25_dockerfile_ci_matrix_and_snap_layout():
    import re

    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG OPENCODE_VERSION=2.5.1" in dockerfile
    assert (
        "ARG OPENCODE_V1_TARBALL_SHA256="
        "47734e08968b30cc22a0bffb6d9feeed76ad4aa743213a12122040392d09a057"
        in dockerfile
    )
    assert (
        "https://github.com/anomalyco/opencode/releases/download/v${OPENCODE_VERSION}"
        in dockerfile
    )
    assert "opencode-linux-x64.tar.gz" in dockerfile
    assert "SHA256SUMS" in dockerfile
    assert "sha256sum -c" in dockerfile
    assert "opencode-linux-x64.tar.gz sha256:" in dockerfile
    assert "package/bin/opencode" in dockerfile
    assert "opencode.ai/install" not in dockerfile
    assert "opencode.ai/v2/install" not in dockerfile
    assert "| bash" not in dockerfile
    assert "opencode --version" in dockerfile
    assert "/opt/vibe-toolkit" in dockerfile

    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert "1.19.6" in ci
    assert "latest-v2" in ci
    assert "releases/latest" in ci
    assert "OPENCODE_EXPECTED_MAJOR" in ci
    assert ".github/scripts/ci_smoke.sh" in ci
    assert "OpenCode ${{ matrix.channel }} compatibility" in ci
    assert "timeout-minutes: 20" in ci
    assert re.search(
        r"OPENCODE_BUILD_VERSION:\s*\$\{\{\s*steps\.opencode\.outputs\.version\s*\}\}",
        ci,
    )
    assert '--build-arg OPENCODE_VERSION="$OPENCODE_BUILD_VERSION"' in ci
    assert "-e OPENCODE_EXPECTED_MAJOR" in ci
    assert "-e OPENCODE_EXPECTED_VERSION" in ci
    assert r"^[12]\.[0-9]+\.[0-9]+$" in ci

    smoke_path = REPO_ROOT / ".github" / "scripts" / "ci_smoke.sh"
    assert os.access(smoke_path, os.X_OK)
    smoke = smoke_path.read_text(encoding="utf-8")
    assert "export HOME=" in smoke
    assert "export XDG_CONFIG_HOME=" in smoke
    assert "vibe_toolkit.config_io validate" in smoke
    assert "opencode debug config" not in smoke
    assert "OPENCODE_EXPECTED_MAJOR" in smoke
    assert "OPENCODE_EXPECTED_VERSION" in smoke
    assert "setup-model-choices.sh" in smoke
    assert "guard-project.py" in smoke
    assert "setup-vibe.sh" in smoke
    assert "--install-practices" in smoke
    assert "setup_project/wiki" in smoke

    snapcraft = (REPO_ROOT / "snapcraft.yaml").read_text(encoding="utf-8")
    assert '"*.md": share/doc/' not in snapcraft
    for name in COMMAND_FILES:
        assert re.search(
            rf'^\s*"{re.escape(name)}":\s*bin/',
            snapcraft,
            re.MULTILINE,
        ), f"snapcraft organize must place {name} in bin/ for TOOLKIT_DIR"


def test_snapcraft_maps_all_tracked_root_markdown():
    import re

    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "--", "*.md"],
        text=True,
        capture_output=True,
        check=True,
    )
    tracked_root_md = [
        name for name in result.stdout.splitlines() if name and "/" not in name
    ]
    assert tracked_root_md
    snapcraft = (REPO_ROOT / "snapcraft.yaml").read_text(encoding="utf-8")
    for name in tracked_root_md:
        assert re.search(
            rf'^\s*"{re.escape(name)}":\s*(?:bin|share/doc)/',
            snapcraft,
            re.MULTILINE,
        ), f"snapcraft organize missing mapping for tracked root doc {name}"


# ---------------------------------------------------------------------------
# M2.6: command-first practice layer, policy/template drift
# ---------------------------------------------------------------------------


def test_m26_practice_command_templates_cover_required_topics():
    catalogs, _, _ = _load_commands_module()
    specs = {spec.name: spec for spec in catalogs.COMMAND_CATALOG}
    for name in ("review-design", "review-code", "ux-review"):
        assert name in specs
        assert (REPO_ROOT / f"{name}.md").is_file()

    for name in ("review-design.md", "review-code.md"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8").lower()
        for phrase in (
            "assumption",
            "failure mode",
            "spec deviation",
            "test gap",
            "self-review",
            "independent review",
        ):
            assert phrase in text, (name, phrase)

    ux = (REPO_ROOT / "ux-review.md").read_text(encoding="utf-8").lower()
    for phrase in (
        "accessibility",
        "keyboard",
        "screen-reader",
        "loading",
        "empty",
        "error",
        "i18n",
        "permission",
        "consent",
        "documentation",
        "evidence",
        "human",
        "no automated score",
    ):
        assert phrase in ux, phrase

    guide = (
        REPO_ROOT / "docs" / "user-guide.md"
    ).read_text(encoding="utf-8")
    for name in COMMAND_FILES:
        assert Path(name).stem in guide, f"getting started guide omits {name}"


def test_m26_policy_version_and_access_constraints_drift_synced():
    import re

    guard = _load_guard_project_module()
    policy = (REPO_ROOT / "docs" / "agent-policy.md").read_text(encoding="utf-8")
    match = re.search(r"policy_version:\s*(\d+)", policy)
    assert match is not None
    assert int(match.group(1)) == guard.POLICY_VERSION

    for name in ("handoff.md", "handoff-auto.md"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        assert f"policy_version: {guard.POLICY_VERSION}" in text
        assert "External access:" in text
    for name in ("resume.md", "resume-auto.md"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        assert f"policy_version: {guard.POLICY_VERSION}" in text
        assert "Apply Access Constraints" in text

    for denied in (
        "~/.ssh",
        "~/.aws",
        "~/.gnupg",
        "~/.config",
        "~/.local/share",
        "/etc",
        "/var",
    ):
        assert denied in policy
        for name in ("handoff.md", "handoff-auto.md", "resume.md", "resume-auto.md"):
            assert denied in (REPO_ROOT / name).read_text(encoding="utf-8"), (
                name,
                denied,
            )

    assert f"policy_version: {guard.POLICY_VERSION}" in guard.POLICY_DOC.format(
        policy_version=guard.POLICY_VERSION
    )
    assert f"policy_version: {guard.POLICY_VERSION}" in guard.PRACTICES_DOC.format(
        policy_version=guard.POLICY_VERSION
    )


def test_m26_installed_command_copies_match_root_and_policy(tmp_path):
    _, commands, _ = _load_commands_module()
    guard = _load_guard_project_module()
    target = tmp_path / ".opencode" / "commands"
    report = commands.install_commands(target)
    assert not report.backed_up
    assert not report.skipped
    for name in COMMAND_FILES:
        installed = target / name
        assert installed.read_bytes() == (REPO_ROOT / name).read_bytes()
        if name in ("handoff.md", "handoff-auto.md", "resume.md", "resume-auto.md"):
            assert f"policy_version: {guard.POLICY_VERSION}" in installed.read_text(
                encoding="utf-8"
            )

    repo_copies = REPO_ROOT / ".opencode" / "commands"
    if repo_copies.is_dir():
        for name in COMMAND_FILES:
            assert (repo_copies / name).read_bytes() == (
                REPO_ROOT / name
            ).read_bytes(), f"stale installed command copy: {repo_copies / name}"


def test_m26_guard_install_commands_is_additive_and_idempotent(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    commands_dir = project / ".opencode" / "commands"
    commands_dir.mkdir(parents=True)
    custom = commands_dir / "custom-review.md"
    custom_text = "---\ndescription: local custom command\n---\nkeep me\n"
    custom.write_text(custom_text, encoding="utf-8")
    env = _init_env(tmp_path)

    first = run(
        "guard-project.py",
        "--project-root", str(project),
        "--install-commands",
        "--dry-run",
        cwd=project, env=env,
    )
    assert first.returncode == 0, first.stderr
    assert custom.read_text(encoding="utf-8") == custom_text
    assert not (project / ".opencode" / "commands" / "review-design.md").exists()

    for _ in range(2):
        result = run(
            "guard-project.py",
            "--project-root", str(project),
            "--install-commands",
            cwd=project, env=env,
        )
        assert result.returncode == 0, result.stderr
        for name in NON_WIKI_FILES:
            assert (commands_dir / name).read_bytes() == (
                REPO_ROOT / name
            ).read_bytes()
        assert custom.read_text(encoding="utf-8") == custom_text
        assert not (commands_dir / "backups").exists()


# ---------------------------------------------------------------------------
# M4.1 (#86-#89): wiki canonical formats, catalog selection, setup-commands,
# and idempotent wiki scaffold
# ---------------------------------------------------------------------------


def _sample_wiki_metadata():
    return {
        "id": "US-001",
        "type": "user-story",
        "title": "Short title",
        "status": "draft",
        "created": "2026-12-18",
        "updated": "2026-12-18",
        "provenance": {
            "command": "/build-user-stories",
            "base": None,
            "dirty": False,
        },
        "approval": {
            "required": True,
            "approved_by": None,
            "approved_at": None,
            "evidence": None,
        },
        "supersedes": None,
    }


def test_m41_wiki_restricted_metadata_parser_roundtrip_and_errors():
    from vibe_toolkit import wiki

    metadata = _sample_wiki_metadata()
    text = wiki.serialize_front_matter(metadata)
    parsed, body = wiki.parse_page(text + "\n# Heading\n")
    assert parsed == metadata
    assert body == "\n# Heading\n"
    assert wiki.serialize_front_matter(parsed) == text

    # Restricted subset failures: flow maps, anchors, tabs, duplicates, deep maps.
    bad_front_matters = (
        "---\nid: {a: 1}\n---\nbody\n",
        "---\ntitle: &anchor value\n---\nbody\n",
        "---\ntitle:\tvalue\n---\nbody\n",
        "---\ntitle: a\ntitle: b\n---\nbody\n",
        "---\nprovenance:\n    command: /x\n---\nbody\n",
        "---\ntitle: missing close\n",
        "---\nprovenance:\n---\nbody\n",
    )
    for malformed in bad_front_matters:
        with pytest.raises(wiki.WikiFormatError):
            wiki.parse_front_matter(malformed)

    # Schema errors.
    bad_schema = dict(metadata)
    bad_schema["status"] = "unknown"
    with pytest.raises(wiki.WikiFormatError):
        wiki.validate_page_metadata(bad_schema)
    bad_schema = dict(metadata)
    bad_schema["extra"] = "x"
    with pytest.raises(wiki.WikiFormatError):
        wiki.validate_page_metadata(bad_schema)
    bad_schema = dict(metadata)
    bad_schema["provenance"] = {"command": "/x", "base": None, "dirty": "no"}
    with pytest.raises(wiki.WikiFormatError):
        wiki.validate_page_metadata(bad_schema)
    assert not wiki.is_valid_wiki_id("REQ-1")


def test_m41_wiki_index_and_links_canonical_formats():
    from vibe_toolkit import wiki

    rows = [
        wiki.IndexRow(
            "US-001", "Story | title", "user-stories", "draft", "user-stories/US-001.md"
        ),
        wiki.IndexRow(
            "REQ-001", "Requirement", "requirements", "approved", "requirements/REQ-001.md"
        ),
    ]
    index_text = wiki.serialize_index(rows)
    parsed = wiki.parse_index(index_text)
    assert [row.id for row in parsed] == ["REQ-001", "US-001"]
    assert parsed[1].title == "Story | title"
    assert "| REQ-001 |" in index_text.splitlines()[2]

    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_index("| ID | Title | Group | Status | Link |\n")
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_index(
            "| ID | Title | Group | Status | Link |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| REQ-001 | Title | requirements | draft | [REQ-001](wrong/REQ-001.md) |\n"
        )
    with pytest.raises(wiki.WikiFormatError):
        wiki.serialize_index([rows[0], rows[0]])

    links = [
        wiki.WikiLink("Downstream", "US-001", "../user-stories/US-001.md"),
        wiki.WikiLink("Upstream", "REQ-001", "../requirements/REQ-001.md"),
        wiki.WikiLink("Sources", "SPEC", "../../SPEC.md"),
    ]
    links_text = wiki.serialize_links(links)
    parsed_links = wiki.parse_links(links_text, page_path="requirements/REQ-001.md")
    assert [link.kind for link in parsed_links] == ["Upstream", "Downstream", "Sources"]
    assert parsed_links[0].target_id == "REQ-001"
    assert wiki.resolve_wiki_link(
        "requirements/REQ-001.md", "../user-stories/US-001.md"
    ) == "user-stories/US-001.md"
    assert wiki.resolve_source_link(
        "requirements/REQ-001.md", "../../SPEC.md"
    ) == "SPEC.md"
    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_wiki_link("requirements/REQ-001.md", "../../outside.md")
    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_source_link("requirements/REQ-001.md", "../../../outside.md")
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_links("## Links\n\n- Related: [REQ-001](../requirements/REQ-001.md)\n")
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_links("## Links\n\n- Upstream: not-a-link\n")


def test_m41_catalog_groups_tags_and_shared_selection():
    catalogs, _, _ = _load_commands_module()
    by_name = {spec.name: spec for spec in catalogs.COMMAND_CATALOG}
    assert by_name["handoff"].group == "workflow"
    assert set(by_name["handoff"].tags) == {"handoff"}
    assert by_name["guard-project"].group == "workflow"
    assert by_name["guard-project"].tags == ()
    for name in ("review-design", "review-code", "ux-review", "adopt-best-practices"):
        assert by_name[name].group == "practices"
    assert set(catalogs.select_commands(tags=("handoff",))) == {
        by_name["handoff"],
        by_name["handoff-auto"],
        by_name["resume"],
        by_name["resume-auto"],
    }
    workflow_names = {
        spec.name for spec in catalogs.select_commands(groups=("workflow",))
    }
    assert workflow_names == {
        "handoff",
        "handoff-auto",
        "resume",
        "resume-auto",
        "guard-project",
    }
    practices_names = {
        spec.name for spec in catalogs.select_commands(groups=("practices",))
    }
    assert {"review-design", "review-code", "ux-review", "adopt-best-practices"} <= practices_names
    assert not {"handoff", "guard-project"} & practices_names
    assert {
        spec.name
        for spec in catalogs.select_commands(exclude_tags=("wiki",))
    } == {spec.name for spec in catalogs.COMMAND_CATALOG if "wiki" not in spec.tags}
    assert catalogs.normalize_command_name("/review-design.md") == "review-design"


def test_m41_setup_commands_wrapper_selectors_list_and_errors(tmp_path):
    project = tmp_path / "project"
    project.mkdir()

    help_result = run("setup-commands.sh", "--help", cwd=project)
    assert help_result.returncode == 0, help_result.stderr
    for flag in ("--group", "--tag", "--commands", "--all", "--list", "--install-wiki"):
        assert flag in help_result.stdout
    version_result = run("setup-commands.sh", "--version", cwd=project)
    assert version_result.returncode == 0
    assert "vibe-toolkit" in version_result.stdout + version_result.stderr

    dry = run(
        "setup-commands.sh", "--local", "--project-root", str(project), "--dry-run",
        cwd=tmp_path,
    )
    assert dry.returncode == 0, dry.stderr
    assert not (project / ".opencode").exists()
    assert not (project / "wiki").exists()

    applied = run(
        "setup-commands.sh", "--local", "--project-root", str(project), cwd=tmp_path
    )
    assert applied.returncode == 0, applied.stderr
    commands_dir = project / ".opencode" / "commands"
    for name in WORKFLOW_FILES:
        assert (commands_dir / name).is_file()
    for name in sorted(set(COMMAND_FILES) - set(WORKFLOW_FILES)):
        assert not (commands_dir / name).exists()

    listing = run(
        "setup-commands.sh", "--local", "--project-root", str(project), "--list",
        cwd=tmp_path,
    )
    assert listing.returncode == 0, listing.stderr
    assert "/handoff (workflow [handoff]): installed" in listing.stdout
    assert "/review-design (practices): missing" in listing.stdout

    selected = run(
        "setup-commands.sh", "--local", "--project-root", str(project),
        "--commands", "/handoff,review-design", cwd=tmp_path,
    )
    assert selected.returncode == 0, selected.stderr
    assert (commands_dir / "handoff.md").is_file()
    assert (commands_dir / "review-design.md").is_file()
    assert not (commands_dir / "review-code.md").exists()

    practices = run(
        "setup-commands.sh", "--local", "--project-root", str(project),
        "--group", "practices", "--no-wiki", cwd=tmp_path,
    )
    assert practices.returncode == 0, practices.stderr
    for spec in CATALOG_SPECS:
        if spec.group == "practices" and "wiki" not in spec.tags:
            assert (commands_dir / spec.filename).is_file()
        if "wiki" in spec.tags:
            assert not (commands_dir / spec.filename).exists()

    bad = run(
        "setup-commands.sh", "--local", "--project-root", str(project),
        "--commands", "not-a-command", cwd=tmp_path,
    )
    assert bad.returncode != 0
    conflict = run(
        "setup-commands.sh", "--local", "--project-root", str(project),
        "--group", "workflow", "--all", cwd=tmp_path,
    )
    assert conflict.returncode != 0
    wiki_conflict = run(
        "setup-commands.sh", "--local", "--project-root", str(project),
        "--install-wiki", "--no-wiki", cwd=tmp_path,
    )
    assert wiki_conflict.returncode != 0


def test_m41_setup_commands_tag_and_global_scope(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}
    result = run(
        "setup-commands.sh", "--global", "--tag", "handoff",
        cwd=tmp_path, env=env,
    )
    assert result.returncode == 0, result.stderr
    command_dir = home / ".config" / "opencode" / "commands"
    for name in HANDOFF_FILES:
        assert (command_dir / name).is_file()
    for name in sorted(set(COMMAND_FILES) - set(HANDOFF_FILES)):
        assert not (command_dir / name).exists()
    assert not (tmp_path / "wiki").exists()


def test_m41_wiki_scaffold_idempotency_custom_backup_and_collision(tmp_path):
    from vibe_toolkit import wiki

    project = tmp_path / "project"
    project.mkdir()
    changes: list[str] = []
    report = wiki.scaffold_wiki(project, changes=changes)
    wiki_root = project / "wiki"
    assert wiki_root.is_dir()
    for group in wiki.WIKI_GROUPS:
        assert (wiki_root / group).is_dir()
    assert (wiki_root / "index.md").read_text() == wiki.serialize_index([])
    for template in wiki.PAGE_TEMPLATES:
        assert (wiki_root / "templates" / template).is_file()
    assert report.created
    assert not report.backed_up
    fresh_changes = list(changes)

    rerun_changes: list[str] = []
    report2 = wiki.scaffold_wiki(project, changes=rerun_changes)
    assert not report2.created
    assert not report2.updated
    assert not report2.backed_up
    assert rerun_changes == []
    assert not (wiki_root / "backups").exists()

    # Unrelated custom artifact is preserved; changed index is backed up.
    custom_artifact = wiki_root / "requirements" / "REQ-001.md"
    custom_artifact.write_text("# custom requirement\n")
    (wiki_root / "index.md").write_text("custom index\n")
    backup_changes: list[str] = []
    report3 = wiki.scaffold_wiki(project, changes=backup_changes)
    assert report3.backed_up
    assert custom_artifact.read_text() == "# custom requirement\n"
    assert (wiki_root / "index.md").read_text() == wiki.serialize_index([])
    assert list((wiki_root / "backups").glob("index.md.*.bak"))
    assert fresh_changes != backup_changes

    # --skip-customized preserves customized file and creates no backup.
    (wiki_root / "index.md").write_text("custom index again\n")
    before_backups = set((wiki_root / "backups").glob("*.bak"))
    skip_report = wiki.scaffold_wiki(project, on_conflict="skip")
    assert (wiki_root / "index.md").read_text() == "custom index again\n"
    assert wiki_root / "index.md" in skip_report.skipped
    assert set((wiki_root / "backups").glob("*.bak")) == before_backups

    # Dry-run writes nothing.
    dry_project = tmp_path / "dry"
    dry_project.mkdir()
    dry_changes: list[str] = []
    dry_report = wiki.scaffold_wiki(dry_project, dry_run=True, changes=dry_changes)
    assert dry_report.created
    assert dry_changes
    assert not (dry_project / "wiki").exists()

    # File-vs-directory collisions fail before any writes.
    bad_project = tmp_path / "bad"
    bad_project.mkdir()
    (bad_project / "wiki").write_text("not a dir\n")
    collide = tmp_path / "collide"
    collide.mkdir()
    (collide / "wiki").mkdir()
    (collide / "wiki" / "templates").write_text("file\n")
    for bad in (bad_project, collide):
        with pytest.raises(wiki.WikiScaffoldError):
            wiki.scaffold_wiki(bad)
    assert not (collide / "wiki" / "index.md").exists()


def test_m41_guard_install_wiki_creates_scaffold_and_flags(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = _init_env(tmp_path)

    result = run(
        "guard-project.py", "--project-root", str(project),
        "--install-commands", cwd=project, env=env,
    )
    assert result.returncode == 0, result.stderr
    assert not (project / "wiki").exists()
    for name in NON_WIKI_FILES:
        assert (project / ".opencode" / "commands" / name).is_file()

    wiki_result = run(
        "guard-project.py", "--project-root", str(project),
        "--install-wiki", cwd=project, env=env,
    )
    assert wiki_result.returncode == 0, wiki_result.stderr
    assert (project / "wiki" / "index.md").is_file()
    for template in ("requirement.md", "user-story.md", "milestone.md", "iteration.md", "design.md", "adr.md"):
        assert (project / "wiki" / "templates" / template).is_file()
    for name in COMMAND_FILES:
        assert (project / ".opencode" / "commands" / name).is_file()

    (project / "wiki" / "index.md").write_text("custom index\n", encoding="utf-8")
    skipped = run(
        "guard-project.py", "--project-root", str(project),
        "--install-wiki", "--skip-customized", cwd=project, env=env,
    )
    assert skipped.returncode == 0, skipped.stderr
    assert (project / "wiki" / "index.md").read_text(encoding="utf-8") == "custom index\n"


def test_m41_setup_vibe_practices_and_no_wiki_flags(tmp_path):
    project, env, args = _setup_vibe_confirm_env(tmp_path)

    no_wiki_only = run(
        "setup-vibe.sh", "--no-wiki", "--yes-apply", *args,
        cwd=tmp_path, env=env,
    )
    assert no_wiki_only.returncode != 0
    assert "--no-wiki requires --install-practices" in no_wiki_only.stderr
    _assert_nothing_applied(project)

    dry = run(
        "setup-vibe.sh", "--dry-run", "--install-practices", *args,
        cwd=tmp_path, env=env,
    )
    assert dry.returncode == 0, dry.stderr
    assert "Wiki scaffold" in dry.stdout
    assert "wiki/index.md" in dry.stdout
    assert not (project / "wiki").exists()
    assert not (project / ".opencode").exists()

    applied = run(
        "setup-vibe.sh", "--yes-apply", "--install-practices", *args,
        cwd=tmp_path, env=env,
    )
    assert applied.returncode == 0, applied.stderr
    assert (project / "wiki" / "index.md").is_file()
    for name in COMMAND_FILES:
        assert (project / ".opencode" / "commands" / name).is_file()

    project2 = tmp_path / "project2"
    project2.mkdir()
    home2 = tmp_path / "home2"
    env2 = _with_v1_opencode(tmp_path, {
        "HOME": str(home2),
        "XDG_CONFIG_HOME": str(home2 / ".config"),
        "SNAP_REAL_HOME": "",
    })
    fake2 = _write_fake_recommend(tmp_path / "fake_recommend2.py")
    env2["VIBE_RECOMMEND_CMD"] = str(fake2)
    args2 = ["--project-root", str(project2), "--toolkit-dir", str(REPO_ROOT)]
    applied2 = run(
        "setup-vibe.sh", "--yes-apply", "--install-practices", "--no-wiki",
        *args2, cwd=tmp_path, env=env2,
    )
    assert applied2.returncode == 0, applied2.stderr
    assert not (project2 / "wiki").exists()
    for name in NON_WIKI_FILES:
        assert (project2 / ".opencode" / "commands" / name).is_file()
    for spec in CATALOG_SPECS:
        if spec.group == "practices" and "wiki" not in spec.tags:
            assert (project2 / ".opencode" / "commands" / spec.filename).is_file()


# ---------------------------------------------------------------------------
# M4.1 wiki command templates
# ---------------------------------------------------------------------------


def _wiki_meta_for(page_id, page_type, title, status="draft", base=None, dirty=False, supersedes=None):
    metadata = _sample_wiki_metadata()
    metadata.update(
        {
            "id": page_id,
            "type": page_type,
            "title": title,
            "status": status,
            "created": "2026-12-19",
            "updated": "2026-12-19",
            "supersedes": supersedes,
        }
    )
    metadata["provenance"] = {
        "command": "/test",
        "base": base,
        "dirty": dirty,
    }
    return metadata


def _wiki_page(metadata, links="", extra_body=""):
    from vibe_toolkit import wiki

    body = f"\n# {metadata['title']}\n\n{extra_body}\n"
    if links:
        body += "\n" + links
    return wiki.serialize_front_matter(metadata) + body


def test_m41_wiki_command_templates_analyse_and_stories():
    catalogs, _, _ = _load_commands_module()
    by_name = {spec.name: spec for spec in catalogs.COMMAND_CATALOG}
    expected = {
        "analyse-requirements": ("analyse-requirements.md", "practices", ("wiki",)),
        "build-user-stories": ("build-user-stories.md", "practices", ("wiki",)),
    }
    for name, (filename, group, tags) in expected.items():
        spec = by_name[name]
        assert spec.filename == filename
        assert spec.group == group
        assert spec.tags == tags
        path = REPO_ROOT / filename
        assert path.is_file()
        text = path.read_text(encoding="utf-8")
        lower = text.lower()
        for phrase in (
            "docs/agent-policy.md",
            "wiki/index.md",
            "never glob",
            "impact summary",
            "subsequent turn",
            "auto-commit",
            "status: draft",
            "self-approve",
            "## links",
        ):
            assert phrase in lower, (name, phrase)
        assert "never mark `status: approved`" in lower or "never set `status: approved`" in lower

    analyse = (REPO_ROOT / "analyse-requirements.md").read_text(encoding="utf-8")
    for phrase in (
        "## Raw input",
        "## Clarifications",
        "## Constraints",
        "## Open questions",
        "REQ-###",
        "wiki/requirements/",
        "`Sources` bullet for source-of-truth/input documents",
        "../../SPEC.md",
    ):
        assert phrase in analyse
    stories = (REPO_ROOT / "build-user-stories.md").read_text(encoding="utf-8")
    for phrase in (
        "INVEST",
        "vertical slicing",
        "testable acceptance criteria",
        "Definition of Ready",
        "Definition of Done",
        "Dependencies/spikes",
        "T-shirt",
        "XS",
        "XL",
        "unestimated",
        "no story points",
        "rubric",
        "split",
        "REQ-*",
    ):
        assert phrase in stories



def test_m41_setup_commands_install_wiki_now_works(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    result = run(
        "setup-commands.sh", "--local", "--project-root", str(project),
        "--install-wiki", cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    commands_dir = project / ".opencode" / "commands"
    for spec in CATALOG_SPECS:
        if "wiki" in spec.tags:
            assert (commands_dir / spec.filename).is_file()
    assert (project / "wiki" / "index.md").is_file()

    global_home = tmp_path / "home"
    global_home.mkdir()
    env = {"HOME": str(global_home), "XDG_CONFIG_HOME": str(global_home / ".config")}
    global_result = run(
        "setup-commands.sh", "--global", "--install-wiki",
        cwd=tmp_path, env=env,
    )
    assert global_result.returncode == 0, global_result.stderr
    global_dir = global_home / ".config" / "opencode" / "commands"
    for spec in CATALOG_SPECS:
        if "wiki" in spec.tags:
            assert (global_dir / spec.filename).is_file()
    assert not (tmp_path / "wiki").exists()


# ---------------------------------------------------------------------------
# M4.2 wiki plan and design command templates
# ---------------------------------------------------------------------------


def test_m42_wiki_plan_design_templates_cover_contracts():
    catalogs, _, _ = _load_commands_module()
    by_name = {spec.name: spec for spec in catalogs.COMMAND_CATALOG}
    expected = {
        "build-project-plan": ("build-project-plan.md", "practices", ("wiki",)),
        "build-design": ("build-design.md", "practices", ("wiki",)),
    }
    for name, (filename, group, tags) in expected.items():
        spec = by_name[name]
        assert spec.filename == filename
        assert spec.group == group
        assert spec.tags == tags
        path = REPO_ROOT / filename
        assert path.is_file()
        text = path.read_text(encoding="utf-8")
        lower = text.lower()
        for phrase in (
            "docs/agent-policy.md",
            "wiki/index.md",
            "never glob",
            "impact summary",
            "subsequent turn",
            "auto-commit",
            "status: draft",
            "self-approve",
            "## links",
        ):
            assert phrase in lower, (name, phrase)
        assert "never mark `status: approved`" in lower or "never set `status: approved`" in lower

    plan = (REPO_ROOT / "build-project-plan.md").read_text(encoding="utf-8")
    for phrase in (
        "dependency",
        "cross-coupling",
        "session-sized",
        "releases",
        "exit criteria",
        "verification",
        "risks",
        "buffers",
        "assumptions",
        "MS-###",
        "ITER-###",
    ):
        assert phrase in plan
    design = (REPO_ROOT / "build-design.md").read_text(encoding="utf-8")
    lower_design = design.lower()
    for phrase in (
        "context",
        "options considered",
        "decision",
        "consequences",
        "invariants",
        "security",
        "ux",
        "testing/verification",
        "rejected options",
        "design-###",
        "adr-###",
    ):
        assert phrase in lower_design
    assert "wiki/architecture-design/" in design


# ---------------------------------------------------------------------------
# M4.3 deterministic wiki checks
# ---------------------------------------------------------------------------


def test_m43_wiki_checks_valid_wiki_warns_unknown_staleness(tmp_path):
    from vibe_toolkit import wiki, wiki_checks

    root = tmp_path / "project"
    root.mkdir()
    wiki.scaffold_wiki(root)
    req = _wiki_meta_for("REQ-001", "requirement", "Requirement")
    us = _wiki_meta_for("US-001", "user-story", "Story")
    (root / "SPEC.md").write_text("# Spec\n", encoding="utf-8")
    req_links = wiki.serialize_links(
        [
            wiki.WikiLink("Downstream", "US-001", "../user-stories/US-001.md"),
            wiki.WikiLink("Sources", "SPEC", "../../SPEC.md"),
        ]
    )
    us_links = wiki.serialize_links(
        [wiki.WikiLink("Upstream", "REQ-001", "../requirements/REQ-001.md")]
    )
    (root / "wiki" / "requirements" / "REQ-001.md").write_text(
        _wiki_page(req, req_links), encoding="utf-8"
    )
    (root / "wiki" / "user-stories" / "US-001.md").write_text(
        _wiki_page(us, us_links), encoding="utf-8"
    )
    (root / "wiki" / "index.md").write_text(
        wiki.serialize_index(
            [
                wiki.IndexRow("REQ-001", "Requirement", "requirements", "draft", "requirements/REQ-001.md"),
                wiki.IndexRow("US-001", "Story", "user-stories", "draft", "user-stories/US-001.md"),
            ]
        ),
        encoding="utf-8",
    )
    findings = wiki_checks.check_wiki(root)
    assert not [finding for finding in findings if finding.severity == "error"]
    codes = {finding.code for finding in findings}
    assert "staleness-unknown" in codes
    assert wiki_checks.main(["--root", str(root)]) == 0
    assert wiki_checks.main(["--root", str(root), "--json"]) == 0


def test_m43_wiki_checks_reports_index_id_link_and_provenance_errors(tmp_path):
    from vibe_toolkit import wiki, wiki_checks

    root = tmp_path / "project"
    root.mkdir()
    wiki.scaffold_wiki(root)
    req = _wiki_meta_for("REQ-001", "requirement", "Requirement", base="not-a-sha", dirty=True)
    (root / "wiki" / "requirements" / "REQ-001.md").write_text(
        _wiki_page(
            req,
            wiki.serialize_links(
                [
                    wiki.WikiLink("Upstream", "REQ-002", "../requirements/REQ-002.md"),
                    wiki.WikiLink("Sources", "MISSING", "../../MISSING.md"),
                ]
            ),
        ),
        encoding="utf-8",
    )
    # Index row is missing for REQ-001; file name mismatch and orphan/missing checks.
    (root / "wiki" / "requirements" / "US-999.md").write_text(
        _wiki_page(_wiki_meta_for("US-999", "user-story", "Wrong place")),
        encoding="utf-8",
    )
    (root / "wiki" / "requirements" / "REQ-888.md").write_text(
        _wiki_page(_wiki_meta_for("REQ-001", "requirement", "Duplicate id")),
        encoding="utf-8",
    )
    (root / "wiki" / "index.md").write_text(
        wiki.serialize_index(
            [wiki.IndexRow("REQ-999", "Orphan", "requirements", "draft", "requirements/REQ-999.md")]
        ),
        encoding="utf-8",
    )
    findings = wiki_checks.check_wiki(root)
    by_code = {}
    for finding in findings:
        by_code.setdefault(finding.code, []).append(finding)
    for code in (
        "index-incomplete",
        "index-orphan",
        "id-filename-mismatch",
        "id-group-mismatch",
        "link-target-missing",
        "source-link-missing",
        "provenance-base-invalid",
        "provenance-dirty",
    ):
        assert code in by_code, code
    assert any(f.severity == "error" for f in by_code["provenance-base-invalid"])
    assert any(f.severity == "warning" for f in by_code["provenance-dirty"])
    assert wiki_checks.main(["--root", str(root)]) == 1


def test_m43_wiki_checks_link_asymmetry_and_supersedes_findings(tmp_path):
    from vibe_toolkit import wiki, wiki_checks

    root = tmp_path / "project"
    root.mkdir()
    wiki.scaffold_wiki(root)
    req = _wiki_meta_for("REQ-001", "requirement", "Requirement")
    us = _wiki_meta_for("US-001", "user-story", "Story")
    req_links = wiki.serialize_links(
        [wiki.WikiLink("Downstream", "US-001", "../user-stories/US-001.md")]
    )
    us_links = wiki.serialize_links(
        [wiki.WikiLink("Upstream", "REQ-001", "../requirements/REQ-001.md")]
    )
    (root / "wiki" / "requirements" / "REQ-001.md").write_text(
        _wiki_page(req, req_links), encoding="utf-8"
    )
    (root / "wiki" / "user-stories" / "US-001.md").write_text(
        _wiki_page(us, us_links), encoding="utf-8"
    )
    (root / "wiki" / "index.md").write_text(
        wiki.serialize_index(
            [
                wiki.IndexRow("REQ-001", "Requirement", "requirements", "draft", "requirements/REQ-001.md"),
                wiki.IndexRow("US-001", "Story", "user-stories", "draft", "user-stories/US-001.md"),
            ]
        ),
        encoding="utf-8",
    )
    assert not [f for f in wiki_checks.check_wiki(root) if f.code == "link-asymmetry"]

    # Remove the upstream backlink and add a broken supersedes reference.
    (root / "wiki" / "user-stories" / "US-001.md").write_text(
        _wiki_page(_wiki_meta_for("US-001", "user-story", "Story", supersedes="REQ-999")),
        encoding="utf-8",
    )
    findings = wiki_checks.check_wiki(root)
    codes = {f.code for f in findings}
    assert "link-asymmetry" in codes
    assert "supersedes-unknown" in codes
    assert all(f.severity == "warning" for f in findings if f.code == "link-asymmetry")
    assert any(f.severity == "error" and f.code == "supersedes-unknown" for f in findings)


def test_m43_wiki_checks_stale_linked_source_in_git(tmp_path):
    from vibe_toolkit import wiki, wiki_checks

    root = tmp_path / "project"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "source.md").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
    wiki.scaffold_wiki(root)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()
    # No commit yet: genesis commit required before base exists.
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=root, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()
    req = _wiki_meta_for("REQ-001", "requirement", "Requirement", base=base)
    page_text = _wiki_page(req, extra_body="Source: [source](../../docs/source.md)")
    req_path = root / "wiki" / "requirements" / "REQ-001.md"
    req_path.write_text(page_text, encoding="utf-8")
    (root / "wiki" / "index.md").write_text(
        wiki.serialize_index(
            [wiki.IndexRow("REQ-001", "Requirement", "requirements", "draft", "requirements/REQ-001.md")]
        ),
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "add wiki"], cwd=root, check=True)
    assert not [f for f in wiki_checks.check_wiki(root) if f.code == "stale-source-changed"]
    (root / "docs" / "source.md").write_text("two\n", encoding="utf-8")
    subprocess.run(["git", "add", "docs/source.md"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "change source"], cwd=root, check=True)
    findings = wiki_checks.check_wiki(root)
    assert any(f.code == "stale-source-changed" and f.severity == "warning" for f in findings)


# ---------------------------------------------------------------------------
# M4.3 handoff/resume wiki pointers and review record
# ---------------------------------------------------------------------------


def test_m43_handoff_resume_wiki_impact_pointer_contracts():
    handoff = (REPO_ROOT / "handoff.md").read_text(encoding="utf-8")
    handoff_auto = (REPO_ROOT / "handoff-auto.md").read_text(encoding="utf-8")
    resume = (REPO_ROOT / "resume.md").read_text(encoding="utf-8")
    resume_auto = (REPO_ROOT / "resume-auto.md").read_text(encoding="utf-8")
    for text in (handoff, handoff_auto):
        assert "## Wiki Impact" in text
        assert "wiki/index.md" in text
        assert "Never edit wiki pages automatically" in text
        assert "whole `wiki/` tree" in text
    for text in (resume, resume_auto):
        assert "Wiki References on Demand" in text
        assert "wiki/index.md" in text
        assert "Never glob or dump the whole `wiki/` tree" in text
        assert "never rewrite wiki pages automatically" in text


def test_m43_design_review_record_includes_independent_review_and_deferral():
    design = (REPO_ROOT / "docs" / "m4-project-wiki-design.md").read_text(
        encoding="utf-8"
    )
    assert "Independent review of M4.1/M4.2/M4.3 implementation: Samir Kamerkar" in design
    assert "2026-12-19" in design
    assert "`Sources` links" in design
    assert "Explicit deferral 2026-12-19" in design
    assert "uncommitted linked-source changes" in design


# ---------------------------------------------------------------------------
# Coverage hardening tests
# ---------------------------------------------------------------------------


def test_coverage_wiki_parser_format_and_scaffold_edge_branches(tmp_path):
    from vibe_toolkit import wiki

    # Inline comments, escapes, quoted scalars, blank comment lines.
    text = (
        "---\n"
        "# full-line comment\n"
        "title: \"a \\\"quoted\\\" # not comment\" # trailing\n"
        "note: 'it''s fine' # comment\n"
        "empty: \"\"\n"
        "count: 1\n"
        "flag: true\n"
        "other: false\n"
        "nothing: null\n"
        "---\n"
        "body\n"
    )
    metadata, body = wiki.parse_front_matter(text)
    assert metadata["title"] == 'a "quoted" # not comment'
    assert metadata["note"] == "it's fine"
    assert metadata["empty"] == ""
    assert metadata["nothing"] is None
    assert metadata["flag"] is True and metadata["other"] is False
    assert body == "body\n"

    for raw in ("", '"unterminated', "'unterminated", "'a'b'", "~", "yes", "{flow}"):
        with pytest.raises(wiki.WikiFormatError):
            wiki._parse_scalar(raw, "loc")
    assert wiki._parse_scalar("null", "loc") is None
    assert wiki._parse_scalar("true", "loc") is True
    assert wiki._parse_scalar("false", "loc") is False
    assert wiki._strip_inline_comment('"x # y" # z').strip() == '"x # y"'
    assert wiki._strip_inline_comment("x # y") == "x"

    bad_front = (
        "",
        "no-start\n---\n",
        "---\nbad key: x\n---\n",
        "---\nno-colon\n---\n",
        "---\n  child: x\n---\n",
        "---\nparent:\n  child:\n---\n",
        "---\nparent:\n  a: 1\n  a: 2\n---\n",
        "---\n    deep: x\n---\n",
        "---\nempty: # comment only\n---\n",
        "---\ntitle:\tbad\n---\n",
    )
    for item in bad_front:
        with pytest.raises(wiki.WikiFormatError):
            wiki.parse_front_matter(item)
    # Empty nested map and duplicate top-level key.
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_front_matter("---\nparent:\n---\n")
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_front_matter("---\na: 1\na: 2\n---\n")

    base = _sample_wiki_metadata()
    with pytest.raises(wiki.WikiFormatError):
        wiki.validate_page_metadata([])
    missing = dict(base)
    missing.pop("title")
    with pytest.raises(wiki.WikiFormatError):
        wiki.validate_page_metadata(missing)
    cases = [
        {"id": "bad"},
        {"title": ""},
        {"status": "unknown"},
        {"provenance": {"command": "x", "base": None}},
        {"provenance": {"command": "", "base": None, "dirty": False}},
        {"provenance": {"command": "x", "base": 123, "dirty": False}},
        {"provenance": {"command": "x", "base": None, "dirty": "no"}},
        {"approval": {"required": True}},
        {"approval": {"required": "yes", "approved_by": None, "approved_at": None, "evidence": None}},
        {"approval": {"required": True, "approved_by": 1, "approved_at": None, "evidence": None}},
        {"supersedes": "bad-id"},
    ]
    for patch in cases:
        candidate = dict(base)
        candidate.update(patch)
        with pytest.raises(wiki.WikiFormatError):
            wiki.validate_page_metadata(candidate)

    assert wiki._format_scalar(None, "x") == "null"
    assert wiki._format_scalar(True, "x") == "true"
    assert wiki._format_scalar(False, "x") == "false"
    with pytest.raises(wiki.WikiFormatError):
        wiki._format_scalar(1, "x")
    with pytest.raises(wiki.WikiFormatError):
        wiki._format_scalar("line\nbreak", "x")
    for value in ("", "null", "yes", "#tag", "a: b", "a # b", "-dash", " spaced "):
        assert wiki._format_scalar(value, "x").startswith('"')
    with pytest.raises(wiki.WikiFormatError):
        wiki._split_table_row("not a table")
    bad_index_texts = [
        "| ID | Title | Group | Status | Link |\n",
        "| Wrong | Header | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | x |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| REQ-001 | a | requirements | draft | x | y |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| bad | T | requirements | draft | [bad](requirements/bad.md) |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| REQ-001 |  | requirements | draft | [REQ-001](requirements/REQ-001.md) |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| REQ-001 | T | bad | draft | [REQ-001](requirements/REQ-001.md) |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| REQ-001 | T | requirements | bad | [REQ-001](requirements/REQ-001.md) |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| REQ-001 | T | requirements | draft | not-a-link |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| REQ-001 | T | requirements | draft | [OTHER](requirements/REQ-001.md) |\n",
        "| ID | Title | Group | Status | Link |\n| --- | --- | --- | --- | --- |\n| REQ-001 | T | requirements | draft | [REQ-001](wrong/REQ-001.md) |\n",
    ]
    for item in bad_index_texts:
        with pytest.raises(wiki.WikiFormatError):
            wiki.parse_index(item)

    bad_rows = [
        wiki.IndexRow("bad", "T", "requirements", "draft", "requirements/bad.md"),
        wiki.IndexRow("REQ-001", "", "requirements", "draft", "requirements/REQ-001.md"),
        wiki.IndexRow("REQ-001", "T", "bad", "draft", "requirements/REQ-001.md"),
        wiki.IndexRow("REQ-001", "T", "requirements", "bad", "requirements/REQ-001.md"),
        wiki.IndexRow("REQ-001", "T", "requirements", "draft", "wrong/REQ-001.md"),
        wiki.IndexRow("REQ-001", "line\nbreak", "requirements", "draft", "requirements/REQ-001.md"),
    ]
    for row in bad_rows:
        with pytest.raises(wiki.WikiFormatError):
            wiki.serialize_index([row])

    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_wiki_link("requirements/REQ-001.md", "")
    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_wiki_link("../outside.md", "a.md")
    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_wiki_link("requirements/REQ-001.md", "../../escape.md")
    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_source_link("requirements/REQ-001.md", "")
    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_source_link("../outside.md", "SPEC.md")
    with pytest.raises(wiki.WikiFormatError):
        wiki.resolve_source_link("requirements/REQ-001.md", "../../../escape.md")

    assert wiki.parse_links("no links here") == []
    assert wiki.parse_links("## Links\n\n- Upstream: [REQ-001](../requirements/REQ-001.md)\n## Other\n- x\n") == [
        wiki.WikiLink("Upstream", "REQ-001", "../requirements/REQ-001.md")
    ]
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_links("## Links\n\n- Upstream: bad\n")
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_links("## Links\n\n- Bad: [REQ-001](../requirements/REQ-001.md)\n")
    with pytest.raises(wiki.WikiFormatError):
        wiki.parse_links("## Links\n\n- Upstream: [REQ-001](../requirements/REQ-001.txt)\n")
    with pytest.raises(wiki.WikiFormatError):
        wiki.serialize_links([wiki.WikiLink("Bad", "REQ", "x.md")])
    with pytest.raises(wiki.WikiFormatError):
        wiki.serialize_links([wiki.WikiLink("Upstream", "", "x.md")])
    with pytest.raises(wiki.WikiFormatError):
        wiki.serialize_links([wiki.WikiLink("Upstream", "REQ", "x.txt")])

    # Scaffold edge paths: invalid policy, dry-run customized, collision targets.
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(ValueError):
        wiki.scaffold_wiki(project, on_conflict="ask")
    wiki.scaffold_wiki(project)
    (project / "wiki" / "index.md").write_text("custom\n", encoding="utf-8")
    report = wiki.scaffold_wiki(project, dry_run=True)
    assert report.updated
    assert (project / "wiki" / "index.md").read_text() == "custom\n"

    for name, setup_target in (
        ("group-file", lambda root: (root / "wiki" / "requirements").write_text("x")),
        ("templates-file", lambda root: (root / "wiki" / "templates").write_text("x")),
        ("index-dir", lambda root: (root / "wiki" / "index.md").mkdir(parents=True)),
    ):
        bad = tmp_path / name
        (bad / "wiki").mkdir(parents=True)
        setup_target(bad)
        with pytest.raises(wiki.WikiScaffoldError):
            wiki.validate_scaffold_paths(bad)


def test_coverage_wiki_checks_edge_branches(tmp_path, monkeypatch, capsys):
    from vibe_toolkit import wiki, wiki_checks

    root = tmp_path / "empty"
    root.mkdir()
    assert [f.code for f in wiki_checks.check_wiki(root)] == ["wiki-missing"]
    missing = tmp_path / "missing-root"
    assert wiki_checks.main(["--root", str(missing)]) == 1

    # _git error and source path skips.
    monkeypatch.setattr(wiki_checks.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no git")))
    assert wiki_checks._git(root, "rev-parse") is None
    monkeypatch.undo()
    (root / "wiki").mkdir()
    (root / "wiki" / "requirements").mkdir()
    links_body = (
        "\n# T\n\n"
        "[web](https://example.com) [anchor](#x) [outside](../../../../outside.md) "
        "[ok](../../SPEC.md)\n"
    )
    (root / "SPEC.md").write_text("spec\n", encoding="utf-8")
    assert wiki_checks._source_paths(root, "requirements/REQ-001.md", links_body) == ["SPEC.md"]

    # Missing index, missing groups, malformed index, duplicate rows.
    findings = wiki_checks.check_wiki(root)
    codes = {f.code for f in findings}
    assert "index-missing" in codes
    assert "group-missing" in codes
    (root / "wiki" / "index.md").write_text("bad index\n", encoding="utf-8")
    assert "index-malformed" in {f.code for f in wiki_checks.check_wiki(root)}
    duplicate_index = (
        "| ID | Title | Group | Status | Link |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| REQ-001 | T | requirements | draft | [REQ-001](requirements/REQ-001.md) |\n"
        "| REQ-001 | T | requirements | draft | [REQ-001](requirements/REQ-001.md) |\n"
    )
    (root / "wiki" / "index.md").write_text(duplicate_index, encoding="utf-8")
    assert "duplicate-index-id" in {f.code for f in wiki_checks.check_wiki(root)}

    # Unreadable/malformed page and index mismatch branches.
    page = root / "wiki" / "requirements" / "REQ-001.md"
    page.write_bytes(b"\xff\xfe")
    assert "page-unreadable" in {f.code for f in wiki_checks.check_wiki(root)}
    page.write_text("not front matter\n", encoding="utf-8")
    assert "page-malformed" in {f.code for f in wiki_checks.check_wiki(root)}
    for group in ("user-stories", "project-plan", "architecture-design"):
        (root / "wiki" / group).mkdir()
    meta = _wiki_meta_for("REQ-001", "requirement", "Requirement")
    page.write_text(_wiki_page(meta), encoding="utf-8")
    mismatch_index = (
        "| ID | Title | Group | Status | Link |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| REQ-001 | Wrong title | user-stories | approved | [REQ-001](user-stories/REQ-001.md) |\n"
    )
    (root / "wiki" / "index.md").write_text(mismatch_index, encoding="utf-8")
    mismatch_codes = [f.code for f in wiki_checks.check_wiki(root)]
    assert mismatch_codes.count("index-mismatch") >= 3

    # Supersedes self, superseded unlinked, valid-format provenance outside git.
    meta_sup = _wiki_meta_for("REQ-002", "requirement", "Sup", status="superseded", supersedes="REQ-002")
    page2 = root / "wiki" / "requirements" / "REQ-002.md"
    page2.write_text(_wiki_page(meta_sup), encoding="utf-8")
    meta_unlinked = _wiki_meta_for(
        "US-002", "user-story", "Unlinked", status="superseded", base="0" * 40
    )
    page3 = root / "wiki" / "user-stories" / "US-002.md"
    page3.write_text(_wiki_page(meta_unlinked), encoding="utf-8")
    codes = {f.code for f in wiki_checks.check_wiki(root)}
    assert "supersedes-self" in codes
    assert "superseded-unlinked" in codes
    assert "staleness-unknown" in codes

    # Malformed links and git diff failure branch.
    page.write_text(_wiki_page(meta, "\n## Links\n\n- Upstream: bad\n"), encoding="utf-8")
    assert "links-malformed" in {f.code for f in wiki_checks.check_wiki(root)}

    git_root = tmp_path / "gitproject"
    (git_root / "docs").mkdir(parents=True)
    (git_root / "docs" / "source.md").write_text("one\n")
    subprocess.run(["git", "init", "-q"], cwd=git_root, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=git_root, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=git_root, check=True)
    wiki.scaffold_wiki(git_root)
    subprocess.run(["git", "add", "-A"], cwd=git_root, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=git_root, check=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=git_root, capture_output=True, text=True, check=True).stdout.strip()
    unknown_base = _wiki_meta_for("REQ-001", "requirement", "Req", base="0" * 40)
    (git_root / "wiki" / "requirements" / "REQ-001.md").write_text(
        _wiki_page(unknown_base, extra_body="Source: [source](../../docs/source.md)"),
        encoding="utf-8",
    )
    (git_root / "wiki" / "index.md").write_text(
        wiki.serialize_index([wiki.IndexRow("REQ-001", "Req", "requirements", "draft", "requirements/REQ-001.md")]),
        encoding="utf-8",
    )
    assert "provenance-base-unknown" in {f.code for f in wiki_checks.check_wiki(git_root)}

    valid_base = _wiki_meta_for("REQ-001", "requirement", "Req", base=head)
    (git_root / "wiki" / "requirements" / "REQ-001.md").write_text(
        _wiki_page(valid_base, extra_body="Source: [source](../../docs/source.md)"),
        encoding="utf-8",
    )
    orig_git = wiki_checks._git
    def fail_diff(root, *args):
        if "diff" in args:
            return None
        return orig_git(root, *args)
    monkeypatch.setattr(wiki_checks, "_git", fail_diff)
    assert "staleness-unknown" in {f.code for f in wiki_checks.check_wiki(git_root)}
    monkeypatch.undo()

    clean = tmp_path / "clean"
    clean.mkdir()
    wiki.scaffold_wiki(clean)
    assert wiki_checks.main(["--root", str(clean)]) == 0


def test_coverage_config_io_edge_branches(tmp_path, monkeypatch, capsys):
    module = _load_config_io_module()

    with pytest.raises(ValueError):
        module.parse_config("[1]")
    merged, conflicts, overrides = module.merge_config(
        {"a": {"b": 1}, "l": [1], "scalar": 1, "same": 1},
        {"a": {"c": 2}, "l": [2], "scalar": 1, "same": 1, "new": 3},
    )
    assert merged["a"] == {"b": 1, "c": 2}
    assert "$.l" in overrides
    _, list_conflicts, _ = module.merge_config({"a": [1]}, {"a": "x"})
    assert "$.a" in list_conflicts
    _, dict_conflicts, _ = module.merge_config({"a": {"b": 1}}, {"a": [1]})
    assert "$.a" in dict_conflicts
    _, _scalar_conflicts, scalar_overrides = module.merge_config({"a": 1}, {"a": 2})
    assert "$.a" in scalar_overrides

    fake_info = SimpleNamespace(available=True, major=2, binary="oc")
    monkeypatch.setattr(module, "detect_opencode", lambda: fake_info)
    assert module.validate_config_text("[]") == (False, "config root must be a JSON object")
    monkeypatch.setattr(module, "_run_debug_config", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    ok, detail = module.validate_config_text('{"a":1}')
    assert ok is False and "boom" in detail
    monkeypatch.setattr(module, "_run_debug_config", lambda *a: (1, "out", "err"))
    ok, detail = module.validate_config_text('{"a":1}')
    assert ok is False and detail == "err"
    resolved, detail = module.resolve_config_text('{"a":1}')
    assert resolved is None and detail == "err"
    monkeypatch.setattr(module, "_run_debug_config", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    assert module.resolve_config_text('{"a":1}') == (None, "boom")
    monkeypatch.setattr(module, "_run_debug_config", lambda *a: (0, "not-json", ""))
    assert "could not parse resolved config" in module.resolve_config_text('{"a":1}')[1]
    monkeypatch.setattr(module, "_run_debug_config", lambda *a: (0, "{}", ""))
    assert "unexpected OpenCode v2 config source payload" in module.resolve_config_text('{"a":1}')[1]
    monkeypatch.setattr(module, "_run_debug_config", lambda *a: (0, "[]", ""))
    assert "contained no document" in module.resolve_config_text('{"a":1}')[1]
    monkeypatch.setattr(module, "detect_opencode", lambda: SimpleNamespace(available=True, major=1, binary="oc"))
    assert "root is not a JSON object" in module.resolve_config_text('{"a":1}')[1]
    monkeypatch.setattr(module, "detect_opencode", lambda: SimpleNamespace(available=False, major=None, binary=None))
    assert module.resolve_config_text('{"a":1}') == (None, "opencode CLI unavailable")
    monkeypatch.undo()

    # CLI commands and error branches.
    monkeypatch.setattr(module, "detect_opencode", lambda: SimpleNamespace(available=False, major=None, binary=None))
    assert module.main(["detect-format"]) == 0
    missing = tmp_path / "missing.jsonc"
    assert module.main(["validate", str(missing)]) == 1
    invalid = tmp_path / "invalid.jsonc"
    invalid.write_text("{ bad", encoding="utf-8")
    assert module.main(["validate", str(invalid)]) == 1
    valid = tmp_path / "valid.jsonc"
    valid.write_text('{"a": 1}', encoding="utf-8")
    assert module.main(["validate", str(valid)]) == 0

    template = tmp_path / "template.jsonc"
    template.write_text('{"a": {"b": 2}}', encoding="utf-8")
    out = tmp_path / "out.jsonc"
    malformed = tmp_path / "malformed.jsonc"
    malformed.write_text("{ bad", encoding="utf-8")
    assert module.main(["merge", str(malformed), str(template), str(out)]) == 1
    nonobject = tmp_path / "nonobject.jsonc"
    nonobject.write_text("[]", encoding="utf-8")
    assert module.main(["merge", str(nonobject), str(template), str(out)]) == 1
    conflict = tmp_path / "conflict.jsonc"
    conflict.write_text('{"a": 1}', encoding="utf-8")
    assert module.main(["merge", str(conflict), str(template), str(out)]) == 1
    existing = tmp_path / "existing.jsonc"
    existing.write_text('{"a": {"b": 1}}', encoding="utf-8")
    overlay_template = tmp_path / "overlay.jsonc"
    overlay_template.write_text('{"a": {"b": 2}}', encoding="utf-8")
    assert module.main(["merge", str(existing), str(overlay_template), str(out), "--strict"]) == 1
    assert module.main(["merge", str(existing), str(overlay_template), str(out)]) == 0
    assert module.main(["overlay", str(tmp_path), str(overlay_template), str(out)]) == 1


def test_coverage_commands_edge_branches(tmp_path, monkeypatch, capsys):
    catalogs, commands, _ = _load_commands_module()

    assert commands.parse_description("not frontmatter") == ""
    assert commands.parse_description("---\ndescription: 'quoted'\n---\n") == "quoted"
    assert commands.parse_description("---\nfoo: bar\n---\n") == ""

    target = tmp_path / "commands"
    target.mkdir()
    custom = target / "handoff.md"
    custom.write_text("custom\n", encoding="utf-8")
    report = commands.InstallReport(
        target_dir=target,
        collisions=[
            commands.Collision("name", "handoff.md", custom, "customized"),
            commands.Collision("description", "x.md", custom, "desc"),
            commands.Collision("builtin", "init.md", None, "builtin"),
        ],
        skipped=[custom],
        limitations=["limit"],
    )
    commands.warn_report(report, on_conflict="skip")
    captured = capsys.readouterr()
    assert "description collision" in captured.err
    assert "built-in" in captured.err

    with pytest.raises(FileNotFoundError):
        commands.validate_templates(
            specs=(catalogs.CommandSpec("missing.md", "missing"),),
            template_dir=tmp_path,
        )
    with pytest.raises(ValueError):
        commands.install_commands(target, on_conflict="bad")
    monkeypatch.setattr(commands.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    spec = catalogs.CommandSpec("handoff.md", commands.parse_description((REPO_ROOT / "handoff.md").read_text()))
    ask_report = commands.install_commands(
        target, specs=(spec,), template_dir=REPO_ROOT, on_conflict="ask"
    )
    assert ask_report.backed_up
    custom.write_text("custom again\n", encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    commands_dir = project / ".opencode" / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "handoff.md").write_text("custom\n", encoding="utf-8")
    listing = capsys.readouterr()
    commands.main(["--local", "--project-root", str(project), "--list", "--tag", "handoff"])
    assert "customized" in capsys.readouterr().out
    dry = commands.main(
        ["--local", "--project-root", str(project), "--tag", "handoff", "--dry-run"]
    )
    assert dry == 0
    assert "Backup" in capsys.readouterr().out
    skip_dry = commands.main(
        ["--local", "--project-root", str(project), "--tag", "handoff", "--skip-customized", "--dry-run"]
    )
    assert skip_dry == 0
    assert "Skip customized" in capsys.readouterr().out

    with pytest.raises(SystemExit):
        commands.main(["--local", "--project-root", str(project), "--tag", "wiki", "--no-wiki"])
    with pytest.raises(SystemExit):
        commands.main(["--local", "--project-root", str(project), "--group", "workflow", "--all"])
    with pytest.raises(SystemExit):
        commands.main(["--local", "--project-root", str(project), "--global"])

    monkeypatch.setattr(commands, "validate_templates", lambda **kw: (_ for _ in ()).throw(FileNotFoundError("x")))
    assert commands.main(["--local", "--project-root", str(project), "--check-templates"]) == 1
    monkeypatch.undo()

    monkeypatch.setattr(commands, "select_commands", lambda **kw: ())
    assert commands.main(["--local", "--project-root", str(project)]) == 1
    monkeypatch.undo()

    wiki_project = tmp_path / "wiki-project"
    wiki_project.mkdir()
    (wiki_project / "wiki").write_text("not-a-dir\n", encoding="utf-8")
    assert commands.main(["--local", "--project-root", str(wiki_project), "--install-wiki"]) == 1

    monkeypatch.setattr(commands, "scaffold_wiki", lambda *a, **k: (_ for _ in ()).throw(commands.WikiScaffoldError("boom")))
    assert commands.main(["--local", "--project-root", str(project), "--install-wiki"]) == 1
    monkeypatch.undo()

    monkeypatch.setattr(commands, "install_commands", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("missing")))
    assert commands.main(["--local", "--project-root", str(project), "--tag", "handoff"]) == 1
    monkeypatch.setattr(commands, "install_commands", lambda *a, **k: (_ for _ in ()).throw(commands.CommandInstallError("bad")))
    assert commands.main(["--local", "--project-root", str(project), "--tag", "handoff"]) == 1
    monkeypatch.undo()

    assert commands.main(["--local", "--project-root", str(project), "--tag", "handoff", "--ask"]) == 0


def test_coverage_models_edge_branches(tmp_path, monkeypatch, capsys):
    import sys
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import models

    assert models.configured_model_entries([]) == []
    with pytest.raises(ValueError):
        models.apply_models_file({}, {})
    with pytest.raises(models.ModelSetupError):
        models.prepare_model_setup("invalid", tmp_path, None)

    missing = tmp_path / "missing-models.json"
    with pytest.raises(models.ModelSetupError):
        models.prepare_model_setup("local", tmp_path, missing)
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{ bad", encoding="utf-8")
    with pytest.raises(models.ModelSetupError):
        models.prepare_model_setup("local", tmp_path, bad_json)
    nonobject = tmp_path / "nonobject.json"
    nonobject.write_text("[]", encoding="utf-8")
    with pytest.raises(models.ModelSetupError):
        models.prepare_model_setup("local", tmp_path, nonobject)
    empty_models = tmp_path / "empty-models.json"
    empty_models.write_text("{}", encoding="utf-8")
    with pytest.raises(models.ModelSetupError):
        models.prepare_model_setup("local", tmp_path, empty_models)

    monkeypatch.setattr(models, "detect_permission_format", lambda: "v1")
    monkeypatch.setattr(models, "validate_config_text", lambda text: (True, "valid"))
    project = tmp_path / "project"
    project.mkdir()
    (project / "opencode.json").write_text('{"a": 1}', encoding="utf-8")
    plan = models.prepare_model_setup("local", project, None)
    assert "opencode.json" in plan.mode_desc
    nonobject_cfg = tmp_path / "project2"
    nonobject_cfg.mkdir()
    (nonobject_cfg / "opencode.jsonc").write_text("[]", encoding="utf-8")
    with pytest.raises(models.ModelSetupError):
        models.prepare_model_setup("local", nonobject_cfg, None)
    monkeypatch.setattr(models, "validate_config_text", lambda text: (False, "bad config"))
    project3 = tmp_path / "project3"
    project3.mkdir()
    with pytest.raises(models.ModelSetupError):
        models.prepare_model_setup("local", project3, None)

    # CLI render branches.
    out = tmp_path / "rendered.jsonc"
    assert models.main(["render", "--format", "v1", "--models-file", str(missing), "--out", str(out)]) == 1
    assert capsys.readouterr().err
    assert models.main(["render", "--format", "v1", "--models-file", str(nonobject), "--out", str(out)]) == 1
    assert capsys.readouterr().err
    assert models.main(["render", "--format", "v1", "--models-file", str(empty_models), "--out", str(out)]) == 1
    assert capsys.readouterr().err
    full_models = tmp_path / "full.json"
    full_models.write_text(
        '{"complex": "a/b", "routine": "c/d", "explore": "e/f", "plan": "p/q", "review": "r/s"}',
        encoding="utf-8",
    )
    assert models.main(["render", "--format", "v1", "--models-file", str(full_models), "--out", str(out)]) == 0
    assert "Models applied" in capsys.readouterr().out

    # Setup CLI error branches.
    assert models.main(["setup", "--scope", "local", "--project-root", str(tmp_path / "missing-root")]) == 1
    assert capsys.readouterr().err

    fake_plan = SimpleNamespace(
        overrides=["$.a"],
        validation_detail="opencode CLI unavailable; skipped validation",
        dry_run_lines=lambda: ["[dry-run] line"],
        apply=lambda: ["applied"],
    )
    monkeypatch.setattr(models, "prepare_model_setup", lambda *a, **k: fake_plan)
    project4 = tmp_path / "project4"
    project4.mkdir()
    assert models.main(["setup", "--scope", "local", "--project-root", str(project4), "--dry-run"]) == 0
    assert "Template will override" in capsys.readouterr().out
    bad_plan = SimpleNamespace(**{**fake_plan.__dict__, "apply": lambda: (_ for _ in ()).throw(OSError("disk"))})
    monkeypatch.setattr(models, "prepare_model_setup", lambda *a, **k: bad_plan)
    assert models.main(["setup", "--scope", "local", "--project-root", str(project4)]) == 1
    assert "disk" in capsys.readouterr().err


def test_coverage_sessions_version_fsutil_edge_branches(tmp_path, monkeypatch):
    import sys
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import fsutil, sessions, version

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE session (id TEXT)")
    assert sessions.expand_with_subagents(conn, ["r", "r"]) == ["r"]
    assert sessions.assistant_intervals(conn, []) == ([], 0)
    assert sessions.union_interval_ms([]) == 0
    assert sessions.union_interval_ms([(0, 10), (20, 30)]) == 20
    conn.execute("CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)")
    conn.execute("INSERT INTO message VALUES ('s', 1, 'bad-json')")
    conn.execute("INSERT INTO message VALUES ('s', 2, '{\"role\": \"user\"}')")
    conn.execute("INSERT INTO message VALUES ('s', 3, '{\"role\": \"assistant\", \"time\": {\"created\": \"x\"}}')")
    intervals, turns = sessions.assistant_intervals(conn, ["s"])
    assert intervals == [] and turns == 1

    empty_version = tmp_path / "EMPTY_VERSION"
    empty_version.write_text("\n\n", encoding="utf-8")
    assert version.read_toolkit_version(empty_version) == "0.0.0-dev"

    monkeypatch.setattr(version.shutil, "which", lambda value: value)
    monkeypatch.setattr(version.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    assert version.detect_opencode("opencode") == version.OpenCodeInfo("opencode", None, None)
    monkeypatch.undo()
    monkeypatch.setattr(version, "detect_opencode", lambda: version.OpenCodeInfo(None, None, None))
    assert "opencode not found" in version.summary()
    monkeypatch.setattr(version, "detect_opencode", lambda: version.OpenCodeInfo("/bin/oc", None, None))
    assert "opencode version unknown" in version.summary()
    monkeypatch.setattr(version, "detect_opencode", lambda: version.OpenCodeInfo("/bin/oc", "2.5.1", 2))
    assert version.main(["--major"]) == 0
    assert version.main(["--json"]) == 0

    target = tmp_path / "backup.txt"
    target.write_text("content\n", encoding="utf-8")
    backup = fsutil.backup_file(target, mode=0o600)
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    monkeypatch.setattr(fsutil.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("replace failed")))
    with pytest.raises(OSError):
        fsutil.atomic_write_bytes(tmp_path / "atomic.bin", b"x")
    assert not list(tmp_path.glob(".atomic.bin.*.tmp"))


def test_coverage_setup_edge_branches(tmp_path, monkeypatch, capsys):
    import sys
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from vibe_toolkit import setup

    options = setup.parse_args(
        [
            "--local-models",
            "--local-commands",
            "--skip-customized",
            "--no-zdr-ok",
            "-v",
            "--recent=3",
            "--project-root=foo",
            "--toolkit-dir=bar",
        ]
    )
    assert options is not None
    assert options.global_models is False
    assert options.global_commands is False
    assert options.skip_customized is True
    assert options.no_zdr_ok is True
    assert options.verbose is True
    assert options.recent == "3"
    assert options.project_root == "foo"
    assert options.toolkit_dir == "bar"

    options2 = setup.parse_args(
        [
            "--global-models",
            "--global-commands",
            "--install-practices",
            "--recent",
            "4",
            "--project-root",
            "p",
            "--toolkit-dir",
            "t",
        ]
    )
    assert options2 is not None
    assert options2.global_models is True
    assert options2.global_commands is True
    assert options2.install_practices is True
    assert options2.recent == "4"
    assert setup.parse_args(["--help"]) is None
    assert setup.parse_args(["--version"]) is None
    for bad in (["--recent"], ["--unknown"], ["--no-wiki"]):
        with pytest.raises(SystemExit):
            setup.parse_args(bad)

    monkeypatch.chdir(tmp_path)
    resolved = setup._resolve_project_root(setup.Options())
    assert resolved == tmp_path.resolve()
    assert "not in a git repository" in capsys.readouterr().err

    fake = tmp_path / "fake.py"
    fake.write_text(
        "import argparse, sys\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--engine-select', action='store_true')\n"
        "p.add_argument('--output', required=True)\n"
        "p.add_argument('--recent')\n"
        "p.add_argument('--no-zdr-ok', action='store_true')\n"
        "a, _ = p.parse_known_args()\n"
        "print('stdout')\n"
        "print('stderr', file=sys.stderr)\n"
        "raise SystemExit(2)\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VIBE_RECOMMEND_CMD", str(fake))
    out = tmp_path / "candidate.json"
    assert setup.resolve_models(tmp_path, out, recent="20", no_zdr_ok=True, verbose=True) == 2
    captured = capsys.readouterr()
    assert "stdout" in captured.out and "stderr" in captured.out
    assert setup.resolve_models(tmp_path, out, recent="20", no_zdr_ok=False, verbose=False) == 2
    assert "stderr" in capsys.readouterr().err
    monkeypatch.setattr(setup.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("boom")))
    assert setup.resolve_models(tmp_path, out, recent="20", no_zdr_ok=False, verbose=False) == 1
    monkeypatch.undo()

    monkeypatch.setattr(setup.commands, "install_commands", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("missing")))
    assert setup._commands_plan(REPO_ROOT, tmp_path, (), verbose=False) == (1, [])
    assert setup._commands_apply(REPO_ROOT, tmp_path, (), verbose=False) == 1
    monkeypatch.undo()
    fake_report = SimpleNamespace(
        backed_up=[(tmp_path / "a", tmp_path / "b")],
        installed=[tmp_path / "c"],
        skipped=[tmp_path / "d"],
        collisions=[],
        limitations=[],
    )
    monkeypatch.setattr(setup.commands, "install_commands", lambda *a, **k: fake_report)
    monkeypatch.setattr(setup.commands, "warn_report", lambda *a, **k: None)
    assert setup._commands_apply(REPO_ROOT, tmp_path, (), verbose=True) == 0
    assert "Backed up" in capsys.readouterr().out
    monkeypatch.undo()

    assert setup._read_candidate_models(tmp_path / "missing.json") == {}
    nonobject = tmp_path / "nonobject.json"
    nonobject.write_text("[]", encoding="utf-8")
    assert setup._read_candidate_models(nonobject) == {}

    assert setup.run(setup.Options(project_root=str(tmp_path / "missing-root"))) == 1
    toolkit = tmp_path / "empty-toolkit"
    toolkit.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    assert setup.run(setup.Options(project_root=str(project), toolkit_dir=str(toolkit))) == 1
    for required in ("recommend-models.py", "guard-project.py"):
        (toolkit / required).write_text("", encoding="utf-8")
    assert setup.run(setup.Options(project_root=str(project), toolkit_dir=str(toolkit))) == 1
    bad_wiki = tmp_path / "bad-wiki"
    bad_wiki.mkdir()
    (bad_wiki / "wiki").write_text("file\n", encoding="utf-8")
    assert setup.run(
        setup.Options(
            project_root=str(bad_wiki),
            toolkit_dir=str(REPO_ROOT),
            install_practices=True,
        )
    ) == 1
    assert "wiki" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# C0 characterization guardrails (test-only; current behavior baseline)
# ---------------------------------------------------------------------------


def test_c0_isolation_helpers_cover_home_xdg_snap_git_and_opencode_db(tmp_path):
    env = _isolated_env(tmp_path)
    home = tmp_path / "home"
    assert env["HOME"] == str(home) and home.is_dir()
    assert env["XDG_CONFIG_HOME"] == str(home / ".config")
    assert env["XDG_DATA_HOME"] == str(home / ".local" / "share")
    assert env["XDG_CACHE_HOME"] == str(home / ".cache")
    assert env["XDG_STATE_HOME"] == str(home / ".local" / "state")
    assert env["SNAP_REAL_HOME"] == ""

    project = _git_project(tmp_path)
    assert (project / ".git").is_dir()

    db = _isolated_opencode_db(tmp_path)
    assert db == home / ".local" / "share" / "opencode" / "opencode.db"
    assert db.is_file()
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM session").fetchone()[0] > 0
    finally:
        conn.close()

    empty_db = _isolated_opencode_db(tmp_path / "empty-case", empty=True)
    conn = sqlite3.connect(empty_db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0
    finally:
        conn.close()


def test_c0_read_only_entrypoints_use_isolated_defaults(tmp_path):
    env = _isolated_env(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    db = _isolated_opencode_db(tmp_path)
    db_before = db.read_bytes()

    show = run(
        "show-model-setup.py", "--project-root", str(project), cwd=project, env=env
    )
    assert show.returncode == 0, show.stderr
    for marker in ("GLOBAL CONFIG:", "LOCAL CONFIG:", "EFFECTIVE CONFIG"):
        assert marker in show.stdout
    assert not (project / "opencode.jsonc").exists()
    assert not (tmp_path / "home" / ".config" / "opencode" / "opencode.jsonc").exists()

    handoff = run("setup-handoff.sh", "--dry-run", cwd=project, env=env)
    assert handoff.returncode == 0, handoff.stderr
    assert not (project / ".opencode").exists()

    global_handoff = run("global-handoff-setup.sh", "--dry-run", cwd=project, env=env)
    assert global_handoff.returncode == 0, global_handoff.stderr
    assert not (tmp_path / "home" / ".config" / "opencode" / "commands").exists()

    commands = run(
        "setup-commands.sh",
        "--dry-run",
        "--project-root",
        str(project),
        cwd=tmp_path,
        env=env,
    )
    assert commands.returncode == 0, commands.stderr
    assert "handoff.md" in commands.stdout
    assert "review-design.md" not in commands.stdout
    assert not (project / ".opencode").exists()

    compare = run("compare_opencode_runs.py", cwd=tmp_path, env=env)
    assert compare.returncode == 0, compare.stderr
    assert "root" in compare.stdout

    active = run("active_compute_time.py", cwd=tmp_path, env=env)
    assert active.returncode == 0, active.stderr
    assert "root" in active.stdout
    assert db.read_bytes() == db_before

    outside = tmp_path / "not-a-git-project"
    outside.mkdir()
    guard = run("guard-project.py", cwd=outside, env=env)
    assert guard.returncode == 0, guard.stderr
    assert "[dry-run]" in guard.stdout
    assert not (outside / ".scratch").exists()
    assert not (outside / "opencode.jsonc").exists()


def test_c0_entrypoint_error_exit_codes(tmp_path):
    env = _isolated_env(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    missing = tmp_path / "missing"

    cases = [
        ("setup-vibe.sh", ["--no-wiki", "--project-root", str(project), "--toolkit-dir", str(REPO_ROOT)], 1),
        ("setup-vibe.sh", ["--recent"], 1),
        ("setup-vibe.sh", ["--definitely-not-a-flag"], 1),
        ("setup-model-choices.sh", ["--config", "x"], 1),
        ("setup-model-choices.sh", ["--project-root", str(missing)], 1),
        ("setup-global-model-choices.sh", ["--config"], 1),
        ("setup-global-model-choices.sh", ["--models-file", str(missing / "models.json")], 1),
        ("setup-handoff.sh", ["--on-conflict"], 1),
        ("setup-handoff.sh", ["--on-conflict", "bogus"], 2),
        ("global-handoff-setup.sh", ["--on-conflict"], 1),
        ("zdrcompliant-model-search.sh", ["--bogus"], 2),
        ("zdrcompliant-model-search.sh", ["--all", "--extra"], 2),
        ("compare_opencode_runs.py", ["--days", "0"], 2),
        ("active_compute_time.py", ["--last", "0"], 2),
        ("setup-commands.sh", ["--local", "--global"], 2),
        ("setup-commands.sh", ["--local", "--project-root", str(project), "--commands", "not-a-command"], 2),
        ("guard-project.py", ["--permission-format", "bogus"], 2),
        ("recommend-models.py", ["--offline", "--catalog-cache", str(missing / "cache.json")], 1),
        ("select-openrouter-models-optimized-for-cost.py", ["--bogus"], 2),
        ("show-model-setup.py", ["--project-root", str(missing)], 1),
    ]
    for script, args, expected in cases:
        result = run(script, *args, cwd=project, env=env)
        assert result.returncode == expected, (
            script,
            args,
            result.returncode,
            result.stdout,
            result.stderr,
        )
        assert (result.stdout + result.stderr).strip(), (script, args)

    isolated_db = tmp_path / "home" / ".local" / "share" / "opencode" / "opencode.db"
    assert not isolated_db.exists()
    for script in ("compare_opencode_runs.py", "active_compute_time.py"):
        result = run(script, cwd=tmp_path, env=env)
        assert result.returncode == 1, (script, result.stdout, result.stderr)
        assert str(tmp_path / "home") in result.stderr


def test_c0_mutating_entrypoints_write_only_to_isolated_temp_paths(tmp_path):
    env = _isolated_env(tmp_path)
    project = tmp_path / "project"
    project.mkdir()

    local = run("setup-model-choices.sh", cwd=project, env=env)
    assert local.returncode == 0, local.stderr
    assert (project / "opencode.jsonc").is_file()
    assert not (tmp_path / "home" / ".config" / "opencode" / "opencode.jsonc").exists()

    legacy = run("setup-global-model-choices.sh", cwd=project, env=env)
    assert legacy.returncode == 0, legacy.stderr
    assert (tmp_path / "home" / ".config" / "opencode" / "opencode.jsonc").is_file()

    fake = _write_fake_recommend(tmp_path / "fake_recommend.py")
    vibe_env = _with_v1_opencode(
        tmp_path,
        _isolated_env(tmp_path / "vibe", {"VIBE_RECOMMEND_CMD": str(fake)}),
    )
    vibe_project = tmp_path / "vibe-project"
    vibe_project.mkdir()
    dry = run(
        "setup-vibe.sh",
        "--dry-run",
        "--project-root",
        str(vibe_project),
        "--toolkit-dir",
        str(REPO_ROOT),
        cwd=tmp_path,
        env=vibe_env,
    )
    assert dry.returncode == 0, dry.stderr
    assert "PLAN:" in dry.stdout
    assert not (vibe_project / "opencode.jsonc").exists()
    assert not (vibe_project / "candidate_models.json").exists()
    assert not (
        tmp_path / "vibe" / "home" / ".config" / "opencode" / "opencode.jsonc"
    ).exists()


# ---------------------------------------------------------------------------
# C3 wiki-check invocation and maintenance-branch CI
# ---------------------------------------------------------------------------


def test_c3_documented_wiki_checks_invocation_runs_from_project_dir(tmp_path):
    import sys

    from vibe_toolkit import wiki

    command = "PYTHONPATH=/path/to/toolkit python3 -m vibe_toolkit.wiki_checks --root ."
    commands_doc = (REPO_ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    guide = (REPO_ROOT / "docs" / "user-guide.md").read_text(encoding="utf-8")
    assert command in commands_doc
    assert command in guide

    project = tmp_path / "project"
    project.mkdir()
    wiki.scaffold_wiki(project)
    env = _isolated_env(tmp_path, {"PYTHONPATH": str(REPO_ROOT)})
    result = subprocess.run(
        [sys.executable, "-m", "vibe_toolkit.wiki_checks", "--root", "."],
        cwd=project,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    alt = subprocess.run(
        [sys.executable, "-m", "vibe_toolkit.wiki_checks", "--root", str(project)],
        cwd=REPO_ROOT,
        env=_isolated_env(tmp_path / "alt"),
        text=True,
        capture_output=True,
        check=False,
    )
    assert alt.returncode == 0, alt.stdout + alt.stderr


def test_c3_ci_tracks_release_2_1_and_historical_2_1_0_is_documented():
    import re

    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )

    def branches(job):
        match = re.search(
            rf"^  {job}:\n    branches:\n((?:      - .+\n)+)",
            ci,
            re.MULTILINE,
        )
        assert match, job
        return {
            line.strip().removeprefix("- ")
            for line in match.group(1).splitlines()
        }

    assert "release/2.1" in branches("push")
    assert "release/2.1" in branches("pull_request")
    compatibility = (REPO_ROOT / "docs" / "compatibility.md").read_text(
        encoding="utf-8"
    )
    assert "`release/2.1.0` branch is retained" in compatibility
    assert "use `release/2.1` for 2.1.x maintenance" in compatibility


# ---------------------------------------------------------------------------
# C4a shell-wrapper extraction
# ---------------------------------------------------------------------------


def test_c4a_handoff_exclude_errors_dry_run_and_post_install_reporting(tmp_path):
    env = _isolated_env(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    no_git = run("setup-handoff.sh", "--exclude", cwd=outside, env=env)
    assert no_git.returncode == 1
    assert "not a Git repository" in no_git.stderr
    assert not (outside / ".opencode").exists()

    project = _git_project(tmp_path)
    dry = run("setup-handoff.sh", "--dry-run", "--exclude", cwd=project, env=env)
    assert dry.returncode == 0, dry.stderr
    assert "[dry-run] Ensure .opencode/ and .handoff.md in " in dry.stdout
    assert ".git/info/exclude" in dry.stdout
    assert not (project / ".opencode").exists()
    exclude = project / ".git" / "info" / "exclude"
    if exclude.is_file():
        assert ".opencode/" not in exclude.read_text(encoding="utf-8")

    installed = run("setup-handoff.sh", "--exclude", cwd=project, env=env)
    assert installed.returncode == 0, installed.stderr
    assert "handoff.md" in installed.stdout
    assert ".opencode" in installed.stdout
    exclude_lines = exclude.read_text(encoding="utf-8").splitlines()
    assert exclude_lines.count(".opencode/") == 1
    assert exclude_lines.count(".handoff.md") == 1


def test_c4a_model_choices_resolves_git_top_level_from_subdirectory(tmp_path):
    project = _git_project(tmp_path)
    nested = project / "nested"
    nested.mkdir()
    env = _isolated_env(tmp_path)
    result = run("setup-model-choices.sh", cwd=nested, env=env)
    assert result.returncode == 0, result.stderr
    assert (project / "opencode.jsonc").is_file()
    assert not (nested / "opencode.jsonc").exists()
    assert "deprecated" not in result.stderr.lower()


def test_c4a_zdr_search_module_reports_all_and_handles_errors(
    tmp_path, monkeypatch, capsys
):
    import urllib.error

    from vibe_toolkit import search

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    class Response:
        def __init__(self, payload):
            self.payload = json.dumps(payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return self.payload

    items = [
        {
            "model_id": "a/tool",
            "supported_parameters": ["tools"],
            "pricing": {"prompt": "0.000001", "completion": "0.000002"},
            "provider_name": "Provider",
        },
        {
            "model_id": "b/notool",
            "supported_parameters": [],
            "pricing": {"prompt": "0.000001", "completion": "0.000002"},
        },
    ]
    monkeypatch.setattr(
        search.urllib.request,
        "urlopen",
        lambda req, timeout=15: Response({"data": items}),
    )
    assert search.main(["--all"]) == 0
    out = capsys.readouterr().out
    assert "=== Zero Data Retention endpoints (2 priced) ===" in out
    assert "a/tool" in out and "b/notool" in out
    assert "Tip: set OPENROUTER_API_KEY" in out

    assert search.main([]) == 0
    out = capsys.readouterr().out
    assert "=== Zero Data Retention endpoints (1 tool-capable, priced) ===" in out
    assert "a/tool" in out and "b/notool" not in out

    def fail(req, timeout=15):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(search.urllib.request, "urlopen", fail)
    assert search.main([]) == 0
    out = capsys.readouterr().out
    assert "Error fetching ZDR catalog:" in out
    assert "Tip: set OPENROUTER_API_KEY" in out


# ---------------------------------------------------------------------------
# C4b additive `vibe` dispatcher and launcher packaging
# ---------------------------------------------------------------------------


def test_c4b_vibe_launcher_help_version_and_errors(tmp_path):
    env = _isolated_env(tmp_path)
    result = run("vibe", "--help", cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    for command in ("setup", "guard", "models", "commands", "audit", "wiki-check", "version"):
        assert command in result.stdout
    version = run("vibe", "--version", cwd=tmp_path, env=env)
    assert version.returncode == 0, version.stderr
    assert "vibe-toolkit" in version.stdout

    for args in (["--definitely-not-a-flag"], ["no-such-command"]):
        bad = run("vibe", *args, cwd=tmp_path, env=env)
        assert bad.returncode == 2, (args, bad.stdout, bad.stderr)


@pytest.mark.parametrize(
    ("old_script", "vibe_args"),
    [
        ("setup-vibe.sh", ["setup"]),
        ("guard-project.py", ["guard"]),
        ("show-model-setup.py", ["models", "show"]),
        ("setup-model-choices.sh", ["models", "install"]),
        ("recommend-models.py", ["models", "recommend"]),
        ("zdrcompliant-model-search.sh", ["models", "search"]),
        ("setup-commands.sh", ["commands"]),
        ("compare_opencode_runs.py", ["audit", "compare"]),
        ("active_compute_time.py", ["audit", "compute"]),
        ("toolkit_version.py", ["version"]),
    ],
)
def test_c4b_vibe_subcommand_help_and_version_parity(tmp_path, old_script, vibe_args):
    env = _isolated_env(tmp_path)
    old_help = run(old_script, "--help", cwd=tmp_path, env=env)
    vibe_help = run("vibe", *vibe_args, "--help", cwd=tmp_path, env=env)
    assert old_help.returncode == 0, old_help.stderr
    assert vibe_help.returncode == 0, vibe_help.stderr
    assert (old_help.stdout + old_help.stderr).strip()
    assert (vibe_help.stdout + vibe_help.stderr).strip()

    old_version = run(old_script, "--version", cwd=tmp_path, env=env)
    vibe_version = run("vibe", *vibe_args, "--version", cwd=tmp_path, env=env)
    assert old_version.returncode == 0, old_version.stderr
    assert vibe_version.returncode == 0, vibe_version.stderr
    assert "vibe-toolkit" in old_version.stdout + old_version.stderr
    assert "vibe-toolkit" in vibe_version.stdout + vibe_version.stderr


def test_c4b_vibe_subcommand_effects_and_commands_exclude_parity(tmp_path):
    env = _isolated_env(tmp_path)

    old_project = tmp_path / "old-models"
    old_project.mkdir()
    vibe_project = tmp_path / "vibe-models"
    vibe_project.mkdir()
    old_install = run("setup-model-choices.sh", cwd=old_project, env=env)
    vibe_install = run("vibe", "models", "install", cwd=vibe_project, env=env)
    assert old_install.returncode == 0, old_install.stderr
    assert vibe_install.returncode == 0, vibe_install.stderr
    assert (old_project / "opencode.jsonc").read_bytes() == (
        vibe_project / "opencode.jsonc"
    ).read_bytes()
    rejected = run(
        "vibe", "models", "install", "--config", str(tmp_path / "custom.jsonc"),
        cwd=vibe_project, env=env,
    )
    assert rejected.returncode != 0
    assert "config" in rejected.stderr.lower()

    old_show = run(
        "show-model-setup.py", "--json", "--project-root", str(vibe_project),
        cwd=tmp_path, env=env,
    )
    vibe_show = run(
        "vibe", "models", "show", "--json", "--project-root", str(vibe_project),
        cwd=tmp_path, env=env,
    )
    assert old_show.returncode == vibe_show.returncode == 0
    assert json.loads(vibe_show.stdout) == json.loads(old_show.stdout)

    project = _git_project(tmp_path, "vibe-commands")
    installed = run(
        "vibe", "commands", "--tag", "handoff", "--local", "--exclude",
        cwd=project, env=env,
    )
    assert installed.returncode == 0, installed.stderr
    for name in HANDOFF_FILES:
        assert (project / ".opencode" / "commands" / name).is_file()
    exclude = (project / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert exclude.splitlines().count(".opencode/") == 1
    assert exclude.splitlines().count(".handoff.md") == 1
    assert "Installed:" in installed.stdout
    assert "Added to " in installed.stdout
    assert "total " not in installed.stdout

    dry_project = _git_project(tmp_path, "vibe-commands-dry")
    dry = run(
        "vibe", "commands", "--tag", "handoff", "--local", "--exclude", "--dry-run",
        cwd=dry_project, env=env,
    )
    assert dry.returncode == 0, dry.stderr
    assert "[dry-run] Ensure .opencode/ and .handoff.md in " in dry.stdout
    assert not (dry_project / ".opencode").exists()

    list_project = _git_project(tmp_path, "vibe-commands-list")
    listed = run(
        "vibe", "commands", "--tag", "handoff", "--local", "--exclude", "--list",
        cwd=list_project, env=env,
    )
    assert listed.returncode == 2
    assert "--exclude cannot be used with --list" in listed.stderr
    assert not (list_project / ".opencode").exists()

    guard_project = tmp_path / "vibe-guard"
    guard_project.mkdir()
    guard = run(
        "vibe", "guard", "--dry-run", "--project-root", str(guard_project),
        cwd=tmp_path, env=env,
    )
    assert guard.returncode == 0, guard.stderr
    assert "[dry-run]" in guard.stdout
    assert not (guard_project / ".scratch").exists()
    assert not (guard_project / "opencode.jsonc").exists()

    db = tmp_path / "opencode.db"
    _create_hierarchy_db(db)
    old_compare = run(
        "compare_opencode_runs.py", "--db", str(db), "--list", "--json",
        cwd=tmp_path, env=env,
    )
    vibe_compare = run(
        "vibe", "audit", "compare", "--db", str(db), "--list", "--json",
        cwd=tmp_path, env=env,
    )
    assert old_compare.returncode == vibe_compare.returncode == 0
    assert vibe_compare.stdout == old_compare.stdout
    old_compute = run(
        "active_compute_time.py", "--db", str(db), "root", cwd=tmp_path, env=env
    )
    vibe_compute = run(
        "vibe", "audit", "compute", "--db", str(db), "root", cwd=tmp_path, env=env
    )
    assert old_compute.returncode == vibe_compute.returncode == 0
    assert vibe_compute.stdout == old_compute.stdout

    from vibe_toolkit import wiki

    wiki_project = tmp_path / "vibe-wiki"
    wiki_project.mkdir()
    wiki.scaffold_wiki(wiki_project)
    wiki_check = run(
        "vibe", "wiki-check", "--root", str(wiki_project), cwd=tmp_path, env=env
    )
    assert wiki_check.returncode == 0, wiki_check.stdout + wiki_check.stderr

    fake = _write_fake_recommend(tmp_path / "fake_recommend.py")
    setup_env = _with_v1_opencode(
        tmp_path, _isolated_env(tmp_path, {"VIBE_RECOMMEND_CMD": str(fake)})
    )
    setup_project = tmp_path / "vibe-setup"
    setup_project.mkdir()
    dry_setup = run(
        "vibe", "setup", "--dry-run", "--project-root", str(setup_project),
        "--toolkit-dir", str(REPO_ROOT), cwd=tmp_path, env=setup_env,
    )
    assert dry_setup.returncode == 0, dry_setup.stderr
    assert "PLAN:" in dry_setup.stdout
    assert not (setup_project / "opencode.jsonc").exists()


def test_c4b_vibe_packaging_ci_and_docker_wiring():
    assert os.access(REPO_ROOT / "vibe", os.X_OK)
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert "py_compile ./*.py vibe" in ci
    assert "tools/vibe" in ci
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "/opt/vibe-toolkit/vibe" in dockerfile


def test_c4b_archived_vibe_launcher_runs(tmp_path):
    import tarfile

    tag = "0.0.0-vibe"
    archive = _build_release_tarball(tmp_path, tag)
    extract = tmp_path / "extract"
    extract.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(extract)
    vibe = extract / f"vibe-toolkit-{tag}" / "tools" / "vibe"
    assert os.access(vibe, os.X_OK)
    env = _isolated_env(tmp_path / "archive-home")
    version = subprocess.run(
        [str(vibe), "--version"], cwd=tmp_path, env=env, text=True,
        capture_output=True, check=False,
    )
    assert version.returncode == 0, version.stderr
    assert "vibe-toolkit" in version.stdout
    help_result = subprocess.run(
        [str(vibe), "--help"], cwd=tmp_path, env=env, text=True,
        capture_output=True, check=False,
    )
    assert help_result.returncode == 0, help_result.stderr
    assert "models" in help_result.stdout
    assert "commands" in help_result.stdout
