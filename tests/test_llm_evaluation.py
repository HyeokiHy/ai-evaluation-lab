import json
from types import SimpleNamespace

import pytest

import llm_evaluation
from llm_classifier import INTENTS, SYSTEM_PROMPT, parse_answer, prompt_fingerprint
from evaluation_runner import load_cases
from llm_evaluation import (
    evaluate_recording,
    find_stale,
    load_recording,
)
from llm_classifier import classify_with_llm
from record_llm_responses import count_calls, record, start_recording

CASE = {
    "id": "A",
    "type": "direct",
    "input": "택배가 안 와요",
    "expected": "delivery",
    "evaluator": "exact_match",
}


def make_recording(answers, **changes):
    return {
        "model": "test-model",
        "prompt_fingerprint": prompt_fingerprint(),
        "recorded_at": "2026-01-01T00:00:00+00:00",
        "runs": 5,
        "responses": [
            {"id": "A", "input": CASE["input"], "answers": answers},
        ],
        **changes,
    }


@pytest.mark.parametrize(
    "correct, passed",
    [(5, True), (4, True), (3, False), (0, False)],
)
def test_pass_threshold_boundary(correct, passed):
    answers = ["delivery"] * correct + ["unknown"] * (5 - correct)

    [result] = evaluate_recording(make_recording(answers), [CASE])

    assert result["pass_rate"] == correct / 5
    assert result["passed"] is passed


@pytest.mark.parametrize(
    "text, expected",
    [
        ('{"intent": "refund"}', "refund"),
        ('{"intent": "환불"}', "invalid"),
        ('{"answer": "refund"}', "invalid"),
        ("refund", "invalid"),
        ("", "invalid"),
        (None, "invalid"),
    ],
)
def test_parse_answer(text, expected):
    assert parse_answer(text) == expected


def test_fresh_recording_has_no_problem():
    assert find_stale(
        make_recording(["delivery"] * 5), [CASE], prompt_fingerprint()
    ) == []


@pytest.mark.parametrize(
    "recording, case",
    [
        (make_recording(["delivery"] * 5, prompt_fingerprint="old"), CASE),
        (make_recording(["delivery"] * 5), {**CASE, "input": "바뀐 문의"}),
        (make_recording(["delivery"] * 5), {**CASE, "id": "B"}),
        (make_recording(["delivery"] * 4), CASE),
    ],
    ids=["prompt_changed", "input_changed", "case_added", "answer_missing"],
)
def test_stale_recording_is_detected(recording, case):
    assert len(find_stale(recording, [case], prompt_fingerprint())) == 1


def test_prompt_does_not_contain_dataset_inputs():
    """프롬프트에 시험 문제가 들어가면 LLM 점수를 믿을 수 없습니다."""
    leaked = [case["id"] for case in load_cases() if case["input"] in SYSTEM_PROMPT]

    assert leaked == []


def test_committed_recording_matches_dataset():
    recording = load_recording()

    assert find_stale(recording, load_cases(), prompt_fingerprint()) == []
    assert {
        answer for item in recording["responses"] for answer in item["answers"]
    } <= {*INTENTS, "invalid"}


def test_main_fails_on_stale_recording(tmp_path, monkeypatch, capsys):
    path = tmp_path / "recording.json"
    path.write_text(json.dumps(make_recording([])), encoding="utf-8")
    monkeypatch.setattr(
        llm_evaluation, "load_recording", lambda: load_recording(path)
    )

    assert llm_evaluation.main() == 1
    assert "다시 실행" in capsys.readouterr().out


def make_client(generate_content):
    return SimpleNamespace(
        models=SimpleNamespace(generate_content=generate_content)
    )


def start(runs, previous=None):
    return start_recording(
        [CASE], runs, "test-model", prompt_fingerprint(), previous
    )


def always_delivery(**_):
    return SimpleNamespace(text='{"intent": "delivery"}')


def test_record_repeats_every_case_with_interval():
    waits = []
    recording = start(runs=5)

    record(
        make_client(always_delivery),
        classify_with_llm,
        recording,
        interval=6.5,
        save=lambda _: None,
        sleep=waits.append,
    )

    assert recording["responses"][0]["answers"] == ["delivery"] * 5
    assert waits == [6.5] * 4


def test_api_error_is_not_recorded_as_wrong_answer():
    def fail(**_):
        raise ConnectionError("api down")

    recording = start(runs=1)

    with pytest.raises(ConnectionError):
        record(
            make_client(fail),
            classify_with_llm,
            recording,
            interval=0,
            save=lambda _: None,
        )

    assert recording["responses"][0]["answers"] == []


def test_interrupted_recording_is_resumed():
    recording = start(runs=5, previous=make_recording(["refund"] * 2))

    record(
        make_client(always_delivery),
        classify_with_llm,
        recording,
        interval=0,
        save=lambda _: None,
    )

    assert recording["responses"][0]["answers"] == ["refund"] * 2 + ["delivery"] * 3


@pytest.mark.parametrize(
    "previous",
    [
        make_recording(["refund"] * 5),
        make_recording(["refund"] * 2, prompt_fingerprint="old"),
    ],
    ids=["already_complete", "prompt_changed"],
)
def test_recording_starts_over(previous):
    recording = start(runs=5, previous=previous)

    assert recording["responses"][0]["answers"] == []


def test_only_new_case_is_called():
    """케이스를 추가해도 이미 받은 응답은 다시 호출하지 않습니다."""
    previous = make_recording(["refund"] * 5)
    new_case = {**CASE, "id": "B", "input": "새 문의"}

    recording = start_recording(
        [CASE, new_case], 5, "test-model", prompt_fingerprint(), previous
    )
    old, new = recording["responses"]

    assert count_calls(recording) == 5
    assert old["answers"] == ["refund"] * 5
    assert old["recorded_at"] == previous["recorded_at"]
    assert new["answers"] == []
    assert new["recorded_at"] == recording["recorded_at"]


def test_changed_input_is_called_again():
    changed = {**CASE, "input": "바뀐 문의"}

    recording = start_recording(
        [changed],
        5,
        "test-model",
        prompt_fingerprint(),
        make_recording(["refund"] * 5),
    )

    assert count_calls(recording) == 5
