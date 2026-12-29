# AI Evaluation Lab

LLM, RAG, AI Agent의 품질을 수치로 평가하고 성능 저하를 탐지하는 AI Evaluation 프로젝트입니다.

현재는 결정론적 평가로 시작해 평가 데이터셋을 설계하고 자동화된 평가 구조를 구현합니다.

## 실행 방법

```bash
pip install -r requirements.txt
pytest                                      # 평가 코드 테스트
python evaluation_runner.py                 # 평가 실행, results/에 JSON 저장
python regression_gate.py                   # 평가 후 기준 결과와 비교
python regression_gate.py --update-baseline # 현재 결과를 새 기준으로 저장
```

저장해 둔 두 결과를 비교할 수도 있습니다.

```bash
python regression_gate.py --previous results/이전.json --current results/현재.json
```

## 데이터셋

`datasets/intent_cases.json`에 고객 문의 34개가 있습니다. 전체 정확도 하나로는 어디에 약한지 알 수 없어서, 케이스마다 유형을 붙이고 유형별 정확도를 냅니다.

| 유형 | 뜻 | 키워드 분류기 |
|---|---|---|
| `direct` | 의도를 직접 말함 | 9/9 |
| `out_of_scope` | 지원 범위 밖 문의 | 3/3 |
| `compound` | 요청이 두 개 이상 | 2/3 |
| `synonym` | 다른 표현으로 같은 의도를 말함 | 0/8 |
| `distractor` | 다른 의도를 언급하지만 요청은 하나 ("환불 말고 배송 조회만 해주세요") | 0/5 |
| `typo` | 오타, 줄임말, 띄어쓰기 | 0/4 |
| `keyword_trap` | 키워드는 있지만 관련 없는 문의 ("택배 회사에 취업하고 싶어요") | 0/2 |

**정답 기준은 "고객이 지금 원하는 것"입니다.** "배송이 너무 늦어서 환불하고 싶어요"에서 배송은 이유이므로 정답은 `refund`입니다. 요청이 실제로 두 개일 때만 `ambiguous`로 둡니다.

의도는 `refund`, `delivery`, `account`, `change`(교환), `cancel`(주문 취소)이고, 해당하는 것이 없으면 `unknown`입니다.

전체 정확도는 14/34(41%)입니다. 키워드를 추가해 점수를 올리지 않고, 이 결과를 LLM 분류기와 비교할 기준으로 씁니다.

## LLM 분류기 비교

같은 데이터셋을 Gemini 3.5 Flash-Lite로도 분류해 키워드 방식과 비교합니다. 2026-12-29에 받은 응답 기준입니다.

| 유형 | 키워드 | LLM |
|---|---|---|
| `direct` | 9/9 | 9/9 |
| `out_of_scope` | 3/3 | 3/3 |
| `compound` | 2/3 | 3/3 |
| `synonym` | 0/8 | 8/8 |
| `distractor` | 0/5 | 4/5 |
| `typo` | 0/4 | 4/4 |
| `keyword_trap` | 0/2 | 2/2 |
| **전체** | **14/34** | **33/34** |

LLM이 틀린 케이스는 INTENT-023("배송이 너무 늦어서 환불하고 싶어요") 하나입니다. 정답은 `refund`인데 5번 모두 `ambiguous`로 답했습니다. 프롬프트에 "이유로만 언급한 것은 요청으로 세지 않는다"고 적었는데도 따르지 않은 사례라 알려진 실패로 남겨 두었습니다.

**평가 방식**

- LLM의 답은 매번 달라질 수 있어 케이스마다 5번 호출하고, 4번 이상(80%) 맞아야 통과로 봅니다.
- 받은 응답을 `recordings/`에 저장하고 CI는 저장된 응답만 채점합니다. 비용이 들지 않고 결과가 매번 같습니다.
- 프롬프트, 모델, 문의 내용이 바뀌면 예전 응답으로 채점하지 않도록 CI가 실패합니다.
- 프롬프트에는 데이터셋의 문장을 넣지 않습니다.
- API 오류는 분류 실패로 세지 않고 기록을 중단합니다.

**한계:** 34개는 적은 수이고 LLM이 거의 다 맞혀서, 더 좋은 모델이나 프롬프트를 구분하기에는 데이터셋이 쉽습니다. CI는 저장된 응답을 채점하므로, 제공사가 모델을 바꿔 생기는 변화는 응답을 다시 받아야 알 수 있습니다.

**응답 다시 받기:** Actions의 `LLM recording`을 실행하고(약 25분, 레포 Secret `GEMINI_API_KEY` 필요), 결과 파일을 `recordings/gemini_intent.json`에 커밋합니다. 무료 API에 보낸 내용은 제공사의 제품 개선에 쓰일 수 있어 실제 고객 문의는 넣지 않습니다.

```bash
python llm_evaluation.py   # 저장된 응답 채점과 비교, API 호출 없음
python regression_gate.py --previous baselines/llm_baseline.json --current results/llm_result.json
```

## 회귀 판정 기준

`baselines/`의 결과가 비교 기준입니다. 키워드 분류기는 `intent_baseline.json`, LLM은 `llm_baseline.json`을 씁니다. PR과 main push마다 CI가 현재 결과를 이 기준과 비교합니다.

| 상태 | 뜻 | CI |
|---|---|---|
| `regression` | 통과하던 케이스가 실패 | 실패 |
| `removed` | 기준에 있던 케이스가 사라짐 | 실패 |
| `new_failed` | 새 케이스가 실패 | 통과, 리포트에 표시 |
| `new` | 새 케이스가 통과 | 통과 |
| `recovered` | 실패하던 케이스가 통과 | 통과 |
| `unchanged` | 이전과 같음. 알려진 실패도 포함 | 통과 |

케이스 삭제를 실패로 보는 이유는, 실패하는 케이스를 지워서 CI를 통과시키는 일을 막기 위해서입니다. 의도한 변경이면 기준 결과를 함께 갱신해 PR에 드러나게 합니다.

키워드 분류기가 실패하는 20개는 키워드 방식의 한계를 보여주는 알려진 실패로 남겨 두었습니다.

## Roadmap

- [x] Project setup
- [x] Deterministic evaluation
- [x] Dataset-driven evaluation
- [x] LLM evaluation
- [ ] RAG evaluation
- [ ] LLM-as-a-Judge
- [ ] Agent evaluation
- [x] Regression testing
- [x] CI quality gate
