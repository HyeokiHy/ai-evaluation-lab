from evaluation_runner import summarize_by_type, summarize_pairs


def test_summarize_by_type_separates_weak_type():
    results = [
        {"type": "direct", "passed": True},
        {"type": "direct", "passed": True},
        {"type": "typo", "passed": False},
        {"type": "typo", "passed": True},
    ]

    assert summarize_by_type(results) == {
        "direct": {"total": 2, "passed": 2, "accuracy": 1.0},
        "typo": {"total": 2, "passed": 1, "accuracy": 0.5},
    }


def test_summarize_by_type_accepts_results_without_type():
    """유형이 없던 이전 결과 파일도 비교할 수 있어야 합니다."""
    assert summarize_by_type([{"passed": True}]) == {
        "unclassified": {"total": 1, "passed": 1, "accuracy": 1.0},
    }


def test_pair_passes_only_when_both_sentences_pass():
    results = [
        {"pair": "P1", "passed": True},
        {"pair": "P1", "passed": True},
        {"pair": "P2", "passed": True},
        {"pair": "P2", "passed": False},
        {"pair": "P3", "passed": False},
        {"pair": "P3", "passed": False},
        {"passed": True},
    ]

    assert summarize_pairs(results) == {"total": 3, "passed": 1}
