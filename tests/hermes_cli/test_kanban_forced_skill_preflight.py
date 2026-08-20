"""Regression tests for Kanban forced-skill dispatcher preflight."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hermes_cli import kanban_db as kb


@pytest.fixture
def kanban_home(tmp_path, monkeypatch):
    """Isolated HERMES_HOME with an empty kanban DB and profile root."""
    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.delenv("HERMES_KANBAN_DB", raising=False)
    monkeypatch.delenv("HERMES_KANBAN_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    kb.init_db()
    return home


def _profile(home: Path, name: str, *, external_dirs: list[Path] | None = None) -> Path:
    profile_home = home / "profiles" / name
    (profile_home / "skills").mkdir(parents=True, exist_ok=True)
    if external_dirs is not None:
        profile_home.joinpath("config.yaml").write_text(
            "skills:\n"
            + "  external_dirs:\n"
            + "".join(f"    - {path}\n" for path in external_dirs),
            encoding="utf-8",
        )
    return profile_home


def _skill(root: Path, name: str) -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_dir.joinpath("SKILL.md").write_text(
        f"---\nname: {name}\ndescription: test skill\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return skill_dir


def _event_payload(conn, task_id: str, kind: str) -> dict:
    row = conn.execute(
        "SELECT payload FROM task_events WHERE task_id = ? AND kind = ? ORDER BY id DESC LIMIT 1",
        (task_id, kind),
    ).fetchone()
    assert row is not None
    return json.loads(row["payload"])


def test_missing_forced_skill_blocks_before_claim_or_spawn(kanban_home):
    _profile(kanban_home, "worker")
    calls = []

    def fake_spawn(task, workspace, board=None):
        calls.append(task.id)
        return 123

    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="needs missing skill",
            assignee="worker",
            skills=["missing-skill"],
        )
        res = kb.dispatch_once(conn, spawn_fn=fake_spawn, failure_limit=5)
        task = kb.get_task(conn, tid)
        assert task is not None
        payload = _event_payload(conn, tid, "forced_skill_preflight_failed")
        blocked = _event_payload(conn, tid, "blocked")
        runs = conn.execute(
            "SELECT outcome, summary, error, metadata FROM task_runs WHERE task_id = ?",
            (tid,),
        ).fetchall()

    assert calls == []
    assert res.forced_skill_preflight_failed == [tid]
    assert not res.spawned
    assert task.status == "blocked"
    assert task.claim_lock is None
    assert task.worker_pid is None
    assert task.consecutive_failures == 0
    assert payload["task_id"] == tid
    assert payload["profile"] == "worker"
    assert payload["requested_skills"] == ["missing-skill"]
    assert payload["missing_skills"] == ["missing-skill"]
    assert payload["hermes_home"] == str(kanban_home / "profiles" / "worker")
    assert str(kanban_home / "profiles" / "worker" / "skills") in payload["searched_roots"]
    assert "hiringcafe-apply" not in json.dumps(payload)
    assert "hermes -p worker skills list" in payload["remediation_hint"]
    assert "missing-skill" in blocked["reason"]
    assert len(runs) == 1
    assert runs[0]["outcome"] == "blocked"
    assert runs[0]["error"] is None


def test_one_missing_forced_skill_blocks_even_when_another_is_visible(kanban_home):
    _profile(kanban_home, "worker")
    _skill(kanban_home / "profiles" / "worker" / "skills", "visible-skill")
    spawned = []

    def fake_spawn(task, workspace, board=None):
        spawned.append(task.id)
        return 123

    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="partial skill visibility",
            assignee="worker",
            skills=["visible-skill", "missing-skill"],
        )
        res = kb.dispatch_once(conn, spawn_fn=fake_spawn)
        task = kb.get_task(conn, tid)
        assert task is not None
        payload = _event_payload(conn, tid, "forced_skill_preflight_failed")

    assert spawned == []
    assert res.forced_skill_preflight_failed == [tid]
    assert task.status == "blocked"
    assert payload["requested_skills"] == ["visible-skill", "missing-skill"]
    assert payload["missing_skills"] == ["missing-skill"]


def test_target_profile_external_dirs_make_forced_skill_spawnable(kanban_home, tmp_path):
    shared = tmp_path / "shared-skills"
    _skill(shared, "shared-skill")
    _profile(kanban_home, "worker", external_dirs=[shared])
    spawned = []

    def fake_spawn(task, workspace, board=None):
        spawned.append((task.id, task.skills))
        return 123

    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="needs shared skill",
            assignee="worker",
            skills=["shared-skill"],
        )
        res = kb.dispatch_once(conn, spawn_fn=fake_spawn)
        task = kb.get_task(conn, tid)
        assert task is not None

    assert res.forced_skill_preflight_failed == []
    assert spawned == [(tid, ["shared-skill"])]
    assert res.spawned[0][0] == tid
    assert task.status == "running"


def test_dispatcher_profile_visibility_is_insufficient_for_target_profile(kanban_home):
    # The dispatcher/default profile can see this skill, but the target profile cannot.
    _skill(kanban_home / "skills", "dispatcher-only")
    _profile(kanban_home, "worker")
    spawned = []

    def fake_spawn(task, workspace, board=None):
        spawned.append(task.id)
        return 123

    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="dispatcher-only is not enough",
            assignee="worker",
            skills=["dispatcher-only"],
        )
        res = kb.dispatch_once(conn, spawn_fn=fake_spawn)
        task = kb.get_task(conn, tid)
        assert task is not None
        payload = _event_payload(conn, tid, "forced_skill_preflight_failed")

    assert spawned == []
    assert res.forced_skill_preflight_failed == [tid]
    assert task.status == "blocked"
    assert str(kanban_home / "skills") not in payload["searched_roots"]
    assert payload["missing_skills"] == ["dispatcher-only"]


def test_review_forced_skill_preflight_runs_before_review_claim(kanban_home):
    _profile(kanban_home, "reviewer")
    spawned = []

    def fake_spawn(task, workspace, board=None):
        spawned.append(task.id)
        return 123

    with kb.connect() as conn:
        tid = kb.create_task(conn, title="review needs sdlc", assignee="reviewer")
        conn.execute("UPDATE tasks SET status = 'review' WHERE id = ?", (tid,))
        res = kb.dispatch_once(conn, spawn_fn=fake_spawn)
        task = kb.get_task(conn, tid)
        assert task is not None
        payload = _event_payload(conn, tid, "forced_skill_preflight_failed")

    assert spawned == []
    assert res.forced_skill_preflight_failed == [tid]
    assert task.status == "blocked"
    assert task.current_run_id is None
    assert payload["requested_skills"] == ["sdlc-review"]
    assert payload["missing_skills"] == ["sdlc-review"]
