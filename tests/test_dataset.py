from collections import Counter

from evaluation_runner import EVALUATORS, load_cases

INTENTS = {
    "refund",
    "delivery",
    "account",
    "change",
    "cancel",
    "unknown",
    "ambiguous",
}

TYPES = {
    "direct",
    "synonym",
    "distractor",
    "compound",
    "typo",
    "out_of_scope",
    "keyword_trap",
    "contrast",
}


def find_duplicates(values):
    return [value for value, count in Counter(values).items() if count > 1]


def test_ids_are_unique():
    """ID가 겹치면 회귀 비교에서 한 케이스가 다른 케이스를 가립니다."""
    assert find_duplicates(case["id"] for case in load_cases()) == []


def test_inputs_are_unique():
    assert find_duplicates(case["input"] for case in load_cases()) == []


def test_labels_are_valid():
    """정답의 오타는 분류기 실패처럼 보이므로 데이터셋 단계에서 잡습니다."""
    invalid = [
        case["id"]
        for case in load_cases()
        if case["expected"] not in INTENTS
        or case["type"] not in TYPES
        or case["evaluator"] not in EVALUATORS
    ]

    assert invalid == []


def test_every_intent_and_type_is_covered():
    cases = load_cases()

    assert {case["expected"] for case in cases} == INTENTS
    assert {case["type"] for case in cases} == TYPES


def test_contrast_cases_form_pairs_with_different_answers():
    pairs = {}

    for case in load_cases():
        assert ("pair" in case) == (case["type"] == "contrast")
        if "pair" in case:
            pairs.setdefault(case["pair"], []).append(case["expected"])

    for answers in pairs.values():
        assert len(answers) == 2
        assert answers[0] != answers[1]
