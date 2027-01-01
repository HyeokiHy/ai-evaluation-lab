import json
from pathlib import Path

from intent_classifier import classify_intent
from evaluator import evaluate_exact_match, evaluate_contains
from datetime import datetime

EVALUATORS = {
    "contains": evaluate_contains,
    "exact_match": evaluate_exact_match,
}

BASE_DIR = Path(__file__).resolve().parent

def load_cases():
    dataset_path = BASE_DIR / "datasets" / "intent_cases.json"

    with open(dataset_path, encoding="utf-8") as file:
        return json.load(file)

def save_results(summary, results):
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    result_path = (
            BASE_DIR
            / "results"
            / f"evaluation_result_{timestamp}.json")

    result_path.parent.mkdir(exist_ok=True)

    report = {
        "summary": summary,
        "results": results,
    }

    with open(result_path, "w", encoding="utf-8") as file:
        json.dump(
            report,
            file,
            ensure_ascii=False,
            indent=2,
        )

    return result_path

def summarize_by_type(results):
    """전체 정확도에 가려지는 약점이 보이도록 유형별로 통과 수를 셉니다."""
    by_type = {}

    for result in results:
        counts = by_type.setdefault(
            result.get("type", "unclassified"),
            {"total": 0, "passed": 0},
        )
        counts["total"] += 1
        counts["passed"] += result["passed"]

    for counts in by_type.values():
        counts["accuracy"] = counts["passed"] / counts["total"]

    return by_type

def summarize_pairs(results):
    """
    비슷하지만 정답이 다른 두 문장을 모두 맞힌 쌍만 셉니다.

    한쪽만 맞힌 쌍은 뜻이 아니라 단어를 보고 고른 것일 수 있습니다.
    """
    pairs = {}

    for result in results:
        if "pair" in result:
            pairs.setdefault(result["pair"], []).append(result["passed"])

    return {
        "total": len(pairs),
        "passed": sum(all(passed) for passed in pairs.values()),
    }

def evaluate_cases(cases, classify):
    """분류기를 바꿔도 같은 데이터셋과 평가 함수로 채점합니다."""
    results = []

    for case in cases:
        evaluator_type = case["evaluator"]

        if evaluator_type not in EVALUATORS:
            raise ValueError(f"Invalid evaluator type: {evaluator_type}")

        actual = classify(case["input"])

        results.append(
            {
                "id": case["id"],
                "type": case["type"],
                **({"pair": case["pair"]} if "pair" in case else {}),
                "input": case["input"],
                "expected": case["expected"],
                "actual": actual,
                "evaluator": evaluator_type,
                "passed": EVALUATORS[evaluator_type](actual, case["expected"]),
            }
        )

    return results

def run_evaluation():
    cases = load_cases()
    results = evaluate_cases(cases, classify_intent)

    passed = 0
    failed = 0

    for result in results:
        if result["passed"]:
            passed += 1
        else:
            failed += 1

            print("\n[FAILED]")
            print(f"ID: {result['id']}")
            print(f"Input: {result['input']}")
            print(f"Expected: {result['expected']}")
            print(f"Actual: {result['actual']}")

    total = len(cases)
    accuracy = passed / total

    summary = {
        "total": total,
        "passed": passed,
        "failed": failed,
        "accuracy": accuracy,
        "by_type": summarize_by_type(results),
        "pairs": summarize_pairs(results),
    }

    result_path = save_results(summary, results)

    print("\n=== Evaluation Summary ===")
    print(f"Total : {total}")
    print(f"Passed : {passed}")
    print(f"Failed : {failed}")
    print(f"Accuracy : {accuracy:.2%}")
    for case_type, counts in summary["by_type"].items():
        print(
            f"  {case_type:<13}: {counts['passed']}/{counts['total']} "
            f"({counts['accuracy']:.0%})"
        )
    pairs = summary["pairs"]
    print(f"Pairs : {pairs['passed']}/{pairs['total']}")
    print(f"Result : {result_path}")

    return results

if __name__ == "__main__":
    run_evaluation()
