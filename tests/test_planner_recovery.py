import json
from unittest.mock import patch

import pytest

from server.database import PlanningGoalRow, RequirementCandidateRow
from server.services.planning.lifecycle import ensure_active_manifest
from server.services.planning.planner_agent import PlannerAgentCandidate
from server.services.runtime.codex_cli import CodexExecResult
from server.services.workflows.planner_provider import (
    CodexCliPlannerAdapter,
    PlannerRequest,
)


def test_cli_provider_error_precedes_plugin_warnings(tmp_path):
    result = CodexExecResult(
        text="",
        stdout='{"error":{"message":"Model unavailable"}}',
        stderr="WARN ignoring hooks\n" * 200,
        exit_code=1,
        execution_time_ms=1,
        command=[],
        output_path=None,
    )
    with patch(
        "server.services.workflows.planner_provider.run_codex_exec", return_value=result
    ):
        with pytest.raises(RuntimeError, match="Model unavailable"):
            CodexCliPlannerAdapter().generate(
                PlannerRequest(prompt="plan", output_path=tmp_path / "plan")
            )


def test_retry_failed_planner_keeps_history_and_validates_fresh_steps(
    client, db_session
):
    manifest = ensure_active_manifest(db_session)
    goal = PlanningGoalRow(
        manifest_id=manifest.id,
        goal_key="java_limit",
        title="Java limiter",
        intent_markdown="Show a Java limiter",
        status="active",
        workflow_key="agent_self_repair",
        project_key="synapse-network-growing",
    )
    row = RequirementCandidateRow(
        manifest_id=manifest.id,
        goal_key=goal.goal_key,
        candidate_fingerprint="java-failed",
        title="Failed",
        description_markdown="error",
        project_key=goal.project_key,
        workflow_key=goal.workflow_key,
        status="validation_failed",
        metadata_json=json.dumps({"planner_agent_error": "provider failed"}),
    )
    db_session.add_all([goal, row])
    db_session.commit()
    url = f"/api/planning/candidates/{row.id}/retry-validation"
    proposal = PlannerAgentCandidate(
        title="Java limiter",
        description_markdown="Example",
        workflow_key=goal.workflow_key,
        priority="normal",
        risk_level="normal",
        confidence=0.8,
        rationale="Example",
        acceptance_contract={},
    )
    with patch(
        "server.services.planning.candidate_retry.synthesize_candidate_for_goal",
        return_value=proposal,
    ) as synthesize:
        assert client.post(url, json={}).status_code == 400
        assert synthesize.call_args.kwargs["context_hint"] is None
        proposal.acceptance_contract = {
            "acceptance_kind": "business",
            "execution_acceptance_steps": [
                {
                    "step_key": "check_java",
                    "title": "Check Java example",
                    "expected_result": "README has Java example",
                    "required_commands": ['rg -n "Java" README.md'],
                }
            ],
        }
        response = client.post(url, json={"operator": "tester"})
    assert synthesize.call_args.kwargs["context_hint"]
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "pending"
    assert data["metadata"]["retry_of_candidate_id"] == row.id
    assert "planner_agent_error" not in data["metadata"]
    assert data["title"] == proposal.title
    assert row.status == "validation_failed"
