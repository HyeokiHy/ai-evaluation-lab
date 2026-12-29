import json
from pathlib import Path

import pytest

from intent_classifier import classify_intent

def load_cases():
    dataset_path = (
        Path(__file__).resolve().parents[1]
        /"datasets"
        /"intent_cases.json"
    )

    with open(dataset_path, encoding="utf-8") as file:
        return json.load(file)

def load_baseline_passed_ids():
    baseline_path = (
        Path(__file__).resolve().parents[1]
        / "baselines"
        / "intent_baseline.json"
    )

    with open(baseline_path, encoding="utf-8") as file:
        return {
            result["id"]
            for result in json.load(file)["results"]
            if result["passed"]
        }

def build_params():
    """
    기준 결과에서 통과한 케이스만 반드시 통과해야 합니다.

    알려진 실패와 새 케이스의 실패는 xfail로 표시하고,
    regression_gate.py의 리포트에서 따로 보여줍니다.
    """
    passed_ids = load_baseline_passed_ids()

    return [
        pytest.param(
            case,
            id=case["id"],
            marks=()
            if case["id"] in passed_ids
            else pytest.mark.xfail(reason="기준 결과에서 통과한 적 없는 케이스"),
        )
        for case in load_cases()
    ]

@pytest.mark.parametrize("case", build_params())
def test_classify_intent(case):
    actual = classify_intent(case["input"])

    assert actual == case["expected"]
