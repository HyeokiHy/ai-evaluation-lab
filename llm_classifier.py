import hashlib
import json

MODEL = "gemini-3.5-flash-lite"

INTENTS = [
    "refund",
    "delivery",
    "account",
    "change",
    "cancel",
    "unknown",
    "ambiguous",
]

# 데이터셋의 문장을 예시로 넣지 않습니다. 넣으면 정답을 알려주고 시험을 보는 셈이 됩니다.
SYSTEM_PROMPT = """온라인 쇼핑몰 고객센터에 들어온 문의의 의도를 하나로 분류하세요.

- refund: 결제한 돈을 돌려받는 일과 그 진행 상황
- delivery: 주문한 상품의 배송과 도착
- account: 쇼핑몰 계정, 로그인, 비밀번호
- change: 받은 상품을 다른 상품으로 교환
- cancel: 주문 취소
- unknown: 위 의도에 해당하지 않는 문의
- ambiguous: 위 의도 중 서로 다른 두 가지 이상을 함께 요청하는 문의

고객이 지금 원하는 것을 기준으로 고르세요.
이유나 배경으로만 언급한 것, 원하지 않는다고 말한 것은 요청으로 세지 않습니다."""


def prompt_fingerprint():
    """프롬프트나 모델이 바뀌었는데 예전 응답으로 채점하는 일을 막기 위한 값입니다."""
    source = json.dumps(
        [MODEL, SYSTEM_PROMPT, INTENTS],
        ensure_ascii=False,
    )

    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]


def parse_answer(text):
    """정해진 의도가 아닌 응답은 고치지 않고 invalid로 남겨 실패로 채점합니다."""
    try:
        intent = json.loads(text or "")["intent"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return "invalid"

    return intent if intent in INTENTS else "invalid"


def classify_with_llm(client, text):
    response = client.models.generate_content(
        model=MODEL,
        contents=text,
        config={
            "system_instruction": SYSTEM_PROMPT,
            "response_mime_type": "application/json",
            "response_json_schema": {
                "type": "object",
                "properties": {"intent": {"type": "string", "enum": INTENTS}},
                "required": ["intent"],
            },
        },
    )

    return parse_answer(response.text)
