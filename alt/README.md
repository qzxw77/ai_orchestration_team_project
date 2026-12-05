# 알트(ALT): 기업 매출 분석 종합 서비스

첫 사례는 SK하이닉스입니다. 이천시, 청주시의 메모리 반도체(HS 854232) 월간 수출과 원/달러 환율로 이번 분기 매출을 공시 전에 추정하고, 증권사 컨센서스와 비교합니다.
투자 권유가 아니며, 숫자는 모두 코드가 계산하고 LLM은 컨콜 가이던스 추출과 설명 문장 작성만 합니다.

## 실행

Python 3.11 이상. `alt` 폴더에서 실행합니다.

```bash
pip install -r requirements.txt
```

```bash
copy .env.example .env
```

`.env`에 각자 키를 채웁니다(`.env`는 git에 올라가지 않습니다). `USE_MOCK`이 `false`가 아니면 LLM은 비용 0원 mock으로 동작합니다.

```bash
streamlit run app.py
```

```bash
python backend.py --no-refresh
```

```bash
python -m pytest
```

| 명령 | 하는 일 |
|---|---|
| `python backend.py` | 수출, 환율을 API로 이어 받은 뒤 자료가 있는 가장 최근 분기를 예측 |
| `python backend.py --check-api` | 요청 2번으로 키와 응답 형식만 확인 (저장 안 함) |
| `python backend.py --quarter 2026Q3` | 대상 분기 지정 |
| `python backend.py --no-refresh` | API를 부르지 않고 `data/`의 자료로만 예측 |
| `python backend.py --full-refresh --start 2021-01` | 2021-01부터 다시 수집 (평가 기간 2023Q1~2026Q2 전체 사후 검증용) |
| `python convert_fnguide.py <엑셀 경로>` | FnGuide 컨센서스 엑셀을 `data/consensus.csv`로 변환 (아래 "컨센서스 비교") |
| `python backtest_ratio_rule.py --exports data/exports.csv` | 비율 규칙과 예상 범위 백테스트 |

## 폴더

```text
alt/
├── app.py                화면 (Streamlit). backend 함수만 부르고 pandas를 import하지 않음
├── backend.py            모듈 연결, CSV 읽기와 쓰기, 터미널 실행
├── convert_fnguide.py    FnGuide 엑셀 -> data/consensus.csv
├── backtest_ratio_rule.py 비율 규칙, 예상 범위 백테스트
├── hynix_nowcast/        data_loader, preprocess, forecaster, llm_module (서로 import하지 않음)
├── prompts/              LLM 지시문 (guidance_extraction.txt, brief_generation.txt)
├── data/                 actuals.csv, consensus.csv, fx.csv, transcripts/ (exports.csv, forecasts.csv는 각자 생성)
├── samples/              업로드 테스트용 수출 CSV
└── tests/                pytest
```

표와 dict의 형식은 `docs/schema.md`를 기준으로 합니다.

## 추정 방법

1. 월간 수출(달러)을 분기로 모으고, 같은 분기의 평균 환율을 붙입니다.
2. 실적이 나온 과거 분기마다 비율 = (매출 / 평균 환율) / 수출을 구합니다. 대상 분기보다 앞서고 수출 3개월이 모두 있는 최근 4개 분기(`RATIO_WINDOW`)를 기준 분기로 씁니다.
3. 대상 분기 수출이 1~2개월뿐이면 분기 수출 = 받은 수출 x 3 / 받은 개월 수로 채웁니다.
4. 중앙값 = 분기 수출 x 적용 비율 x 대상 분기 평균 환율. 적용 비율은 "비율 규칙"으로 정합니다.
5. 대상 분기와 그 뒤의 실적은 읽지 않습니다(미래 정보 누수 방지).

## 비율 규칙

| 규칙 | 적용 비율 |
|---|---|
| avg | 기준 분기 4개 비율의 평균 (12주차까지의 방식) |
| last | 가장 최근 기준 분기의 비율 |
| drift | 가장 최근 비율 x exp(기준 분기 사이 로그 비율 변화의 평균). 비율 추세를 한 분기 연장 |
| auto (기본값, `DEFAULT_RATIO_RULE`) | 대상 분기보다 앞선 기준 분기 각각을 "그 앞 4개 분기"로 avg, last, drift 방식으로 다시 추정해 보고, 절대 오차 평균이 가장 작은 규칙을 씀. 동점이면 avg, last, drift 순. 채점할 분기가 없으면 avg |

근거: 하나의 규칙을 고정하면 비율이 빠르게 바뀌는 시기(2025~2026년)와 안정된 시기 중 한쪽에서 크게 틀립니다. auto는 매 시점 그때까지 발표된 분기만으로 규칙을 고르므로 그 자체가 워크포워드 검증입니다.

`samples/exports_normal.csv`로 돌린 백테스트(`python backtest_ratio_rule.py`, 시점 기준, 21개 시점) 결과입니다.

| 규칙 | MAPE | 편향 | 3개월 반영 시 MAPE |
|---|---|---|---|
| avg | 20.6% | -14.9% | 18.2% |
| last | 14.7% | -12.3% | 11.9% |
| drift | 11.9% | -10.1% | 8.6% |
| auto | 13.3% | -10.8% | 10.7% |

