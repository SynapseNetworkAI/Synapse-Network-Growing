from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event

import pytest
from fastapi.testclient import TestClient

from server.database import (
    HumanGateRequestRow,
    RequirementRow,
    WorkflowRunRow,
    WorkflowStateEventRow,
)
from server.main import app
from server.services.workflows import declarative, gate_retry_worker


@pytest.fixture
def gate_case(db_session, monkeypatch):
    for key in [
        "LARK_REQUIREMENT_WEBHOOK_URL",
        "LARK_ALERT_WEBHOOK_URL",
        "LARK_APPROVAL_WEBHOOK_URL",
    ]:
        monkeypatch.setattr(declarative.config, key, "")
    requirement = RequirementRow(
        title="Retry", description_markdown="Retry a failed check", status="blocked"
    )
    db_session.add(requirement)
    db_session.flush()
    run = WorkflowRunRow(
        requirement_id=requirement.id,
        workflow_key="agent_self_repair",
        current_state="awaiting_operator",
        status="awaiting_operator",
    )
    db_session.add(run)
    db_session.flush()
    gate = HumanGateRequestRow(
        workflow_run_id=run.id, state_key="awaiting_operator", status="pending"
    )
    db_session.add_all(
        [
            gate,
            WorkflowStateEventRow(
                workflow_run_id=run.id,
                from_state="verify",
                to_state="awaiting_operator",
            ),
        ]
    )
    db_session.commit()
    return run.id, gate.id


def decide(ids, decision="continue_retry"):
    run_id, gate_id = ids
    return TestClient(app).post(
        f"/api/workflows/runs/{run_id}/human-gates/{gate_id}/decide",
        json={"decision": decision},
    )


def test_concurrent_gate_requests_and_duplicate_workers(
    gate_case, db_session, monkeypatch
):
    jobs = []
    monkeypatch.setattr(
        gate_retry_worker, "submit_retry", lambda *args: jobs.append(args)
    )
    barrier = Barrier(2)

    def request():
        barrier.wait(timeout=5)
        return decide(gate_case)

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: request(), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 202]
    assert len(jobs) == 1
    assert all(r.json()["pending_human_gate_count"] == 0 for r in responses)
    assert decide(gate_case, "reject").status_code == 409
    assert decide((gate_case[0] + 999, gate_case[1])).status_code == 404
    assert len(jobs) == 1
    assert (
        db_session.query(WorkflowStateEventRow)
        .filter_by(event_type="human_gate_decision")
        .count()
        == 1
    )
    entered = Event()
    release = Event()
    calls = []

    def runner(db, *, workflow_run, **kwargs):
        calls.append(workflow_run.id)
        entered.set()
        assert release.wait(8)
        workflow_run.status = workflow_run.current_state = "awaiting_ci"

    monkeypatch.setattr(declarative, "run_workflow_state_machine", runner)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(gate_retry_worker.run_retry, *jobs[0])
        try:
            assert entered.wait(5)
            pool.submit(gate_retry_worker.run_retry, *jobs[0]).result(timeout=3)
            replay = decide(gate_case)
            assert replay.status_code == 200
            assert replay.json()["status"] == "running"
        finally:
            release.set()
        first.result(timeout=5)
    assert calls == [gate_case[0]]
    assert decide(gate_case).json()["status"] == "awaiting_ci"
    assert len(jobs) == 1


def test_returns_accepted_before_runner_finishes(gate_case, monkeypatch):
    entered, release, done = Event(), Event(), Event()

    def runner(db, *, workflow_run, **kwargs):
        entered.set()
        release.wait(8)
        workflow_run.status = "succeeded"

    monkeypatch.setattr(declarative, "run_workflow_state_machine", runner)
    original = gate_retry_worker.run_retry

    def wrapped(*args):
        try:
            original(*args)
        finally:
            done.set()

    monkeypatch.setattr(gate_retry_worker, "run_retry", wrapped)
    try:
        response = decide(gate_case)
        assert response.status_code == 202
        assert response.json()["resume_status"] == "queued"
        assert entered.wait(4) and not done.is_set()
    finally:
        release.set()
        done.wait(6)
    assert decide(gate_case).json()["status"] == "succeeded"


def test_queued_restart_and_runner_failure(gate_case, monkeypatch):
    jobs = []
    monkeypatch.setattr(
        gate_retry_worker, "submit_retry", lambda *args: jobs.append(args)
    )
    assert decide(gate_case).status_code == 202
    jobs.clear()
    gate_retry_worker.recover_queued_retries()
    assert len(jobs) == 1

    def fail(*args, **kwargs):
        raise RuntimeError("worker unavailable")

    monkeypatch.setattr(declarative, "run_workflow_state_machine", fail)
    gate_retry_worker.run_retry(*jobs[0])
    assert decide(gate_case).json()["status"] == "failed"
    assert len(jobs) == 1


