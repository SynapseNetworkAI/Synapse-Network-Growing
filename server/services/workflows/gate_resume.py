from __future__ import annotations

from typing import Any, Mapping

from sqlalchemy.orm import Session

from server.database import HumanGateRequestRow, WorkflowRunRow, WorkflowStateEventRow


def previous_state_before_gate(
    db: Session, run: WorkflowRunRow, gate: HumanGateRequestRow, *, default_state: str
) -> str:
    # The CI sweep creates a gate outside the runner's transition loop.
    # Older events can refer to a previous patch attempt on the same run.
    if gate.gate_type == "ci_final_regression_failed":
        return "start_final_regression"
    gate_state = str(gate.state_key or "awaiting_operator")
    event = (
        db.query(WorkflowStateEventRow)
        .filter(
            WorkflowStateEventRow.workflow_run_id == int(run.id),
            WorkflowStateEventRow.to_state == gate_state,
            WorkflowStateEventRow.from_state.isnot(None),
            WorkflowStateEventRow.from_state != gate_state,
        )
        .order_by(WorkflowStateEventRow.id.desc())
        .first()
    )
    return (
        str(event.from_state)
        if event is not None and event.from_state
        else str(default_state)
    )


def _prepare_retry(db: Session, gate: HumanGateRequestRow, blackboard: dict[str, Any]):
    from server.services.workflows.declarative import (
        WorkflowRuntimeError,
        built_in_workflow_specs,
        _mark_requirement_for_run_decision,
        _persist_blackboard,
    )

    run = gate.workflow_run
    spec = built_in_workflow_specs().get(str(run.workflow_key or ""))
    if not isinstance(spec, Mapping):
        raise WorkflowRuntimeError(f"unknown workflow_key: {run.workflow_key}")
    retry_state = previous_state_before_gate(
        db,
        run,
        gate,
        default_state=str(spec.get("initial_state") or gate.state_key),
    )
    blackboard["current_state"] = retry_state
    run.current_state = retry_state
    run.status = "pending"
    run.resolution = "operator_continue_retry"
    run.completed_at = None
    if gate.gate_type == "ci_final_regression_failed" and run.requirement:
        run.requirement.attention_reason = None
    _mark_requirement_for_run_decision(run, status="executing")
    _persist_blackboard(db, run, retry_state, blackboard)
    db.flush()
    return spec


def queue_retry(db: Session, gate: HumanGateRequestRow, blackboard: dict[str, Any]):
    _prepare_retry(db, gate, blackboard)
    run = gate.workflow_run
    run.resolution = f"gate-retry:{gate.id}"
    return {
        "resume_attempted": True,
        "resume_status": "queued",
        "next_state": run.current_state,
        "workflow_status_after_resume": "pending",
        "created_gate_id": None,
    }


def resume_inline(
    db: Session,
    gate: HumanGateRequestRow,
    blackboard: dict[str, Any],
    result: dict[str, Any],
) -> None:
    from server.services.workflows.declarative import (
        run_workflow_state_machine,
        default_atom_registry,
        _mark_requirement_for_run_decision,
    )

    run = gate.workflow_run
    spec = _prepare_retry(db, gate, blackboard)
    before_gate_ids = {
        int(row.id)
        for row in db.query(HumanGateRequestRow.id)
        .filter(HumanGateRequestRow.workflow_run_id == int(run.id))
        .all()
    }
    run_workflow_state_machine(
        db,
        workflow_run=run,
        spec=spec,
        registry=default_atom_registry(),
        initial_blackboard=blackboard,
    )
    if run.status == "succeeded":
        _mark_requirement_for_run_decision(run, status="completed")
    elif run.status == "awaiting_operator":
        _mark_requirement_for_run_decision(run, status="awaiting_operator")
    new_gate = (
        db.query(HumanGateRequestRow)
        .filter(
            HumanGateRequestRow.workflow_run_id == int(run.id),
            HumanGateRequestRow.status == "pending",
        )
        .order_by(HumanGateRequestRow.id.desc())
        .first()
    )
    created_gate_id = (
        int(new_gate.id)
        if new_gate is not None and int(new_gate.id) not in before_gate_ids
        else None
    )
    result.update(
        {
            "resume_status": "resumed",
            "workflow_status_after_resume": str(run.status or ""),
            "next_state": str(run.current_state or ""),
            "created_gate_id": created_gate_id,
        }
    )
