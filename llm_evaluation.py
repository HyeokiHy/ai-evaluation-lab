"""저장된 Gemini 응답을 채점하고 키워드 분류기와 비교합니다. API를 호출하지 않습니다."""
import json
import os
import sys
from collections import Counter

from evaluation_runner import (
    BASE_DIR,
    EVALUATORS,
    evaluate_cases,
    load_cases,
    summarize_by_type,
    summarize_pairs,
)
from intent_classifier import classify_intent
from llm_classifier import prompt_fingerprint

RECORDING_PATH = BASE_DIR / "recordings" / "gemini_intent.json"
RESULT_PATH = BASE_DIR / "results" / "llm_result.json"

# 5번 중 4번 이상 맞혀야 통과입니다.
PASS_THRESHOLD = 0.8


def load_recording(path=RECORDING_PATH):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def find_stale(recording, cases, fingerprint):
    """저장된 응답이 지금의 프롬프트와 데이터셋으로 받은 것인지 확인합니다."""
    problems = []

    if recording["prompt_fingerprint"] != fingerprint:
        problems.append("프롬프트나 모델이 바뀌었습니다.")

    recorded = {item["id"]: item for item in recording["responses"]}

    for case in cases:
        item = recorded.get(case["id"])

        if item is None:
            problems.append(f"{case['id']}: 저장된 응답이 없습니다.")
        elif item["input"] != case["input"]:
            problems.append(f"{case['id']}: 문의 내용이 바뀌었습니다.")
        elif len(item["answers"]) != recording["runs"]:
            problems.append(f"{case['id']}: 응답 수가 {recording['runs']}개가 아닙니다.")

    return problems


def evaluate_recording(recording, cases, threshold=PASS_THRESHOLD):
    recorded = {item["id"]: item["answers"] for item in recording["responses"]}
    results = []

    for case in cases:
        answers = recorded[case["id"]]
        evaluator = EVALUATORS[case["evaluator"]]
        pass_rate = sum(
            evaluator(answer, case["expected"]) for answer in answers
        ) / len(answers)

        results.append(
            {
                "id": case["id"],
                "type": case["type"],
                **({"pair": case["pair"]} if "pair" in case else {}),
                "input": case["input"],
                "expected": case["expected"],
                "actual": Counter(answers).most_common(1)[0][0],
                "answers": dict(Counter(answers)),
                "evaluator": case["evaluator"],
                "pass_rate": pass_rate,
                "passed": pass_rate >= threshold,
            }
        )

    return results


def build_comparison(keyword_results, llm_results, recording):
    keyword_types = summarize_by_type(keyword_results)
    llm_types = summarize_by_type(llm_results)
    total = len(llm_results)

    lines = [
        "## Keyword vs LLM",
        "",
        f"- Model: {recording['model']}",
        f"- Runs per case: {recording['runs']}, pass threshold: {PASS_THRESHOLD:.0%}",
        f"- Recorded at: {recording['recorded_at']}",
        "",
        "| Type | Keyword | LLM |",
        "|---|---|---|",
    ]

    for case_type, llm in llm_types.items():
        keyword = keyword_types[case_type]
        lines.append(
            f"| {case_type} | {keyword['passed']}/{keyword['total']} "
            f"| {llm['passed']}/{llm['total']} |"
        )

    lines.append(
        f"| **total** | {sum(r['passed'] for r in keyword_results)}/{total} "
        f"| {sum(r['passed'] for r in llm_results)}/{total} |"
    )

    keyword_pairs = summarize_pairs(keyword_results)
    llm_pairs = summarize_pairs(llm_results)
    lines.append(
        f"| 두 문장을 모두 맞힌 쌍 | {keyword_pairs['passed']}/{keyword_pairs['total']} "
        f"| {llm_pairs['passed']}/{llm_pairs['total']} |"
    )

    keyword_passed = {r["id"]: r["passed"] for r in keyword_results}
    notable = [
        r
        for r in llm_results
        if r["pass_rate"] < 1 or (keyword_passed[r["id"]] and not r["passed"])
    ]

    lines += [
        "",
        "### LLM이 한 번이라도 틀린 케이스",
        "",
        "| ID | Input | Expected | Answers | Pass rate | LLM | Keyword |",
        "|---|---|---|---|---|---|---|",
    ]

    for r in notable:
        answers = ", ".join(f"{k} x{v}" for k, v in r["answers"].items())
        lines.append(
            f"| {r['id']} | {r['input']} | {r['expected']} | {answers} "
            f"| {r['pass_rate']:.0%} | {'pass' if r['passed'] else 'fail'} "
            f"| {'pass' if keyword_passed[r['id']] else 'fail'} |"
        )

    return "\n".join(lines)


def main():
    cases = load_cases()
    recording = load_recording()
    problems = find_stale(recording, cases, prompt_fingerprint())

    if problems:
        print("저장된 응답이 현재 코드와 맞지 않습니다. LLM recording을 다시 실행하세요.")
        for problem in problems:
            print(f"- {problem}")
        return 1

    llm_results = evaluate_recording(recording, cases)
    keyword_results = evaluate_cases(cases, classify_intent)

    RESULT_PATH.parent.mkdir(exist_ok=True)
    with open(RESULT_PATH, "w", encoding="utf-8") as file:
        json.dump(
            {
                "settings": {
                    "pass_threshold": PASS_THRESHOLD,
                    "runs": recording["runs"],
                },
                "results": llm_results,
            },
            file,
            ensure_ascii=False,
            indent=2,
        )

    report = build_comparison(keyword_results, llm_results, recording)
    print(report)
    print(f"\nResult: {RESULT_PATH}")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as file:
            file.write(report + "\n\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
