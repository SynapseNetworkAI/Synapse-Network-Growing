"""Durable gate retry handoff. A claimed job must never be started a second time."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from server.database import (
    HumanGateRequestRow,
    SessionLocal,
    WorkflowRunRow,
    WorkflowStateEventRow,
    utcnow,
)
from server.services.workflows import declarative as runner

logger = logging.getLogger("ops-dashboard.gate_retry")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="gate-retry")


def submit_retry(run_id: int, gate_id: int) -> None:
    _pool.submit(run_retry, run_id, gate_id)


def recover_queued_retries() -> None:
    """Only redispatch unclaimed decisions. Running jobs use existing stale-run review."""
    with SessionLocal() as db:
        rows = (
            db.query(WorkflowRunRow.id, WorkflowRunRow.resolution)
            .filter(
                WorkflowRunRow.status == "pending",
                WorkflowRunRow.resolution.like("gate-retry:%"),
            )
            .all()
        )
    for run_id, marker in rows:
        key = marker.partition(":")[2]
        if key.isdecimal():
            submit_retry(run_id, int(key))


def _claim_retry(db: Session, run_id: int, gate_id: int) -> WorkflowRunRow | None:
    run = (
        db.query(WorkflowRunRow)
        .filter_by(id=run_id, status="pending", resolution=f"gate-retry:{gate_id}")
        .with_for_update(skip_locked=True)
        .one_or_none()
    )
    if run is None:
        return None
    gate = db.get(HumanGateRequestRow, gate_id)
    if (
        not gate
        or gate.workflow_run_id != run_id
        or gate.status != "decided"
        or gate.decision != "continue_retry"
    ):
        raise ValueError("Invalid retry decision")
    run.status = "running"
    run.resolution = "operator_continue_retry"
    run.updated_at = utcnow()
    db.commit()
    return run


def _record_failure(db: Session, run_id: int, gate_id: int, exc: Exception) -> None:
    run = db.query(WorkflowRunRow).filter_by(id=run_id).with_for_update().one_or_none()
    if not run or run.status not in {"pending", "running"}:
        return
    board = runner.workflow_blackboard(run)
    decisions = board.get("human_gate_decisions") or []
    if not decisions or decisions[-1].get("gate_id") != gate_id:
        return
    run.status = "failed"
    run.resolution = "resume_failed"
    run.completed_at = utcnow()
    board["resume_error"] = type(exc).__name__
    runner._mark_requirement_for_run_decision(run, status="failed")
    runner._persist_blackboard(db, run, run.current_state, board)
    db.add(
        WorkflowStateEventRow(
            workflow_run_id=run_id,
            event_type="gate_retry_failed",
            from_state=run.current_state,
            to_state=run.current_state,
            condition=type(exc).__name__,
        )
    )
    db.commit()


def run_retry(run_id: int, gate_id: int) -> None:
    with SessionLocal() as db:
        try:
            run = _claim_retry(db, run_id, gate_id)
            if run is None:
                return
            runner.run_workflow_state_machine(
                db,
                workflow_run=run,
                spec=runner.built_in_workflow_specs()[run.workflow_key],
                registry=runner.default_atom_registry(),
                commit_progress=True,
            )
            if run.status in {"succeeded", "awaiting_operator", "failed"}:
                runner._mark_requirement_for_run_decision(
                    run, status="completed" if run.status == "succeeded" else run.status
                )
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.exception("gate_retry_failed run=%s gate=%s", run_id, gate_id)
            _record_failure(db, run_id, gate_id, exc)
