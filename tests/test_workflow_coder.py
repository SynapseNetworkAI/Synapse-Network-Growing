import json
import subprocess
from types import SimpleNamespace

import pytest

from server.services.workflows import coder


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/base.py").write_text("old\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-qm",
            "baseline",
        ],
        cwd=tmp_path,
        check=True,
    )
    policy = SimpleNamespace(
        root_path=str(tmp_path),
        project_key="demo",
        project_id=1,
        capability_matrix_json="{}",
        interrupt_policy_json="{}",
        allowed_write_globs_json='["src/**"]',
        forbidden_globs_json='["src/private/**"]',
    )
    monkeypatch.setattr(
        coder, "resolve_project_policies_for_target", lambda *a, **k: [policy]
    )
    req = SimpleNamespace(
        target_project_path=str(tmp_path),
        project_key="demo",
        project_id=1,
        title="demo",
        description_markdown="Add example",
    )
    return SimpleNamespace(requirement=req, db=None, blackboard={}, policy=policy)


def answer(monkeypatch, files, code=0):
    def generate(**kwargs):
        assert kwargs["sandbox_mode"] == "read-only"
        assert "burst" in kwargs["prompt"]
        return SimpleNamespace(
            exit_code=code, text=json.dumps({"files": files}), thread_id="test"
        )

    monkeypatch.setattr(coder, "run_codex_exec", generate)


def test_real_diff_and_retry(workspace, monkeypatch):
    root = workspace.requirement.target_project_path
    answer(monkeypatch, [{"path": "src/example.py", "content": "first\n"}])
    patch = coder.generate_patch(workspace, [{"title": "burst"}])
    assert patch["added_files"] == ["src/example.py"]
    assert not patch["planned_change_only"]
    workspace.blackboard.update(
        patch_result=patch,
        verification={
            "command_results": [
                {"command": "burst", "exit_code": 4, "stderr_excerpt": "missing"}
            ]
        },
    )
    answer(
        monkeypatch,
        [
            {"path": "src/example.py", "content": "second\n"},
            {"path": "src/base.py", "content": "changed\n"},
        ],
    )
    result = coder.generate_patch(workspace, [])
    assert result["modified_files"] == ["src/base.py"]
    assert result["changed_files_count"] == 2
    assert (coder.Path(root) / "src/example.py").read_text() == "second\n"


@pytest.mark.parametrize(
    "path", ["../escape", "/tmp/escape", "src/private/key", "src/.env", "src/base.py"]
)
def test_reject_unsafe_or_unchanged(workspace, monkeypatch, path):
    answer(monkeypatch, [{"path": path, "content": "old\n"}])
    with pytest.raises(ValueError):
        coder.generate_patch(workspace, [{"title": "burst"}])


def test_cli_failure_and_local_changes(workspace, monkeypatch, tmp_path):
    answer(monkeypatch, [{"path": "src/base.py", "content": "replace"}], 1)
    with pytest.raises(ValueError):
        coder.generate_patch(workspace, [{"title": "burst"}])
    (tmp_path / "src/base.py").write_text("user")
    answer(monkeypatch, [{"path": "src/base.py", "content": "replace"}])
    with pytest.raises(ValueError):
        coder.generate_patch(workspace, [{"title": "burst"}])
    assert (tmp_path / "src/base.py").read_text() == "user"


def test_policy_denial_blocks_before_generation(workspace, monkeypatch):
    workspace.policy.capability_matrix_json = '{"git_write":false}'
    monkeypatch.setattr(
        coder, "run_codex_exec", lambda **kw: pytest.fail("unexpected call")
    )
    with pytest.raises(ValueError, match="git_write"):
        coder.generate_patch(workspace, [])


def test_retry_preserves_manual_edits(workspace, monkeypatch, tmp_path):
    answer(monkeypatch, [{"path": "src/demo.py", "content": "first"}])
    result = coder.generate_patch(workspace, [{"title": "burst"}])
    workspace.blackboard["patch_result"] = result
    path = tmp_path / "src/demo.py"
    path.write_text("human edit")
    with pytest.raises(ValueError, match="outside this run"):
        coder.generate_patch(workspace, [])
    assert path.read_text() == "human edit"
