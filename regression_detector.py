def detect_status(previous_passed: bool, current_passed: bool) -> str:
    if previous_passed and not current_passed:
        return "regression"

    if not previous_passed and current_passed:
        return "recovered"

    return "unchanged"

def is_case_changed(previous, current):
    """정답이나 문의가 바뀐 케이스는 이전 결과와 비교할 수 없습니다."""
    return any(
        previous.get(key) != current.get(key)
        for key in ("input", "expected", "evaluator")
    )

def is_weakened(previous, current):
    """여러 번 돌린 결과에서 맞힌 비율이 떨어졌는지 봅니다."""
    if "pass_rate" not in previous or "pass_rate" not in current:
        return False

    return current["pass_rate"] < previous["pass_rate"]

def compare_results(previous_results, current_results):
    comparison = []

    previous_map = {
        result["id"]: result
        for result in previous_results
    }

    current_map = {
        result["id"]: result
        for result in current_results
    }

    for current in current_results:
        current_id = current["id"]

        if current_id not in previous_map:
            comparison.append(
                {
                    "id": current_id,
                    "status": "new" if current["passed"] else "new_failed",
                }
            )
            continue

        previous = previous_map[current_id]

        status = detect_status(
                previous["passed"],
                current["passed"],
        )

        if status != "regression" and is_case_changed(previous, current):
            status = "changed"
        elif status == "unchanged" and is_weakened(previous, current):
            status = "weakened"

        comparison.append(
            {
                "id": current_id,
                "status": status,
            }
        )

    for previous_id in previous_results:
        previous_id = previous_id["id"]

        if previous_id not in current_map:
            comparison.append(
                {
                    "id": previous_id,
                    "status": "removed",
                }
            )

    return comparison
