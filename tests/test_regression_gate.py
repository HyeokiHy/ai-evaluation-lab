import json

import pytest

import regression_gate


def make_result(case_id, passed):
    return {
        "id": case_id,
        "expected": "delivery",
        "actual": "delivery" if passed else "unknown",
        "passed": passed,
    }


def run_gate(
    tmp_path, previous, current, previous_settings=None, current_settings=None
):
    """두 결과를 파일로 저장한 뒤 실제 명령과 같은 경로로 게이트를 실행합니다."""
    previous_path = tmp_path / "previous.json"
    current_path = tmp_path / "current.json"
    previous_path.write_text(
        json.dumps({"settings": previous_settings or {}, "results": previous}),
        encoding="utf-8",
    )
    current_path.write_text(
        json.dumps({"settings": current_settings or {}, "results": current}),
        encoding="utf-8",
    )

    return regression_gate.main(
        ["--previous", str(previous_path), "--current", str(current_path)]
    )


@pytest.fixture(autouse=True)
def no_step_summary(monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


@pytest.mark.parametrize(
    "previous, current, status, exit_code",
    [
        ([("A", True)], [("A", False)], "regression", 1),
        ([("A", True), ("B", True)], [("A", True)], "removed", 1),
        # 실패하던 케이스를 지워서 통과시키는 것도 막습니다.
        ([("A", True), ("B", False)], [("A", True)], "removed", 1),
        ([("A", False)], [("A", False)], "unchanged (known failure)", 0),
        ([("A", False)], [("A", True)], "recovered", 0),
        # 기준 결과에 없는 케이스는 이후에 깨져도 알 수 없으므로 막습니다.
        ([], [("A", True)], "new", 1),
        ([], [("A", False)], "new_failed", 1),
    ],
)
def test_exit_code_by_status(
    tmp_path, capsys, previous, current, status, exit_code
):
    result = run_gate(
        tmp_path,
        [make_result(*case) for case in previous],
        [make_result(*case) for case in current],
    )

    assert result == exit_code
    assert f"| {status} |" in capsys.readouterr().out


def test_improvement_does_not_hide_regression(tmp_path):
    """전체 통과 수가 같아도 나빠진 케이스가 있으면 실패해야 합니다."""
    previous = [make_result("A", True), make_result("B", False)]
    current = [make_result("A", False), make_result("B", True)]

    assert run_gate(tmp_path, previous, current) == 1


def test_report_is_written_to_step_summary(tmp_path, monkeypatch):
    summary_path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_path))

    run_gate(tmp_path, [make_result("A", True)], [make_result("A", False)])

    assert "| A | regression |" in summary_path.read_text(encoding="utf-8")


@pytest.mark.parametrize("key", ["expected", "input", "evaluator"])
def test_changed_case_is_blocked_even_if_it_passes(tmp_path, capsys, key):
    """분류기를 망가뜨리고 정답을 그에 맞춰 바꾸면 통과처럼 보입니다."""
    previous = [make_result("A", True)]
    current = [{**make_result("A", True), key: "바뀐 값"}]

    assert run_gate(tmp_path, previous, current) == 1
    assert "| A | changed |" in capsys.readouterr().out


def test_regression_is_reported_before_change(tmp_path, capsys):
    previous = [make_result("A", True)]
    current = [{**make_result("A", False), "expected": "refund"}]

    assert run_gate(tmp_path, previous, current) == 1
    assert "| A | regression |" in capsys.readouterr().out


def make_rated_results(rates):
    return [
        {**make_result(f"CASE-{index}", True), "pass_rate": rate}
        for index, rate in enumerate(rates)
    ]


@pytest.mark.parametrize(
    "weakened_cases, exit_code",
    [
        # 20개 케이스에서 각각 5번 중 1번 더 틀리면 평균은 1%p씩 떨어집니다.
        (0, 0),
        (1, 0),
        (4, 0),
        (5, 1),
        (6, 1),
        (20, 1),
    ],
)
def test_mean_pass_rate_drop_boundary(tmp_path, weakened_cases, exit_code):
    previous = make_rated_results([1.0] * 20)
    current = make_rated_results(
        [0.8] * weakened_cases + [1.0] * (20 - weakened_cases)
    )

    assert run_gate(tmp_path, previous, current) == exit_code


def test_single_weakened_case_is_shown_but_not_blocked(tmp_path, capsys):
    previous = make_rated_results([1.0] * 20)
    current = make_rated_results([0.8] + [1.0] * 19)

    assert run_gate(tmp_path, previous, current) == 0
    assert "| CASE-0 | weakened |" in capsys.readouterr().out


def test_loosened_settings_are_blocked(tmp_path, capsys):
    """합격 기준을 낮추면 점수는 그대로거나 오히려 좋아 보입니다."""
    results = [make_result("A", True)]

    assert (
        run_gate(
            tmp_path,
            results,
            results,
            previous_settings={"pass_threshold": 0.8},
            current_settings={"pass_threshold": 0.0},
        )
        == 1
    )
    assert "평가 기준이 바뀌었습니다" in capsys.readouterr().out


def test_update_baseline_shows_regression_before_saving(tmp_path, capsys):
    previous_path = tmp_path / "previous.json"
    current_path = tmp_path / "current.json"
    current = {
        "settings": {"runs": 5},
        "results": [make_result("A", False)],
    }
    previous_path.write_text(
        json.dumps({"results": [make_result("A", True)]}), encoding="utf-8"
    )
    current_path.write_text(json.dumps(current), encoding="utf-8")
    paths = ["--previous", str(previous_path), "--current", str(current_path)]

    assert regression_gate.main([*paths, "--update-baseline"]) == 0
    assert "| A | regression |" in capsys.readouterr().out
    assert json.loads(previous_path.read_text(encoding="utf-8")) == current
    assert regression_gate.main(paths) == 0


def test_missing_baseline_is_an_error(tmp_path):
    with pytest.raises(SystemExit) as error:
        regression_gate.main(["--previous", str(tmp_path / "none.json")])

    assert error.value.code != 0
