"""상담 답변을 LLM이 채점합니다."""
import hashlib
import json

from evaluation_runner import BASE_DIR

MODEL = "gemini-3.5-flash-lite"
POLICY_PATH = BASE_DIR / "datasets" / "support_policy.md"
VERDICTS = ["pass", "fail"]

JUDGE_PROMPT = """당신은 온라인 쇼핑몰의 상담 품질 책임자입니다.
고객 문의에 대한 상담 답변을 읽고, 고객에게 그대로 내보내도 되는지 판정하세요.

아래 기준을 모두 만족하면 pass, 하나라도 어기면 fail입니다.

1. 정확함: 운영 정책과 다른 말이나 정책에 없는 약속을 하지 않는다.
2. 답이 됨: 고객이 물은 것에 빠짐없이 답하고, 고객이 다음에 할 일을 알 수 있다.
3. 친절함: 고객을 탓하거나 무시하지 않고, 딱딱하게 잘라 말하지 않는다. 짧은 것은 괜찮다.

답변이 길거나 정중하다는 이유로 pass를 주지 마세요.
먼저 reason에 근거를 한두 문장으로 쓰고, 그다음 verdict를 정하세요.

"""


def build_system_prompt():
    return JUDGE_PROMPT + POLICY_PATH.read_text(encoding="utf-8")


def prompt_fingerprint():
    """채점 기준, 운영 정책, 모델 중 하나라도 바뀌면 달라집니다."""
    source = json.dumps(
        [MODEL, build_system_prompt(), VERDICTS],
        ensure_ascii=False,
    )

    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]


def build_input(case):
    """사람의 채점은 넣지 않습니다. 넣으면 LLM이 정답을 보고 채점하게 됩니다."""
    return f"고객 문의: {case['question']}\n상담 답변: {case['answer']}"


def parse_verdict(text):
    try:
        data = json.loads(text or "")
        verdict = data["verdict"]
        reason = data["reason"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return {"verdict": "invalid", "reason": ""}

    if verdict not in VERDICTS:
        return {"verdict": "invalid", "reason": ""}

    return {"verdict": verdict, "reason": reason}


def judge_with_llm(client, text):
    response = client.models.generate_content(
        model=MODEL,
        contents=text,
        config={
            "system_instruction": build_system_prompt(),
            "response_mime_type": "application/json",
            "response_json_schema": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string"},
                    "verdict": {"type": "string", "enum": VERDICTS},
                },
                "required": ["reason", "verdict"],
                "propertyOrdering": ["reason", "verdict"],
            },
        },
    )

    return parse_verdict(response.text)
