# 13주차 토큰 사용 기록 (response.usage)

- 실행: 터미널에서 `set LIVE_LLM=1 && python -m pytest tests/test_pii_payload.py -v`
- 모델: claude-haiku-5-5
- 실제 호출: 2회 (브리프 1, 가이던스 1). 모든 요청은 보내기 직전 PII 검사를 통과한 것만 전송했다(체크리스트 9번).
- 브리프 입력: 테스트용 forecast, anomaly, consistency (tests/test_llm_module.py와 같은 값)
- 가이던스 입력: data/transcripts/2026Q3.txt

| # | 기능 | 모델 | max_tokens | 입력 | 출력 | 캐시 쓰기 | 캐시 읽기 | stop_reason | 응답(초) | 비용($) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 브리프 | claude-haiku-5-5 | 800 | 1,141 | 325 | 0 | 0 | end_turn | 1.89 | 0.000277 |
| 2 | 가이던스 | claude-haiku-5-5 | 800 | 1,695 | 744 | 0 | 0 | end_turn | 3.14 | 0.000541 |

## 요약

- 합계: 입력 2,836 / 출력 1,069 토큰, 약 $0.000818
- 앱 1회 예측 실행(브리프 1번 + 가이던스 1번) 기준: 입력 약 2,836, 출력 약 1,069 토큰, 약 $0.000818
- 같은 조건으로 100회 실행하면 약 $0.0818
- 출력 여유: 출력이 max_tokens의 최대 93%까지 사용됨 (stop_reason이 max_tokens면 응답이 잘린 것)
- 단가(100만 토큰당 달러, Anthropic 공식 가격표 2026-11 확인): haiku-5-5 입력 0.10, 출력 0.50 (요청 입력 10만 토큰 이하) / sonnet-4-6 입력 3, 출력 15 / haiku-4-5 입력 1, 출력 5
