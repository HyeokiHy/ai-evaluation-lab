import json

import pytest

import judge_evaluation
from judge_evaluation import (
    evaluate_judge,
    load_answers,
    load_judge_inputs,
    majority_verdict,
    summarize_agreement,
)
from llm_evaluation import find_stale, load_recording
from llm_judge import (
    JUDGE_PROMPT,
    VERDICTS,
    build_input,
    parse_verdict,
    prompt_fingerprint,
)


def votes(passes, fails, invalid=0):
    verdicts = ["pass"] * passes + ["fail"] * fails + ["invalid"] * invalid
    return [{"verdict": verdict, "reason": verdict} for verdict in verdicts]


def make_results(pairs):
    return [{"expected": human, "actual": judge} for human, judge in pairs]


@pytest.mark.parametrize(
    "answers, expected",
    [
        (votes(5, 0), "pass"),
        (votes(3, 2), "pass"),
        (votes(2, 3), "fail"),
        # 확신이 없으면 통과시키지 않습니다.
        (votes(2, 2), "fail"),
        (votes(2, 0, invalid=3), "fail"),
    ],
)
def test_majority_verdict(answers, expected):
    assert majority_verdict(answers) == expected


@pytest.mark.parametrize(
    "text, verdict",
    [
        ('{"reason": "좋음", "verdict": "pass"}', "pass"),
        ('{"reason": "틀림", "verdict": "fail"}', "fail"),
        ('{"reason": "좋음", "verdict": "good"}', "invalid"),
        ('{"verdict": "pass"}', "invalid"),
        ("pass", "invalid"),
        (None, "invalid"),
    ],
)
def test_parse_verdict(text, verdict):
    assert parse_verdict(text)["verdict"] == verdict


def test_summary_separates_two_kinds_of_error():
    summary = summarize_agreement(
        make_results(
            [("pass", "pass")] * 4
            + [("fail", "fail")] * 3
            + [("fail", "pass")] * 2
            + [("pass", "fail")] * 1
        )
    )

    assert summary["agreed"] == 7
    assert (summary["false_pass"], summary["human_fail"]) == (2, 5)
    assert (summary["false_fail"], summary["human_pass"]) == (1, 5)
    assert summary["kappa"] == pytest.approx(0.4)


def test_judge_that_passes_everything_gets_zero_kappa():
    """일치율은 90%지만 나쁜 답변을 하나도 못 잡는 채점자입니다."""
    summary = summarize_agreement(
        make_results([("pass", "pass")] * 9 + [("fail", "pass")])
    )

    assert summary["agreement"] == 0.9
    assert summary["kappa"] == 0
    assert summary["false_pass"] == summary["human_fail"] == 1


def test_judge_does_not_see_human_scores():
    case = {
        "id": "A",
        "question": "질문",
        "answer": "답변",
        "human": {"initial": "fail", "final": "fail", "reason": "사람의 이유"},
    }

    assert build_input(case) == "고객 문의: 질문\n상담 답변: 답변"


def test_prompt_does_not_contain_dataset_answers():
    leaked = [
        case["id"]
        for case in load_answers()
        if case["question"] in JUDGE_PROMPT or case["answer"] in JUDGE_PROMPT
    ]

    assert leaked == []


def test_dataset_is_valid():
    cases = load_answers()

    assert len({case["id"] for case in cases}) == len(cases)
    for case in cases:
        assert case["human"]["initial"] in VERDICTS
        assert case["human"]["final"] in VERDICTS
        if case["human"]["initial"] != case["human"]["final"]:
            assert case["human"]["final"] == "pass" or case["human"]["reason"]


def test_committed_recording_matches_dataset():
    recording = load_recording(judge_evaluation.RECORDING_PATH)

    assert find_stale(recording, load_judge_inputs(), prompt_fingerprint()) == []


def test_evaluate_judge_uses_final_human_score():
    case = {
        "id": "A",
        "question": "질문",
        "answer": "답변",
        "human": {"initial": "pass", "final": "fail", "reason": "다시 확인함"},
    }
    recording = {"responses": [{"id": "A", "answers": votes(0, 5)}]}

    [result] = evaluate_judge(recording, [case])

    assert result["passed"] is True
    assert json.loads(json.dumps(result))["human_reason"] == "다시 확인함"
