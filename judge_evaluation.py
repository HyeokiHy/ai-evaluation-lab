"""LLM 채점자의 판정을 사람의 채점과 비교합니다. API를 호출하지 않습니다."""
import json
import os
import sys
from collections import Counter

from evaluation_runner import BASE_DIR
from llm_evaluation import find_stale, load_recording
from llm_judge import build_input, prompt_fingerprint

DATASET_PATH = BASE_DIR / "datasets" / "support_answers.json"
RECORDING_PATH = BASE_DIR / "recordings" / "gemini_judge.json"
RESULT_PATH = BASE_DIR / "results" / "judge_result.json"


def load_answers():
    with open(DATASET_PATH, encoding="utf-8") as file:
        return json.load(file)


def load_judge_inputs():
    return [
        {"id": case["id"], "input": build_input(case)} for case in load_answers()
    ]


def majority_verdict(answers):
    """
    과반이 pass일 때만 pass입니다.

    나쁜 답변을 통과시키는 쪽이 더 위험하므로 동률과 invalid는 fail로 봅니다.
    """
    passes = sum(answer["verdict"] == "pass" for answer in answers)

    return "pass" if passes > len(answers) / 2 else "fail"


def evaluate_judge(recording, cases):
    recorded = {item["id"]: item["answers"] for item in recording["responses"]}
    results = []

    for case in cases:
        answers = recorded[case["id"]]
        human = case["human"]["final"]
        judge = majority_verdict(answers)

        results.append(
            {
                "id": case["id"],
                "input": build_input(case),
                "expected": human,
                "actual": judge,
                "answers": dict(Counter(a["verdict"] for a in answers)),
                "reason": next(
                    (a["reason"] for a in answers if a["verdict"] == judge), ""
                ),
                "human_reason": case["human"].get("reason", ""),
                "pass_rate": sum(a["verdict"] == human for a in answers)
                / len(answers),
                "passed": judge == human,
            }
        )

    return results


def summarize_agreement(results):
    """
    일치율만 보면 모두 pass를 주는 채점자도 좋아 보일 수 있어 오류를 나눠 셉니다.

    kappa는 우연히 맞을 만큼을 뺀 일치도입니다. 1은 완전 일치, 0은 우연 수준입니다.
    """
    total = len(results)
    counts = Counter((r["expected"], r["actual"]) for r in results)
    human_pass = counts["pass", "pass"] + counts["pass", "fail"]
    judge_pass = counts["pass", "pass"] + counts["fail", "pass"]
    human_fail = total - human_pass
    judge_fail = total - judge_pass

    agreement = (counts["pass", "pass"] + counts["fail", "fail"]) / total
    chance = (human_pass * judge_pass + human_fail * judge_fail) / total**2

    return {
        "total": total,
        "agreed": counts["pass", "pass"] + counts["fail", "fail"],
        "agreement": agreement,
        "kappa": (agreement - chance) / (1 - chance) if chance < 1 else None,
        "false_pass": counts["fail", "pass"],
        "human_fail": human_fail,
        "false_fail": counts["pass", "fail"],
        "human_pass": human_pass,
    }


def build_report(results, recording):
    s = summarize_agreement(results)
    kappa = "-" if s["kappa"] is None else f"{s['kappa']:.2f}"

    lines = [
        "## Human vs LLM judge",
        "",
        f"- Model: {recording['model']}",
        f"- Runs per answer: {recording['runs']}, majority verdict",
        f"- Agreement: {s['agreed']}/{s['total']} ({s['agreement']:.0%}), kappa {kappa}",
        f"- False pass (사람은 불합격, LLM은 합격): {s['false_pass']}/{s['human_fail']}",
        f"- False fail (사람은 합격, LLM은 불합격): {s['false_fail']}/{s['human_pass']}",
        "",
        "| ID | Human | LLM | Votes | LLM reason | Human reason |",
        "|---|---|---|---|---|---|",
    ]

    for r in results:
        if r["passed"] and len(r["answers"]) == 1:
            continue

        votes = ", ".join(f"{k} x{v}" for k, v in r["answers"].items())
        reason = r["reason"].replace("|", "/").replace("\n", " ")
        lines.append(
            f"| {r['id']} | {r['expected']} | {r['actual']} | {votes} "
            f"| {reason} | {r['human_reason'] or '-'} |"
        )

    return "\n".join(lines)


def main():
    cases = load_answers()
    recording = load_recording(RECORDING_PATH)
    problems = find_stale(recording, load_judge_inputs(), prompt_fingerprint())

    if problems:
        print("저장된 채점이 현재 코드와 맞지 않습니다. LLM recording을 다시 실행하세요.")
        for problem in problems:
            print(f"- {problem}")
        return 1

    results = evaluate_judge(recording, cases)

    RESULT_PATH.parent.mkdir(exist_ok=True)
    with open(RESULT_PATH, "w", encoding="utf-8") as file:
        json.dump(
            {
                "settings": {"verdict": "majority", "runs": recording["runs"]},
                "results": results,
            },
            file,
            ensure_ascii=False,
            indent=2,
        )

    report = build_report(results, recording)
    print(report)
    print(f"\nResult: {RESULT_PATH}")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as file:
            file.write(report + "\n\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