def test_actual_runner_publishes_checkpoints_and_keeps_one_decision(
    gate_case, monkeypatch
):
    jobs = []
    monkeypatch.setattr(
        gate_retry_worker, "submit_retry", lambda *args: jobs.append(args)
    )
    accepted = decide(gate_case)
    assert accepted.status_code == 202
    assert accepted.json()["operator_decision_summary"]["status_label"] == "已排队"
    observed = []

    def launch(command, env):
        with gate_retry_worker.SessionLocal() as reader:
            run = reader.get(WorkflowRunRow, gate_case[0])
            observed.append((run.status, run.current_state))

    monkeypatch.setattr(declarative, "_launch_final_regression_runner", launch)
    gate_retry_worker.run_retry(*jobs[0])
    assert observed == [("running", "start_final_regression")]
    result = decide(gate_case).json()
    assert result["status"] == "awaiting_ci"
    assert len(result["blackboard"]["human_gate_decisions"]) == 1
    assert result["operator_decision_summary"]["status_tone"] == "running"
    assert len(jobs) == 1


def test_queued_run_cancelled_before_claim_is_not_started(
    gate_case, db_session, monkeypatch
):
    jobs = []
    monkeypatch.setattr(
        gate_retry_worker, "submit_retry", lambda *args: jobs.append(args)
    )
    assert decide(gate_case).status_code == 202
    run = db_session.get(WorkflowRunRow, gate_case[0])
    run.status = "cancelled"
    db_session.commit()
    monkeypatch.setattr(
        declarative,
        "run_workflow_state_machine",
        lambda *a, **kw: pytest.fail("cancelled run restarted"),
    )
    gate_retry_worker.run_retry(*jobs[0])
    assert decide(gate_case).json()["status"] == "cancelled"


@pytest.mark.parametrize("outcome", ["verification_only", "code_delivery"])
def test_timed_out_ci_retries_only_regression_then_consumes_fresh_marker(
    gate_case, db_session, monkeypatch, tmp_path, client, outcome
):
    from server.services.scheduling.recurring_workflows import _ci_status_sweep

    run_id, old_gate_id = gate_case
    run = db_session.get(WorkflowRunRow, run_id)
    gate = db_session.get(HumanGateRequestRow, old_gate_id)
    gate.status, gate.decision = "decided", "continue_retry"
    old_marker = tmp_path / "failed.exit_code"
    old_marker.write_text("124\n")
    run.current_state = run.status = "awaiting_ci"
    run.requirement.active_workflow_run_id = run.id
    declarative._persist_blackboard(
        db_session,
        run,
        "awaiting_ci",
        {
            "current_state": "awaiting_ci",
            "ci": {"ci_exit_code_path": str(old_marker)},
            "acceptance": {"expected_outcome": outcome},
            "verification": {"status": "passed"},
            "patch_result": {"changed_files_count": 2},
        },
    )
    db_session.commit()
    assert _ci_status_sweep(db_session)["processed_count"] == 1
    retry_gate = db_session.query(HumanGateRequestRow).filter_by(status="pending").one()
    assert retry_gate.gate_type == "ci_final_regression_failed"
    url = f"/api/workflows/runs/{run_id}"
    decision = client.get(url).json()["operator_decision_summary"]
    assert decision["status_label"] == "回归超时"
    assert decision["root_cause_kind"] == "ci_failed"
    jobs = []
    monkeypatch.setattr(gate_retry_worker, "submit_retry", lambda *a: jobs.append(a))
    response = decide((run_id, retry_gate.id))
    assert response.status_code == 202
    assert response.json()["next_state"] == "start_final_regression"
    launches = []

    def launch(command, env):
        launches.append(command)
        marker = command[command.index("--exit-code-path") + 1]
        assert marker != str(old_marker)
        Path(marker).write_text("0\n")

    monkeypatch.setattr(declarative, "_launch_final_regression_runner", launch)
    monkeypatch.setattr(declarative.config, "PROJECT_ROOT", tmp_path)
    gate_retry_worker.run_retry(*jobs[0])
    db_session.expire_all()
    assert run.status == "awaiting_ci"
    assert len(launches) == 1
    assert run.requirement.attention_reason is None
    assert _ci_status_sweep(db_session)["processed_count"] == 1
    assert _ci_status_sweep(db_session)["processed_count"] == 0
    db_session.refresh(run)
    board = declarative.workflow_blackboard(run)
    assert board["ci"]["status"] == "passed"
    summary = client.get(url).json()["operator_decision_summary"]
    assert not summary["root_cause"]
    if outcome == "verification_only":
        assert run.status == "succeeded"
        assert run.requirement.status == "completed"
        assert not board["pr"]["created"]
    else:
        assert board["pr"]["created"]
        assert run.status == "awaiting_operator"
        assert run.requirement.status == "blocked"
        assert summary["status_label"] == "待审核"
        requirement = client.get(f"/api/requirements/{run.requirement_id}").json()
        active = requirement["active_workflow_run_summary"]
        assert active["delivery_pr_url"] == board["pr"]["url"]
        assert active["delivery_is_simulated"] is True
