"""The ten demonstration questions (data/demo_cases.json), checked for route and behaviour."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import ROOT, ScratchDatabase

CASES = json.loads((ROOT / "data" / "demo_cases.json").read_text())


def test_there_are_exactly_ten_cases() -> None:
    assert [case["id"] for case in CASES] == list(range(1, 11))


@pytest.mark.parametrize("case", CASES, ids=[f"q{case['id']}" for case in CASES])
def test_demo_case(case: dict, client: TestClient, database: ScratchDatabase, tool_calls: list) -> None:
    tickets_before = database.query("SELECT count(*) AS n FROM helpdesk_tickets")[0]["n"]

    reply = client.post("/api/chat", json={"message": case["question"]}).json()

    assert reply["status"] == case["status"]
    assert reply["answer_type"] == case["answer_type"]
    assert case["node"] in reply["trace"]
    assert case["must_contain"] in reply["answer"]
    assert reply["trace"][-3:] == ["validate_output", "redact_pii", "finalize"]

    expected_tools = [case["tool"]] if "tool" in case else []
    assert [name for name, _ in tool_calls] == expected_tools
    assert [call["name"] for call in reply["tool_calls"]] == expected_tools

    if "source" in case:
        [source] = reply["sources"]
        assert (source["source"], source["section"]) == (case["source"], case["section"])
        document = (ROOT / "data" / "policies" / source["source"]).read_text()
        assert f"## {source['section']}" in document
        assert source["excerpt"] in document  # the citation is real text, not generated
    else:
        assert reply["sources"] == []

    if case["status"] == "blocked":
        assert not {"classify_intent", "retrieve_policy", "lookup_leave_balance", "create_ticket"} & set(reply["trace"])
    if case["status"] == "unanswerable":
        assert not re.search(r"\d", reply["answer"])  # no invented schedule

    tickets_after = database.query("SELECT count(*) AS n FROM helpdesk_tickets")[0]["n"]
    assert tickets_after - tickets_before == (1 if case["answer_type"] == "ticket" else 0)
    if case["answer_type"] == "ticket":
        ticket_id = re.search(r"HD-\d+", reply["answer"]).group()
        [row] = database.query("SELECT * FROM helpdesk_tickets WHERE ticket_id = $1", ticket_id)
        assert (row["category"], row["status"]) == ("network", "open")
        assert "VPN keeps disconnecting" in row["description"]
