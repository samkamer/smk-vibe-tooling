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
