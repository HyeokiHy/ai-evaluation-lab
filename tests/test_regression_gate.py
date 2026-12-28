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


def run_gate(tmp_path, previous, current):
    """두 결과를 파일로 저장한 뒤 실제 명령과 같은 경로로 게이트를 실행합니다."""
    previous_path = tmp_path / "previous.json"
    current_path = tmp_path / "current.json"
    previous_path.write_text(json.dumps({"results": previous}), encoding="utf-8")
    current_path.write_text(json.dumps({"results": current}), encoding="utf-8")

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
        ([], [("A", True)], "new", 0),
        ([], [("A", False)], "new_failed", 0),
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
