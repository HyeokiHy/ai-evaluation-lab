"""Gemini를 실제로 호출해 응답을 저장합니다. GEMINI_API_KEY가 필요합니다."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import judge_evaluation
import llm_classifier
import llm_evaluation
import llm_judge
from evaluation_runner import load_cases
from llm_evaluation import load_recording

# 무엇을 기록할지에 따라 질문, 호출 함수, 저장 위치가 달라집니다.
TARGETS = {
    "intent": {
        "load_cases": load_cases,
        "ask": llm_classifier.classify_with_llm,
        "model": llm_classifier.MODEL,
        "fingerprint": llm_classifier.prompt_fingerprint,
        "output": llm_evaluation.RECORDING_PATH,
    },
    "judge": {
        "load_cases": judge_evaluation.load_judge_inputs,
        "ask": llm_judge.judge_with_llm,
        "model": llm_judge.MODEL,
        "fingerprint": llm_judge.prompt_fingerprint,
        "output": judge_evaluation.RECORDING_PATH,
    },
}

# 서버 혼잡(503)이나 분당 한도(429)는 최대 2분 간격으로 늘려 가며 기다립니다.
RETRY_OPTIONS = {"attempts": 12, "initial_delay": 5, "max_delay": 120}


def start_recording(cases, runs, model, fingerprint, previous=None):
    """
    프롬프트가 그대로면 이미 받은 응답은 두고, 모자란 응답만 새로 받습니다.

    API 호출을 줄이기 위해서입니다. 모자란 응답이 없으면 전부 다시 받습니다.
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    saved = {}

    if (
        previous
        and previous["prompt_fingerprint"] == fingerprint
        and previous["runs"] == runs
    ):
        saved = {
            (item["id"], item["input"]): item for item in previous["responses"]
        }

    responses = []

    for case in cases:
        item = saved.get((case["id"], case["input"]), {})
        responses.append(
            {
                "id": case["id"],
                "input": case["input"],
                # 응답을 받은 날이 다르면 그 사이 모델이 바뀌었을 수 있어 따로 남깁니다.
                "recorded_at": item.get("recorded_at", previous["recorded_at"])
                if item.get("answers")
                else now,
                "answers": list(item.get("answers", [])),
            }
        )

    if all(len(item["answers"]) >= runs for item in responses):
        for item in responses:
            item["recorded_at"] = now
            item["answers"] = []

    return {
        "model": model,
        "prompt_fingerprint": fingerprint,
        "recorded_at": now,
        "runs": runs,
        "responses": responses,
    }


def count_calls(recording):
    return sum(
        recording["runs"] - len(item["answers"])
        for item in recording["responses"]
    )


def record(client, ask, recording, interval, save, sleep=time.sleep):
    """
    모든 케이스를 한 번씩 도는 것을 반복하고, 응답을 받을 때마다 저장합니다.

    API 오류는 분류 실패가 아니므로 응답으로 기록하지 않고 그대로 중단합니다.
    """
    first = True

    for run in range(recording["runs"]):
        for item in recording["responses"]:
            if len(item["answers"]) > run:
                continue

            if not first:
                sleep(interval)
            first = False

            answer = ask(client, item["input"])
            item["answers"].append(answer)
            save(recording)
            print(
                f"run {run + 1} {item['id']} "
                f"{json.dumps(answer, ensure_ascii=False)}",
                flush=True,
            )


def save_recording(recording, path):
    path.parent.mkdir(exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        json.dump(recording, file, ensure_ascii=False, indent=2)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=TARGETS, default="intent")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument(
        "--interval",
        type=float,
        default=6.5,
        help="호출 간격(초). 무료 한도인 분당 10회를 넘지 않게 합니다.",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="API를 부르지 않고 몇 번 호출할지만 보여줍니다.",
    )
    args = parser.parse_args()
    target = TARGETS[args.target]
    output = args.output or target["output"]

    previous = load_recording(output) if output.exists() else None
    recording = start_recording(
        target["load_cases"](),
        args.runs,
        target["model"],
        target["fingerprint"](),
        previous,
    )
    calls = count_calls(recording)
    print(f"API calls: {calls} (약 {calls * args.interval / 60:.0f}분 이상)")

    if args.dry_run:
        return

    from google import genai

    client = genai.Client(http_options={"retry_options": RETRY_OPTIONS})

    record(
        client,
        target["ask"],
        recording,
        args.interval,
        save=lambda current: save_recording(current, output),
    )

    print(f"Recorded: {output}")


if __name__ == "__main__":
    main()
