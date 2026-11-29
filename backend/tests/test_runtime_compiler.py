from pathlib import Path
import json

import pytest

from app.runtime_compiler import UnsupportedPlan, compile_plan

CASES = json.loads((Path(__file__).parent / "compiler_cases.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_compiler_supported_operations_and_evidence(case):
    if case["outcome"] != "supported":
        with pytest.raises(UnsupportedPlan) as error:
            compile_plan(case["prompt"])
        assert error.value.status == case["outcome"]
        return
    plan = compile_plan(case["prompt"])
    prior = set()
    assert [node["id"] for node in plan["operations"]] == case["operations"]
    for node in plan["operations"]:
        assert set(node["dependsOn"]) <= prior
        assert set(node["inputSchemas"]) == set(node["inputs"])
        assert node["outputSchema"]
        assert node["source"] == case["evidence"][node["id"]]
        assert node["approval"] is (node["id"] == "crm")
        prior.add(node["id"])
