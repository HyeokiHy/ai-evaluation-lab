import argparse
import json
import os
import sys
from pathlib import Path

from evaluation_runner import run_evaluation, summarize_by_type
from regression_detector import compare_results

BASELINE_PATH = (
    Path(__file__).resolve().parent
    / "baselines"
    / "intent_baseline.json"
)

# 이 상태가 하나라도 있으면 CI를 실패시킵니다.
BLOCKING_STATUSES = {"regression", "removed"}


def load_results(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)["results"]


def save_baseline(results, path=BASELINE_PATH):
    path.parent.mkdir(exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        json.dump({"results": results}, file, ensure_ascii=False, indent=2)
        file.write("\n")


def find_blocking(comparison):
    return [
        item
        for item in comparison
        if item["status"] in BLOCKING_STATUSES
    ]


def build_report(previous_results, current_results, comparison):
    """비교 결과를 터미널과 GitHub Actions 요약에서 읽을 수 있는 Markdown으로 만듭니다."""
    previous_map = {result["id"]: result for result in previous_results}
    current_map = {result["id"]: result for result in current_results}

    passed = sum(result["passed"] for result in current_results)
    blocking = find_blocking(comparison)

    lines = [
        "## Regression Report",
        "",
        f"- Result: {'FAILED' if blocking else 'PASSED'}",
        f"- Passed: {passed}/{len(current_results)}",
        "",
        "| Type | Passed | Accuracy |",
        "|---|---|---|",
    ]

    for case_type, counts in summarize_by_type(current_results).items():
        lines.append(
            f"| {case_type} | {counts['passed']}/{counts['total']} "
            f"| {counts['accuracy']:.0%} |"
        )

    lines += [
        "",
        "| ID | Status | Expected | Previous | Current |",
        "|---|---|---|---|---|",
    ]

    for item in comparison:
        case_id = item["id"]
        previous = previous_map.get(case_id, {})
        current = current_map.get(case_id, {})

        status = item["status"]
        if status == "unchanged" and not current["passed"]:
            status = "unchanged (known failure)"

        expected = (current or previous).get("expected", "-")

        lines.append(
            f"| {case_id} | {status} | {expected} "
            f"| {previous.get('actual', '-')} | {current.get('actual', '-')} |"
        )

    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="평가 결과를 기준 결과와 비교하고, 나빠졌으면 종료 코드 1을 반환합니다."
    )
    parser.add_argument("--previous", type=Path, default=BASELINE_PATH)
    parser.add_argument(
        "--current",
        type=Path,
        help="저장된 결과 파일. 생략하면 평가를 새로 실행합니다.",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="비교하지 않고 현재 결과를 --previous 위치에 기준 결과로 저장합니다.",
    )
    args = parser.parse_args(argv)

    current_results = (
        load_results(args.current) if args.current else run_evaluation()
    )

    if args.update_baseline:
        save_baseline(current_results, args.previous)
        print(f"\nBaseline updated: {args.previous}")
        return 0

    previous_results = load_results(args.previous)
    comparison = compare_results(previous_results, current_results)
    report = build_report(previous_results, current_results, comparison)

    print(f"\n{report}")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as file:
            file.write(report + "\n")

    return 1 if find_blocking(comparison) else 0


if __name__ == "__main__":
    sys.exit(main())
