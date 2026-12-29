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

전체 정확도는 14/34(41%)입니다. 키워드를 추가해 점수를 올리지 않고, 이 결과를 이후 LLM 분류기와 비교할 기준으로 씁니다.

## 회귀 판정 기준

`baselines/intent_baseline.json`이 비교 기준입니다. PR과 main push마다 CI가 현재 결과를 이 기준과 비교합니다.

| 상태 | 뜻 | CI |
|---|---|---|
| `regression` | 통과하던 케이스가 실패 | 실패 |
| `removed` | 기준에 있던 케이스가 사라짐 | 실패 |
| `new_failed` | 새 케이스가 실패 | 통과, 리포트에 표시 |
| `new` | 새 케이스가 통과 | 통과 |
| `recovered` | 실패하던 케이스가 통과 | 통과 |
| `unchanged` | 이전과 같음. 알려진 실패도 포함 | 통과 |

케이스 삭제를 실패로 보는 이유는, 실패하는 케이스를 지워서 CI를 통과시키는 일을 막기 위해서입니다. 의도한 변경이면 기준 결과를 함께 갱신해 PR에 드러나게 합니다.

현재 실패하는 20개는 키워드 방식의 한계를 보여주는 알려진 실패로 남겨 두었습니다.

## Roadmap

- [x] Project setup
- [x] Deterministic evaluation
- [x] Dataset-driven evaluation
- [ ] LLM evaluation
- [ ] RAG evaluation
- [ ] LLM-as-a-Judge
- [ ] Agent evaluation
- [x] Regression testing
- [x] CI quality gate
