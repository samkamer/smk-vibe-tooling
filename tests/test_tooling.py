import importlib.util
import json
import os
import sqlite3
import stat
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
COMMAND_FILES = ["handoff.md", "resume.md", "handoff-auto.md", "resume-auto.md"]


def run(script, *args, cwd, env=None):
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
    )


def test_project_installer_dry_run_install_backup_and_exclude(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)

    result = run("setup-handoff.sh", "--dry-run", cwd=project)
    assert result.returncode == 0
    assert not (project / ".opencode").exists()

    result = run("setup-handoff.sh", cwd=project)
    assert result.returncode == 0, result.stderr
    for name in COMMAND_FILES:
        assert (project / ".opencode" / "commands" / name).read_bytes() == (
            REPO_ROOT / name
        ).read_bytes()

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
    for name in COMMAND_FILES:
        assert (command_dir / name).read_bytes() == (REPO_ROOT / name).read_bytes()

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
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
    }

    result = run("setup-global-model-choices.sh", "--strict", cwd=tmp_path, env=env)
    assert result.returncode != 0
    assert "template differs" in result.stderr.lower()
    assert target.read_text() == original

    target.write_text('{"agent": "not-an-object"}\n')
    result = run("setup-global-model-choices.sh", cwd=tmp_path, env=env)
    assert result.returncode != 0
    assert "incompatible" in result.stderr.lower()
    assert target.read_text() == '{"agent": "not-an-object"}\n'