drift가 이 표본에서는 가장 낮지만, 2026년처럼 비율이 한 방향으로 움직인 구간에 기대는 결과라서 기본값은 사후에 고른 규칙이 아니라 auto로 둡니다. 실제 수집 자료로는 `--exports data/exports.csv`를 붙여 다시 확인합니다.

## 예상 범위

하한~상한은 같은 규칙이 과거에 낸 오차로 잡습니다(`band_method = "past_error"`).

1. 기준 분기 각각을 "그 앞 정보만으로" 같은 규칙(auto면 그 시점에 auto가 골랐을 규칙)으로 추정해 상대 오차 |실제 / 추정 - 1|을 모읍니다.
2. 대상 분기 수출이 3개월 미만이면, 같은 과거 분기를 앞 몇 개월만으로 채웠을 때의 오차도 함께 넣습니다. 그래서 자료가 쌓일수록 범위가 좁아집니다.
3. 오차의 60% 분위수(`BAND_COVERAGE = 0.6`)를 h로 두고 범위 = 중앙값 x (1 - h) ~ 중앙값 x (1 + h). 중앙값이 항상 범위 가운데에 옵니다.
4. 채점된 과거 분기가 3개(`BAND_MIN_ERRORS`)보다 적으면 예전 방식(기준 비율과 적용 비율의 최솟값~최댓값)을 씁니다(`band_method = "ratio_range"`). 예전 방식 범위는 비교용으로 `ratio_lower_krw`, `ratio_upper_krw`에 항상 남깁니다.

근거: 예전 방식은 비율이 빠르게 오를 때 중앙값이 상한에 붙고 폭이 크게 벌어졌습니다(2026Q4 예: 폭 53.6%p). 60%는 팀 검증 기준 4의 "이론 적중률 60%"와 같은 값으로, 백테스트 결과를 보기 전에 정했습니다.
같은 샘플 백테스트에서 auto, t3 기준 적중 4/7, 평균 폭 20.6%p였습니다(예전 방식 2/7, 22.3%p).

## 컨센서스 비교 (Must ②)

### 데이터 준비

FnGuide DataGuide에서 받은 분기 매출 컨센서스 엑셀(FQ1~FQ4, 억원)을 변환합니다. 원본 엑셀(`*.xlsx`)은 저장소에 올리지 않고, 변환한 `data/consensus.csv`만 올립니다.

```bash
python convert_fnguide.py <엑셀 경로>
```

- 분기 매핑: 날짜 d의 FQk = (`actuals.csv`에서 실적 발표일 <= d인 마지막 분기) + k
- 새 분기 실적이 나왔는데 `actuals.csv`에 없으면 "actuals.csv 갱신 필요" 오류가 납니다. `actuals.csv`를 먼저 갱신한 뒤 다시 변환합니다.
- 원본과 대조한 팀원은 `--checked-by <이니셜 또는 GitHub ID>`로 확인자를 기록합니다(실명 금지). 생략하면 "확인필요"로 저장됩니다.

### 판정 규칙

예측 실행일(as_of) 이전의 최신 컨센서스 1건을 알트 예상 범위와 비교합니다. 범위 밖이면 알트가 시장과 다르게 본다는 뜻입니다.

| 조건 | 판정 |
|---|---|
| 컨센서스 < 하한 | 상회 전망 (알트가 컨센서스보다 높게 봄) |
| 하한 <= 컨센서스 <= 상한 (경계 포함) | 부합 |
| 컨센서스 > 상한 | 하회 전망 |
| 예측이나 컨센서스가 없음 | 비교 불가 |

- 범위 폭 (상한 - 하한) / 중앙값이 30%p를 넘으면 "범위가 넓어 판정 신뢰도가 낮다"는 경고를 함께 보여 줍니다.
- 괴리율 (추정 / 컨센서스 - 1)은 표시만 하고 판정에는 쓰지 않습니다.
- 컨센서스 비교는 LLM을 부르지 않습니다.

### 사후 검증

실적이 나온 분기는 팀 검증 기준의 t3 시점(분기 다음 달 16일)으로 알트 값을 다시 계산합니다. 수출 3개월을 쓰고, 컨센서스는 t3 전날까지의 마지막 값을 씁니다.

- 서프라이즈: (실적 / 컨센서스 - 1)이 +5.3% 초과면 상회, -5.3% 미만이면 하회, 그 사이는 부합 (5.3%는 검증 기준의 컨센서스 t3 MAPE)
- 적중: 알트 판정(상회 전망, 부합, 하회 전망)이 서프라이즈(상회, 부합, 하회)와 같으면 적중
- 요약은 평가 기간 2023Q1~2026Q2(14개 분기)만 세고, "항상 부합"이라고 했을 때의 적중 수와 나란히 보여 줍니다.
- 평가 기간 전체를 채우려면 `python backend.py --full-refresh --start 2021-01`로 2021년부터 수출, 환율을 수집합니다.

## 보안

- API 키는 `.env`에만 두고 커밋하지 않습니다. 형식은 `.env.example`을 봅니다.
- FnGuide 원본 엑셀은 커밋하지 않습니다.
- 데이터 파일의 `recorded_by`, `checked_by`에는 실명 대신 GitHub ID나 이니셜을 적습니다.
