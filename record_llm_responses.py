"""Gemini를 실제로 호출해 응답을 저장합니다. GEMINI_API_KEY가 필요합니다."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from evaluation_runner import load_cases
from llm_classifier import MODEL, classify_with_llm, prompt_fingerprint
from llm_evaluation import RECORDING_PATH


def record(client, cases, runs, interval, sleep=time.sleep):
    """
    모든 케이스를 한 번씩 도는 것을 runs번 반복합니다.

    API 오류는 분류 실패가 아니므로 응답으로 기록하지 않고 그대로 중단합니다.
    """
    answers = {case["id"]: [] for case in cases}
    first = True

    for run in range(runs):
        for case in cases:
            if not first:
                sleep(interval)
            first = False

            answer = classify_with_llm(client, case["input"])
            answers[case["id"]].append(answer)
            print(f"run {run + 1} {case['id']} {answer}", flush=True)

    return {
        "model": MODEL,
        "prompt_fingerprint": prompt_fingerprint(),
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runs": runs,
        "responses": [
            {
                "id": case["id"],
                "input": case["input"],
                "answers": answers[case["id"]],
            }
            for case in cases
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument(
        "--interval",
        type=float,
        default=6.5,
        help="호출 간격(초). 무료 한도인 분당 10회를 넘지 않게 합니다.",
    )
    parser.add_argument("--output", type=Path, default=RECORDING_PATH)
    args = parser.parse_args()

    from google import genai

    recording = record(genai.Client(), load_cases(), args.runs, args.interval)

    args.output.parent.mkdir(exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as file:
        json.dump(recording, file, ensure_ascii=False, indent=2)
        file.write("\n")

    print(f"Recorded: {args.output}")


if __name__ == "__main__":
    main()
