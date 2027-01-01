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
# new와 changed는 나빠진 것은 아니지만, 기준 결과에 없으면 이후의 회귀를 잡을 수 없습니다.
BLOCKING_STATUSES = {"regression", "removed", "new", "new_failed", "changed"}

# 반복 실행한 평가에서 맞힌 비율의 평균이 이만큼 떨어지면 실패입니다.
# 케이스 하나가 한 번 더 틀리는 정도는 LLM의 흔들림으로 봅니다.
MAX_PASS_RATE_DROP = 0.05


def load_report(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def save_baseline(report, path=BASELINE_PATH):
    path.parent.mkdir(exist_ok=True)

    baseline = {
        "settings": report.get("settings", {}),
        "results": report["results"],
    }

    with open(path, "w", encoding="utf-8") as file:
        json.dump(baseline, file, ensure_ascii=False, indent=2)
        file.write("\n")


def mean_pass_rates(previous_results, current_results):
    """양쪽에 모두 있는 케이스의 평균 정답률을 구합니다. 반복 실행이 아니면 None입니다."""
    previous_rates = {
        result["id"]: result["pass_rate"]
        for result in previous_results
        if "pass_rate" in result
    }
    pairs = [
        (previous_rates[result["id"]], result["pass_rate"])
        for result in current_results
        if "pass_rate" in result and result["id"] in previous_rates
    ]

    if not pairs:
        return None

    previous, current = zip(*pairs)

    return sum(previous) / len(pairs), sum(current) / len(pairs)


def find_problems(previous_report, current_report, comparison):
    """CI를 실패시킬 이유를 사람이 읽을 수 있는 문장으로 모읍니다."""
    problems = [
        f"{item['id']}: {item['status']}" for item in find_blocking(comparison)
    ]

    previous_settings = previous_report.get("settings", {})
    current_settings = current_report.get("settings", {})

    if previous_settings != current_settings:
        problems.append(
            f"평가 기준이 바뀌었습니다: {previous_settings} -> {current_settings}"
        )

    rates = mean_pass_rates(
        previous_report["results"], current_report["results"]
    )

    # 0.95는 정확히 표현되지 않는 소수라 반올림한 뒤 비교합니다.
    if rates and round(rates[0] - rates[1], 6) >= MAX_PASS_RATE_DROP:
        problems.append(
            f"평균 정답률이 떨어졌습니다: {rates[0]:.1%} -> {rates[1]:.1%}"
        )

    return problems


def find_blocking(comparison):
    return [
        item
        for item in comparison
        if item["status"] in BLOCKING_STATUSES
    ]


def build_report(previous_report, current_report, comparison, problems):
    """비교 결과를 터미널과 GitHub Actions 요약에서 읽을 수 있는 Markdown으로 만듭니다."""
    previous_results = previous_report["results"]
    current_results = current_report["results"]
    previous_map = {result["id"]: result for result in previous_results}
    current_map = {result["id"]: result for result in current_results}

    passed = sum(result["passed"] for result in current_results)
    rates = mean_pass_rates(previous_results, current_results)

    lines = [
        "## Regression Report",
        "",
        f"- Result: {'FAILED' if problems else 'PASSED'}",
        f"- Passed: {passed}/{len(current_results)}",
    ]

    if rates:
        lines.append(f"- Mean pass rate: {rates[0]:.1%} -> {rates[1]:.1%}")

    if problems:
        lines += ["", "**실패 이유**", ""]
        lines += [f"- {problem}" for problem in problems]
        lines += [
            "",
            "의도한 변경이면 `--update-baseline`으로 기준 결과를 갱신하고, "
            "PR에서 바뀐 내용을 확인하세요.",
        ]

    lines += [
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
        help="비교 결과를 보여준 뒤 현재 결과를 --previous 위치에 기준 결과로 저장합니다.",
    )
    args = parser.parse_args(argv)

    current_report = (
        load_report(args.current)
        if args.current
        else {"results": run_evaluation()}
    )

    if args.previous.exists():
        previous_report = load_report(args.previous)
    elif args.update_baseline:
        previous_report = {"results": []}
    else:
        parser.error(f"기준 결과가 없습니다: {args.previous}")

    comparison = compare_results(
        previous_report["results"], current_report["results"]
    )
    problems = find_problems(previous_report, current_report, comparison)
    report = build_report(previous_report, current_report, comparison, problems)

    print(f"\n{report}")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as file:
            file.write(report + "\n")

    if args.update_baseline:
        # 회귀를 모르고 새 기준으로 굳히지 않도록, 무엇이 바뀌는지 위에서 먼저 보여줍니다.
        save_baseline(current_report, args.previous)
        print(f"\nBaseline updated: {args.previous}")
        return 0

    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
