# 알트(ALT) 팀 표준 스키마

알트(ALT) 기업 매출 분석 종합 서비스(첫 사례: SK하이닉스)에서 모듈 경계를 오가는 표(DataFrame, CSV), dict, 계층 간 호출 규칙을 정한 문서입니다.

- 작성일: 2026-11-09
- 최종 갱신일: 2026-12-20 (프론트엔드 표시 계층 개편: 화면 분기 표기와 내부 코드 미노출 규칙, 표시 상수, 화면용 표와 차트 표 계약 3.11, `list_target_quarters` 예측 가능 분기, `timeline_chart_meta`, `facts`의 `quarter`와 `consistency` 표기, `POSTHOC_NOTE`, `refresh_data`와 `check_api` 반환 타입 정정. 8장 25번)
- 갱신일: 2026-12-12 (현재 MVP 코드, 최종 상세 설계 문서 1~5장, 스키마 참고자료를 바탕으로 Must ③ 리포트 종합, CSV 업로드 계약, 컨센서스 FQ1 기간, LLM 모델과 방어 규칙, 계층 간 호출 규칙, `FnGuide 원자료`, `refresh_data`, `check_api` 스키마를 전면 반영 및 교차 검증)
- 표기
  - **[V1 변경]**: 설계 문서 V1에서 바뀐 규칙 (8장 참고)
  - **[Must ②]**: 컨센서스 비교 기능에서 추가된 규칙 (3.8, 3.10, 4.6~4.9)
  - **[Must ③]**: 증권사 리포트 종합 기능에서 추가된 규칙 (3.9, 4.11)

## 목차

1. 공통 규칙 (값 표기, 표, dict, 오류, 파일, 계층 간 호출 규칙)
2. 공통 상수
3. 표 스키마
4. dict 스키마
5. LLM 경계
6. 함수별 입출력과 예외
7. 데이터 흐름
8. 설계 문서 대비 변경 이력

---

## 1. 공통 규칙

### 1.1 값 표기

| 종류 | 타입 | 형식, 예 | 검사 기준 |
| --- | --- | --- | --- |
| 월 | str | `"YYYY-MM"`, `"2026-09"` | 7글자, ASCII 숫자, 5번째 글자 `"-"`, 월 01~12 |
| 일 | str | `"YYYY-MM-DD"`, `"2026-01-02"` | 10글자, ASCII 숫자, 5번째와 8번째 글자 `"-"`, 달력에 있는 날짜 |
| 분기 | str | `"YYYYQn"`, `"2026Q1"` | 6글자, ASCII 숫자, 5번째 글자 `"Q"`, n은 1~4 |
| 화면 분기 | str | `"YYYY년 N분기"`, `"2026년 4분기"` | `backend.quarter_text`만 만든다. 화면용 표, 안내 문구, `facts.quarter`에 쓰고 차트 축만 `"YYYYQn"` |
| 달러 금액 | float | `export_usd` | 달러 단위, 반올림하지 않음 |
| 원 금액 | float | `revenue_krw`, `estimate_krw`, `lower_krw`, `upper_krw`, `consensus_revenue_krw`, `report_revenue_krw` | 원 단위(조 원, 억 원 아님), 반올림하지 않음 |
| 퍼센트 | float | `qoq_change_pct = 16.52` | 100을 곱한 값 (`0.1652`가 아님) |
| 개월 수와 건수 | int | `months_available`, `count` | dict에서는 파이썬 `int` |
| 없는 값 | None, NaN | | dict는 `None`, DataFrame과 CSV는 `NaN`(빈칸). 0으로 채우지 않음 |

- 날짜, 월, 분기는 함수 사이에서 항상 문자열로 주고받습니다. 내부에서 날짜 타입으로 계산해도 돌려줄 때는 문자열로 바꿉니다.
- **[V1 변경]** 숫자 자리는 ASCII 숫자만 인정합니다. `isdecimal()`과 `pd.to_datetime`은 전각 숫자(`"２０２６"`)도 숫자로 읽으므로, 형식 검사에 ASCII 정규식(`[0-9]`)을 씁니다.
- 형식을 통과한 월, 일, 분기 문자열은 문자열 순서와 시간 순서가 같습니다. 그래서 `"2025Q4" < "2026Q1"`처럼 바로 비교해도 됩니다.
- 표시용 반올림과 단위 변환(조 원 소수 첫째 자리, 억 달러 소수 첫째 자리, 부호 있는 %)은 `llm_module.build_brief_facts`와 `backend.py`의 표시 함수(`_krw_text`, `_pct_text`, `trillion_text`, `export_text`, `quarter_text`, `quarter_reflected_months_text`, `*_display_table`, 차트 표)에서만 합니다.
- 화면 표시 값(표 칸, 차트 이름과 툴팁, 안내 문구)에는 내부 상태 코드(`"t1"`, `"t2"`, `"t3"`, `"ok"`, `"insufficient_history"`, `"현재"`)와 내부 이름(`"매출 컨센서스"`, `"알트 추정"`, `"FQ1"`)을 쓰지 않습니다. 화면 이름은 2장의 표시 상수에서만 가져옵니다(3.11).
- 부호 있는 퍼센트 문자열에서 `-0.0%`는 `+0.0%`로 정규화합니다(`llm_module._format_signed_pct`, `backend._pct_text`).
- 없는 값을 표시 문자열로 바꿀 때 화면용 표와 지표는 `"-"`, LLM에 넘기는 `facts`(5.4)만 `"확인 불가"`를 씁니다.

### 1.2 표(DataFrame) 규칙

1. 열 이름과 순서는 3장 그대로 둡니다. 3장에 없는 열을 더하지 않습니다(원자료 `raw_exports`만 예외).
2. 행은 키 열 오름차순으로 정렬하고, 행 번호는 0부터 다시 매깁니다(`reset_index(drop=True)`). 예외적으로 `select_reports` 반환 표는 화면 표시 순서(`published_date` 내림차순, 같으면 `broker` 오름차순)로 정렬합니다.
3. **[V1 변경] 0행 표도 열 이름과 dtype이 정상 표와 같아야 합니다.** 열 이름만 준 빈 표는 모든 열이 object가 되어 병합 시 float 열이 object로 바뀝니다. 빈 표는 열마다 dtype을 지정해 `_empty_<표 이름>_table()` 보조 함수 한 곳에서 만듭니다(예: `date`는 `str`, `usdkrw`는 `float`).
4. **[V1 변경] "빈 표"는 행 수로 판정합니다(`len(df) == 0`).** `df.empty`는 열이 0개인 1행 표도 `True`라서 필수 열 검사를 건너뛰게 됩니다.
5. 받은 표를 수정하지 않습니다. 읽기만 하는 함수는 복사하지 않아도 됩니다.
6. 문자열 열의 dtype은 pandas 3에서는 `str`, pandas 2에서는 `object`로 보입니다. 둘 다 허용하며, 값은 반드시 파이썬 `str`입니다(숫자 `854232`가 아니라 `"854232"`).

### 1.3 dict 규칙

1. 4장에 적은 키를 항상 모두 담습니다. 값이 없으면 키를 빼지 않고 `None`을 넣습니다.
2. **[V1 변경]** 값은 파이썬 기본 타입(`str`, `int`, `float`, `bool`, `None`, `list[str]`)만 씁니다. `numpy.float64`, `numpy.int64`, `numpy.bool_`, `NaN`은 넣지 않습니다(`NaN` 대신 `None`).
3. **[V1 변경]** 호출할 때마다 새 dict를 만듭니다. 모듈 수준 기본값 dict를 고쳐 쓰면 앞 호출의 값이 다음 호출 결과로 샙니다.
4. 허용값 문자열(`status`, `reason`, `verdict`, 방향 등)은 파일 맨 위 대문자 상수로 두고, 본문에서는 상수 이름으로 씁니다.
5. 다른 함수가 만든 dict는 수정하지 않습니다. 예외를 내면 안 되는 함수(`compare_guidance`, `compare_consensus`, `compare_actual`, `classify_surprise`, `timepoint_label`, `check_report_estimates`, `extract_guidance`, `generate_brief_detail`, `generate_brief`, `build_brief_facts`)는 키를 `.get()`으로 읽고, 숫자 자리에 `bool`, `NaN`, 무한대, 문자열이 오면 없는 값(`None`)으로 봅니다.

### 1.4 오류 규칙

| 상황 | 처리 | 메시지 형식 | 해당 함수 |
| --- | --- | --- | --- |
| 외부 API 호출 실패 | `RuntimeError` | `"<API 이름> 호출 실패: <원인>"` (`관세청 API`, `ECOS API`) | `fetch_regional_exports`, `fetch_fx_rates` |
| API 키 없음 | `RuntimeError` | `"<API 이름> 키가 없습니다"` | 위 두 함수 |
| 사람이 고쳐야 하는 입력 | `ValueError` | 한국어 한 줄(행 오류는 행 번호와 함께 모아서 한 번에, 하나라도 있으면 파일 전체를 읽지 않음). 앞머리 계약(`"빈 파일:"`, `"인코딩 오류:"`, `"CSV 형식 오류:"`, `"용량 초과:"`, `"필수 열 누락:"`, `"<파일> 형식 오류:"`, `"<파일> 허용되지 않은 열:"`, `"<파일> 중복:"` 등) | `fetch_regional_exports`(월), `fetch_fx_rates`(날짜), `load_actuals`, `load_consensus`, `load_reports`, `load_fnguide_excel`, `clean_exports`, `upsert_records`, `aggregate_quarterly`, `map_consensus_quarters`, `read_uploaded_csv`, `run_forecast`, `refresh_data`, `t3_date`, `convert` |
| 파일 없음 | `FileNotFoundError` | 그대로 전달 (`run_forecast`, `run_consensus`, `run_reports` 포함) | `load_actuals`, `load_consensus`, `load_reports`, `load_fnguide_excel` |
| 자료 부족, 빈 입력 | 예외 없음 | `status`, `reason`, 또는 0행으로 알림 | `estimate_revenue`, `detect_anomaly`, `compare_*`, `classify_surprise`, `timepoint_label`, `check_report_estimates`, `select_*`, `summarize_reports`, LLM 함수 |
| 호출 실수(계약 위반) | 잡지 않고 그대로 올림 | `KeyError`(열 누락), `ValueError`(`ratio_rule` 오타, `threshold` NaN/무한대), `TypeError`(`threshold` 비숫자와 bool) | `estimate_revenue`, `detect_anomaly`, `select_consensus`, `select_reports`, `summarize_reports` |
| LLM 호출 실패 | 예외 없음 | `LLM_STATUS_*` 상태 코드 (5.1) | `_call_llm` |

- **[V1 변경] 키 보호:** API 호출 실패의 `<원인>`에는 예외 클래스 이름, `"HTTP <상태 코드>"`, `"<결과 코드> <메시지>"`만 넣습니다. `requests` 예외 문자열에는 키가 든 URL이 들어 있으므로 URL, API 키, `str(e)`는 넣지 않고 `raise ... from None`으로 올립니다.
- **[V1 변경] 필수 열 검사는 바깥 자료를 처음 받는 함수만 합니다.** 원자료와 CSV를 처음 받는 `clean_exports`, `load_actuals`, `load_consensus`, `load_reports`는 열을 검사해 `ValueError`를 냅니다. 그 뒤 함수(`aggregate_quarterly`, `estimate_revenue`, `select_consensus`, `select_reports`, `summarize_reports`)는 앞 함수의 출력 계약을 믿고 열이 없으면 `KeyError`를 그대로 올립니다.
  - 예외: `detect_anomaly`는 열 누락과 DataFrame이 아닌 입력도 `reason = "데이터 부족"`으로 돌려줍니다(테스트로 고정된 기존 동작).
- 화면 구역 함수(`app.py`)는 `ValueError`와 `FileNotFoundError`만 잡아 원인과 확인할 곳을 안내하고, 그 밖의 예외는 잡지 않습니다. 업로드 구역(A)은 `ValueError` 메시지 앞머리로 고치는 방법을 고릅니다.
- CLI `backend.main()`은 `RuntimeError`를 받으면 경고 후 저장된 데이터로 진행하며, `ValueError`와 `FileNotFoundError`를 받으면 `"[중단] <메시지>"`를 출력하고 멈춥니다.
- `except:`, `except: pass`는 쓰지 않습니다. LLM 호출 실패는 `_call_llm`(실제 모드는 `_call_real`)이 SDK 예외를 잡아 예외 없이 `{"text": "", "status": <실패 원인>, "usage": ...}`로 돌려줍니다(5.1).

### 1.5 CSV 및 데이터 파일 규칙

| 파일 | 만드는 쪽 (바뀌는 때) | 앱이 하는 일 | upsert 키 / 정렬 | git 커밋 |
| --- | --- | --- | --- | --- |
| `data/actuals.csv` | 팀, DART 수기 입력과 2인 확인 (실적 발표 때) | 읽기. 발표일로 그래프 기간과 리포트 발간일 상한을 정함 | 없음 / `quarter` | 커밋 |
| `data/consensus.csv` **[Must ②]** | `convert_fnguide.py`로 만들고 확인자가 원본 엑셀과 대조 (FnGuide 엑셀을 새로 받을 때) | 읽기. 내용 해시(`blake2b`)가 같으면 한 번만 검증 | 없음(전체 재생성) / `quarter`, `consensus_date` | 커밋 (수치만) |
| `data/reports.csv` **[Must ③]** | 조원이 AI로 정리(`report_manual_summary.md`)하고 다른 조원이 원문과 대조 (리포트를 새로 정리할 때) | Rerun마다 읽기 | 없음 / `quarter`, `broker`, `published_date` | 커밋 (숫자 1개, 50자 요약, 링크) |
| `data/fx.csv` | `backend.py` 명령(`refresh_data`), 한 사람만 (환율 갱신 때) | 읽기 (없으면 예측 `no_data`) | `["date"]` / `date` | 커밋 (`.gitignore`에 제외 규칙을 두지 않음) |
| `data/transcripts/*.txt` | 팀 수기 (실적 발표 때, 파일 이름은 발표 분기) | 직전 분기 파일을 읽어 LLM에 입력 (없으면 가이던스 `empty_input`) | 없음 | 커밋 |
| `data/exports.csv` | 앱 업로드(`import_exports`) 또는 `backend.py` 명령(`refresh_data`) | 업로드 때 쓰기, 예측과 수출 현황에서 읽기 | `["ym", "region", "hs_code"]` / `ym`, `region`, `hs_code` | 커밋하지 않음 |
| `data/forecasts.csv` | `run_forecast` (앱 예측 또는 `backend.py` 명령) | 예측 때 기록 추가, 예측 이력 표에서 읽기 | `["quarter", "as_of"]` / `quarter`, `as_of` | 커밋하지 않음 |
| `data/raw_exports_last.csv` | `refresh_data` (API 수집 때) | 없음 (정제 실패 때 사람이 원자료 확인) | 없음(덮어씀) | 커밋하지 않음 |
| FnGuide 엑셀(`*.xlsx`), `reports_pdf/` | 조원 (자료를 받을 때) | 없음 | 없음 | 커밋하지 않음 (저작권, 출처 약관) |

- UTF-8(읽을 때는 BOM 허용 `utf-8-sig`), 첫 줄 열 이름, `index=False`로 저장합니다. 결측은 빈칸입니다.
- `backend.py`가 CSV를 읽을 때 문자열 열 8개(`STRING_COLUMNS`: `ym`, `region`, `hs_code`, `date`, `quarter`, `as_of`, `collected_at`, `announced_date`)는 `dtype=str`로 읽습니다.
- 데이터 폴더 기본 경로 `DEFAULT_DATA_DIR`는 `alt/data`이며 환경 변수 `ALT_DATA_DIR`로 바꿀 수 있습니다.
- `backend._read_consensus`는 `consensus.csv`의 바이트 내용 해시(`blake2b`)가 같으면 프로세스 캐시(`_CONSENSUS_CACHE`)의 복사본을 돌려줍니다(검증 실패 결과는 캐시하지 않음).

### 1.6 계층 간 호출 규칙

| 번호 | 규칙 | 코드 근거 | 지키는 이유 |
| --- | --- | --- | --- |
| ① | UI는 `backend`만 부른다 | `app.py` 맨 위 import는 `os`, `altair`, `streamlit`, `backend` 4개뿐이다 (`pandas` 없음, `logging`은 실행 순서 구역의 예외 처리 안에서만). 화면에 쓰는 계산(분기 표기, 반영 월 문구, 추이 그래프 기간과 라벨 대상, 판정 라벨)도 `backend` 함수와 상수로 받는다. | 화면 구역을 여러 명이 고쳐도 데이터 처리 규칙이 `backend` 한곳에 모인다. |
| ② | 백엔드 모듈끼리는 부르지 않는다 | `hynix_nowcast`의 네 모듈은 서로 import하지 않고, 네 모듈을 모두 import하는 파일은 `backend.py`뿐이다. | 모듈마다 따로 단위 테스트할 수 있고, 한 모듈의 수정이 다른 모듈로 번지지 않는다. |
| ③ | 외부 서비스 호출은 두 곳뿐이다 | 관세청, ECOS: `data_loader`의 `_http_get` (`requests`) / Claude: `llm_module`의 `_call_real` (`USE_MOCK=false`일 때만 `anthropic` 호출) | 네트워크 오류 처리 위치가 하나로 모이고, 테스트는 가짜 클라이언트와 mock으로 대신한다. |
| ④ | 앱 화면은 수집 API를 부르지 않는다 | `app.py`는 `refresh_data`, `check_api`를 부르지 않는다. 수출과 환율 수집은 `backend.py` 명령으로만 한다. | 배포 앱에 수집 API 키가 필요 없다. |
| ⑤ | API 키는 `.env`와 Secrets에만 둔다 | `app.py`가 Secrets의 `ANTHROPIC_API_KEY`, `USE_MOCK`, `LLM_MODEL`을 환경 변수로 옮긴 뒤 `backend`를 import한다. `data_loader`는 `CUSTOMS_API_KEY`, `ECOS_API_KEY`를, `llm_module`은 `ANTHROPIC_API_KEY`를 환경 변수에서 읽는다. | 코드와 저장소에 키가 남지 않는다. |
| ⑥ | `data/` 쓰기는 정해진 두 곳만 한다 | CSV를 쓰는 코드는 `backend.py`의 `_write_table`(`exports`, `forecasts`, `fx`, `raw_exports_last`)과 앱 밖 도구 `convert_fnguide.py`(`consensus`)뿐이다. | 사람이 확인한 `actuals`, `reports`, `transcripts`를 코드가 덮어쓰지 않는다. |
| ⑦ | 앱은 앱 밖 도구를 부르지 않는다 | `app.py`와 `backend.py`는 `convert_fnguide.py`, `backtest_ratio_rule.py`를 import하지 않는다. | 자료 준비나 검증 방법이 바뀌어도 앱 코드는 그대로다. |

---

## 2. 공통 상수

`hynix_nowcast/` 하위 4개 모듈은 서로 import하지 않으므로 공유하는 상수는 각 파일에 같은 값으로 두고, `tests/`(설계 문서 5장)에서 계약을 검증합니다.

| 상수 | 값 | 위치 | 용도 |
| --- | --- | --- | --- |
| `ALLOWED_REGIONS` | `("이천시", "청주시")` | `preprocess.py`, `forecaster.py` | 생산 거점 대상 지역 |
| `TARGET_HS_CODE` / `CUSTOMS_HS_CODE` | `"854232"` | `preprocess.py` / `data_loader.py` | 메모리 반도체 HS 품목 코드 |
| `EXPORTS_COLUMNS`, `EXPORTS_KEY_COLUMNS` | 3.2 열 5개, `("ym", "region", "hs_code")` | `preprocess.py` (`backend.py` 참조) | exports 표 열과 키 |
| `RAW_COLUMN_CANDIDATES`, `REQUIRED_RAW_COLUMNS`, `REQUIRED_COLUMN_LABELS`, `AMOUNT_MULTIPLIERS` | 3.1 열 후보, `("ym", "region", "export_usd")`, `{"ym": "월 열(priodTitle, 기간 또는 년월)", "region": "지역 열(sggNm, 시군구 또는 지역)", "export_usd": "수출금액 열(expUsdAmt 또는 수출금액)"}`, `{"expUsdAmt": 1000.0, "수출금액(천달러)": 1000.0}` | `preprocess.py` | 원자료 열 매핑과 천 달러 환산 |
| `FX_COLUMNS`, `ACTUALS_COLUMNS` | 3.3 열 2개, 3.4 열 3개 | `data_loader.py` | fx, actuals 표 열 |
| `QUARTERLY_COLUMNS` | `("quarter", "export_usd", "months_available", "fx_avg")` | `preprocess.py` | quarterly 표 열 |
| `FORECASTS_COLUMNS`, `FORECASTS_FLOAT_COLUMNS`, `STRING_COLUMNS` | 3.6 열 9개, 숫자 열 5개, 문자열 열 8개 | `backend.py` | forecasts 저장과 CSV 문자열 보호 |
| `MAX_UPLOAD_BYTES`, `MAX_UPLOAD_ROWS` | `5 * 1024 * 1024` (5MB), `100_000` | `backend.py` | 업로드 CSV 용량과 행 수 상한 |
| `MONTHS_PER_QUARTER`, `RATIO_WINDOW` | `3`, `4` | `forecaster.py` | 분기 개월 수, 기준 분기 수 |
| `RATIO_RULES`, `DEFAULT_RATIO_RULE` | `("avg", "last", "drift", "auto")`, `"auto"` | `forecaster.py` | 비율 규칙 (4.1) |
| `BAND_COVERAGE`, `BAND_MIN_ERRORS` | `0.6`, `3` | `forecaster.py` | 과거 오차 예상 범위 (4.1) |
| `DIRECTION_BAND_PCT`, `STD_EPSILON` | `2.0`, `1e-9` | `forecaster.py` | 방향 보합 경계, 표준편차 하한 |
| `YOY_LAG_MONTHS`, `BASELINE_MONTHS` | `12`, `12` | `forecaster.py` | 이상치 판정 기간 (25개월) |
| `REASON_*`, `FORECAST_STATUS_*`, `DIRECTION_*`, `CONSISTENCY_*` | 4.1, 4.2, 4.4 허용값 | `forecaster.py` | 예측, 이상치, 가이던스 상태 문자열 |
| `CONSENSUS_COLUMNS`, `CONSENSUS_KEY_COLUMNS` **[Must ②]** | 3.8 열 7개, `("quarter", "consensus_date")` | `data_loader.py` (`preprocess.py`에 `CONSENSUS_TABLE_COLUMNS`) | consensus 표 열과 키 |
| `REVENUE_MIN_KRW`, `URL_PREFIXES`, `CHECK_PENDING` **[Must ②③]** | `1e9`, `("https://", "http://")`, `"확인필요"` | `data_loader.py` | 팀 CSV 공통 검증 기준 |
| `ANNOUNCE_LAG_LIMIT_DAYS` **[Must ②]** | `60` | `preprocess.py` | FQ1 미갱신 판정 일수 (3.8) |
| `WIDE_BAND_PCTP`, `VERDICT_*`, `SURPRISE_BAND_PCT`, `TIMEPOINT_BY_MONTHS` **[Must ②]** | `30.0`, `"상회 전망"`/`"부합"`/`"하회 전망"`/`"비교 불가"`, `5.3`, `{1: "t1", 2: "t2", 3: "t3"}` | `forecaster.py` | 컨센서스 판정과 사후 검증 (4.7, 4.9) |
| `T3_DAY`, `POSTHOC_NOTE`, `TRACK_COLUMNS`, `STAGE_T3`, `STAGE_CURRENT`, `EVAL_START_QUARTER`, `EVAL_END_QUARTER`, `WINDOW_BASIS_*` **[Must ②]** | `16`, `"실적 발표 뒤 다시 계산"`, 4.9 열 13개, `"t3"`, `"현재"`, `"2023Q1"`, `"2026Q2"`, `"직전 분기 실적 발표일"`/`"분기 첫날"` | `backend.py` | 사후 검증과 FQ1 기간 (4.9) |
| `REPORTS_COLUMNS`, `REPORTS_KEY_COLUMNS`, `KEY_POINT_MAX_LEN`, `REPORTS_FORBIDDEN_NOTE` **[Must ③]** | 3.9 열 8개, `("quarter", "broker", "published_date")`, `50`, 금지 열 안내 | `data_loader.py` | reports 표 열, 키, 제약 |
| `REPORTS_STATUS_OK`, `REPORTS_STATUS_NONE` **[Must ③]** | `"ok"`, `"no_reports"` | `preprocess.py` | 리포트 요약 상태 (4.11) |
| `REPORT_PREV_RATIO_MIN`, `REPORT_PREV_RATIO_MAX`, `REPORT_CONSENSUS_GAP_PCT`, `REPORT_PEER_GAP_PCT`, `REPORT_PEER_MIN` **[Must ③]** | `0.5`, `2.0`, `20.0`, `15.0`, `3` | `forecaster.py` | 리포트 숫자 점검 기준 (4.11) |
| `REPORT_CHECKED`, `REPORT_UNCHECKED` **[Must ③]** | `"팀 확인"`, `"확인 전"` | `backend.py` | 리포트 확인 상태 표시 |
| `KIND_CONSENSUS`, `KIND_BROKER`, `KIND_ALT` | `"증권가 예상 평균"`, `"개별 증권사"`, `"알트 예상 매출"` | `backend.py` | 차트 표 `kind` 값과 범례 이름 (3.11). app은 문자열을 직접 쓰지 않고 이 상수만 참조 |
| `VERDICT_LABELS` | `{"상회 전망": "예상보다 높음", "부합": "예상 수준", "하회 전망": "예상보다 낮음", "비교 불가": "비교 불가"}` | `backend.py` | 판정의 화면 이름 (상단 카드, 탭 ① 지표, 과거 검증 표 공용) |
| `TRACK_SERIES_LABELS`, `TRACK_STAGE_LABELS` | `{"actual_trillion": "실제 매출", "alt_trillion": "알트 예상 매출", "consensus_trillion": "증권가 예상 평균"}`, `{"t3": "실적 발표 뒤 다시 계산", "현재": "현재 예상"}` | `backend.py` | 과거 검증 차트 계열 이름과 툴팁 기준 (3.11) |
| `HISTORY_STATUS_LABELS` | `{"ok": "예측 완료", "insufficient_history": "과거 실적 부족", "no_data": "수출 자료 없음"}` | `backend.py` | 예측 기록 표 상태 값 |
| `REPORTS_NOTE_COLUMN`, `REPORTS_CHECKED_COLUMN`, `CONSENSUS_SOURCE_LABEL` | `"유의 사항"`, `"확인"`, `"FnGuide"` | `backend.py` | 리포트 표 선택 열 이름(app 캡션 조건도 이 상수로 검사), 일별 기록 표 출처 값 |
| `WIDE_BAND_PCTP` (다시 내보냄) | `forecaster.WIDE_BAND_PCTP` (`30.0`) | `backend.py` | app의 '분석 참고 (주의)' 배너 기준 (app은 forecaster를 import하지 않음) |
| `DEFAULT_MODEL_NAME`, `EFFORT_SUPPORTED_MODELS`, `CLAUDE_MAX_TOKENS`, `CLAUDE_TIMEOUT_SEC`, `CLAUDE_EFFORT`, `CLAUDE_MAX_ATTEMPTS`, `RETRY_BASE_WAIT_SEC`, `RETRY_AFTER_MAX_SEC`, `PARSE_RETRY_COUNT` | `"claude-haiku-5-5"`, `("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5")`, `2000`, `20.0`, `"low"`, `3`, `1.0`, `10.0`, `1` | `llm_module.py` | LLM 모델, 호출, 재시도 설정 (5.1) |
| `BRIEF_ITEM_SEPARATOR`, `BRIEF_BANNED_PHRASES`, `ALLOWED_EXTRA_NUMBERS`, `LLM_STATUS_*` | `"\n"`, `("매수", "매도")`, `("3", "4", "12")`, 5.1 상태 코드 14개 | `llm_module.py` | 브리프 검증과 LLM 상태 (4.5, 5.1) |
| `BRIEF_TEMPLATES` | 문장 틀 3개 (4.5) | `llm_module.py` | LLM 실패 때 대체 브리프, mock 브리프 |

- 이름 규칙: 표 열 목록은 `<표 이름 대문자>_COLUMNS` 튜플, 빈 표는 `_empty_<표 이름>_table()`로 짓습니다.

---

## 3. 표 스키마

### 3.1 `raw_exports` (수출 원자료, API 최근분만 임시 저장)

- 만드는 곳 -> 쓰는 곳:
  - CLI 경로: `fetch_regional_exports` -> (`refresh_data`가 `data/raw_exports_last.csv` 보관) -> `clean_exports`
  - 앱 경로: 업로드 CSV -> `read_uploaded_csv`(모든 값 문자열, 빈칸 `""`) -> `import_exports` -> `clean_exports`
- 열: 원자료 열 이름 그대로 + `collected_at`(str `"YYYY-MM-DD"`, `fetch_regional_exports`가 실행일로 채움; 앱 업로드는 정제 뒤 `collected_at` 열이 없을 때만 `import_exports`가 올린 날짜로 채움).
- 열 매핑(`RAW_COLUMN_CANDIDATES`): 필수 원자료 열 3개(`ym`, `region`, `export_usd`)와 선택 열 1개(`hs_code`)를 아래 후보 순서로 찾습니다.
  - `ym`: `ym`, `priodTitle`, `year`, `yymm`, `statYymm`, `기간`, `년월`
  - `region`: `region`, `sggNm`, `sgguNm`, `sigunguNm`, `시군구`, `지역`
  - `hs_code`: `hs_code`, `hsSgn`, `hsCd`, `hsCode`, `품목코드`, `HS코드` (없으면 `"854232"`로 간주)
  - `export_usd`: `export_usd`, `expUsdAmt`, `expDlr`, `수출금액`, `수출금액(달러)`, `수출금액(천달러)`
- 단위 환산(`AMOUNT_MULTIPLIERS`): `expUsdAmt`와 `수출금액(천달러)` 열은 1,000을 곱해 달러 단위로 환산하고, 나머지 열은 달러 단위로 봅니다.
- 0행 처리: `fetch_regional_exports`는 응답 행이 없으면 `collected_at` 열만 있는 0행 표를 돌려주고, `clean_exports`는 0행 입력에 열 검사 없이 `_empty_exports_table()`을 돌려줍니다.

### 3.2 `exports` (지역별 월 수출)

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `ym` | str | `"YYYY-MM"` | 불가 |
| 2 | `region` | str | `ALLOWED_REGIONS` 중 하나 (`"이천시"`, `"청주시"`) | 불가 |
| 3 | `hs_code` | str | `TARGET_HS_CODE` (`"854232"`), 숫자로 바꾸지 않음 | 불가 |
| 4 | `export_usd` | float64 | 달러, 0 이상 유한한 값. 0은 유효한 값 | 불가 |
| 5 | `collected_at` | str | `"YYYY-MM-DD"`, 수집과 업로드 날짜(관세청 공표일 아님) | 허용 (가장 오래된 것으로 봄) |

- 키: `ym + region + hs_code` / 정렬: `ym`, `region`, `hs_code` **[V1 변경: V1은 ym만]**
- 만드는 곳 -> 쓰는 곳: `clean_exports` -> `upsert_records` -> `data/exports.csv` -> `aggregate_quarterly`, `detect_anomaly`, 수출 차트(`exports_chart_table`, `exports_chart_long`)
- 지역과 품목 정제 규칙:
  - 이천시(`이천`), 청주시(`청주|상당구|서원구|흥덕구|청원구`)와 `hs_code`가 `"854232"`로 시작하는 행만 남기고 `hs_code`를 `"854232"`로 통일합니다.
  - 같은 달, 지역, 수집일에 시 단위 합계 행(`hs_code == "854232"`이며 `"구"`로 끝나지 않음)이 있으면 합계 행만 쓰고, 세부 행(구 단위 또는 10단위 품목)만 있으면 합산합니다.
  - 같은 키가 여러 수집일로 들어오면 `clean_exports`는 가장 최근 `collected_at` 행을, `upsert_records`는 새 자료 쪽 행을 남깁니다.
- 열은 찾았으나 모든 행에서 `ym` 또는 `region`을 읽지 못하면 조용히 0행이 되지 않도록 `"월 형식 오류:"` 또는 `"지역 형식 오류:"` `ValueError`를 냅니다.
- 빠진 달을 0으로 채우지 않습니다. 한 지역만 있는 달도 저장은 하지만, 분기 집계와 이상치 판정에서는 "자료가 없는 달"로 봅니다.

### 3.3 `fx` (일별 원/달러 환율)

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `date` | str | `"YYYY-MM-DD"` | 불가 |
| 2 | `usdkrw` | float64 | 1달러당 원, 0 초과 유한한 값 | 불가 |

- 키: `date` / 정렬: `date`
- 만드는 곳 -> 쓰는 곳: `fetch_fx_rates` -> `upsert_records` -> `data/fx.csv` -> `aggregate_quarterly`
- 주말과 공휴일처럼 값이 없는 날은 행이 없습니다. 앞 값이나 0으로 채우지 않습니다.
- 응답에 같은 `date`가 여러 번 오면 나중 행을 남깁니다. 날짜나 값이 잘못됐거나 0 이하인 행은 제외합니다.
- 0행: ECOS 응답이 `INFO-200`(데이터 없음)이거나 유효한 행이 없으면 dtype을 지정한 0행 표를 돌려줍니다.

### 3.4 `actuals` (분기 확정 매출, 팀 수기)

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `quarter` | str | `"YYYYQn"`, 중복 불가 | 불가 |
| 2 | `revenue_krw` | float64 | 원 단위, 연결 기준 3개월 매출, 0 초과 | 불가 |
| 3 | `announced_date` | str | `"YYYY-MM-DD"`, 잠정실적 공정공시일 | 불가 |

- 키: `quarter` / 정렬: `quarter`
- 만드는 곳 -> 쓰는 곳: 팀원이 DART 공시로 작성 -> `load_actuals` -> `estimate_revenue`, `map_consensus_quarters`, `run_consensus`, `consensus_window`, `run_reports`, `check_reports`
- `load_actuals`는 `utf-8-sig`로 읽고 빈 줄은 무시하되 실제 파일 행 번호를 유지하며, 잘못된 행을 모아 한 번에 `ValueError`를 냅니다(`"필수 열 누락:"`, `"actuals.csv 인코딩 오류:"`, `"actuals.csv 형식 오류:"`, `"actuals.csv 분기 중복:"`). `revenue_krw`의 천 단위 쉼표는 지우고 읽습니다.
- 작성 규칙: DART 표의 백만 원 단위를 원 단위로 환산해 적습니다. 4분기 = 사업보고서 연간 매출 - 3분기보고서 누적 매출.

### 3.5 `quarterly` (분기 집계, 저장 안 함)

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `quarter` | str | `"YYYYQn"`, `lag_months`를 적용한 귀속 분기 | 불가 |
| 2 | `export_usd` | float64 | 두 지역이 모두 있는 달의 수출 합계(달러) | 불가 |
| 3 | `months_available` | int64 | 1~3, 합계에 들어간 달 수 | 불가 |
| 4 | `fx_avg` | float64 | 그 분기에 값이 있는 날의 `usdkrw` 평균 | 허용 (환율 자료가 없는 분기) |

- 키: `quarter` / 정렬: `quarter`
- 만드는 곳 -> 쓰는 곳: `aggregate_quarterly` -> `estimate_revenue`, `export_conversion`, `quarterly_display_table`
- 수출 자료가 하나도 없는 분기는 행을 만들지 않습니다. **[V1 변경]** 그래서 `months_available`은 1\~3만 나옵니다(V1은 0\~3). `estimate_revenue`가 "행 없음"을 `no_data`로 처리합니다.
- `lag_months`는 0 이상의 정수만 허용합니다(음수, `bool`, 비정수는 `ValueError`). `lag_months`는 수출에만 적용하고 `fx_avg`는 그 분기 실제 날짜들의 평균입니다.

### 3.6 `forecasts` (예측 이력)

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `quarter` | str | 대상 분기 `"YYYYQn"` | 불가 |
| 2 | `as_of` | str | 예측을 실행한 날 `"YYYY-MM-DD"` | 불가 |
| 3 | `estimate_krw` | float64 | 원 | `status`가 `"ok"`가 아니면 빈칸 |
| 4 | `lower_krw` | float64 | 원 | 위와 같음 |
| 5 | `upper_krw` | float64 | 원 | 위와 같음 |
| 6 | `qoq_change_pct` | float64 | % | 위와 같음. 직전 분기 실적이 없어도 빈칸 |
| 7 | `ratio_used` | float64 | 적용 비율 (`ratio_rule`로 정한 값, 4.1). 화면 이름은 '수출 대비 매출 배수' | `status`가 `"ok"`가 아니면 빈칸 |
| 8 | `months_available` | int64 | 0~3 | 불가 |
| 9 | `status` | str | `forecast`의 `status` | 불가 |

- 키: `quarter + as_of` (같은 날 다시 실행하면 덮어씀) / 정렬: `quarter`, `as_of`
- 만드는 곳 -> 쓰는 곳: `run_forecast`가 `forecast` dict에 `as_of`를 붙여 1행을 만듦 -> `upsert_records` -> `data/forecasts.csv` 저장 -> `history_display_table`
- **[V1 변경]** `qoq_change_pct` 열을 추가했습니다. `forecast` dict 키가 14개로 늘었지만(4.1) 저장 열은 `FORECASTS_COLUMNS` 9개 그대로 유지합니다.
- `status == "no_data"`이면 이력에 저장하지 않습니다. `None`이 든 dict로 만든 행은 저장 전에 숫자 열 5개(`FORECASTS_FLOAT_COLUMNS`)를 `float64`로 변환합니다.

### 3.7 `transcripts` (컨콜 텍스트)

- `data/transcripts/YYYYQn.txt`, UTF-8(`utf-8-sig` 읽기), 분기당 1개. 파일 이름은 실적을 발표한 분기입니다(`2026Q3.txt` = 3분기 실적발표, 4분기 전망 포함).
- 대상 분기가 `2026Q4`이면 `run_forecast`가 직전 분기 파일 `2026Q3.txt`를 읽어 `extract_guidance`에 넘깁니다. 파일이 없으면 빈 문자열을 넘기고(`empty_input` -> `판단불가`), UTF-8로 읽지 못하면 `"컨콜 파일 인코딩 오류:"` `ValueError`를 냅니다.

### 3.8 `consensus` (분기 매출 컨센서스) **[Must ②]**

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `quarter` | str | 컨센서스가 가리키는 실제 분기 `"YYYYQn"` | 불가 |
| 2 | `consensus_date` | str | 컨센서스 기준일 `"YYYY-MM-DD"` | 불가 |
| 3 | `consensus_revenue_krw` | float64 | 원 단위, `REVENUE_MIN_KRW`(`1e9`, 10억 원) 이상 | 불가 |
| 4 | `source` | str | `"FnGuide 분기 컨센서스 FQk"` (화면 일별 기록 표에는 `CONSENSUS_SOURCE_LABEL`로 표시) | 불가 |
| 5 | `source_url` | str | `"https://"` 또는 `"http://"`로 시작 | 허용 |
| 6 | `recorded_by` | str | 만든 주체 (`"convert_fnguide.py"`) | 불가 |
| 7 | `checked_by` | str | 원본과 대조한 팀원의 GitHub ID나 이니셜(실명 금지). `recorded_by`와 달라야 함. 대조 전 `"확인필요"` | 불가 |

- 키: `quarter + consensus_date` / 정렬: `quarter`, `consensus_date`
- 만드는 곳 -> 쓰는 곳: FnGuide 엑셀 -> `load_fnguide_excel` -> `map_consensus_quarters` -> `convert_fnguide.py`가 `data/consensus.csv` 저장 후 `load_consensus`로 재검증 -> `backend._read_consensus` -> `select_consensus`, `run_consensus`, `quarter_track_table`, `reports_checks`
- 분기 매핑: 날짜 `d`의 `FQk` = (`actuals`에서 `announced_date <= d`인 마지막 분기) + `k`. `FQ1` 분기가 끝난 지 `ANNOUNCE_LAG_LIMIT_DAYS`(60)일이 지났는데 `actuals`에 실적이 없거나 `d` 이전 발표 분기가 없으면 `"actuals.csv 갱신 필요:"` `ValueError`를 냅니다.
- 원 단위 값은 억원 × `1e8`을 정수로 반올림해 저장합니다.
- `load_consensus`는 7개 열 밖의 열을 `"허용되지 않은 열"`로 거부하고, 빈 줄은 무시하되 실제 파일 행 번호를 유지해 행 오류를 모아 알리며, 하나라도 있으면 파일 전체를 읽지 않습니다.

### 3.9 `reports` (증권사 리포트 요약, 팀 수기) **[Must ③]**

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `quarter` | str | 추정 대상 분기 `"YYYYQn"` (분기 고정 없음) | 불가 |
| 2 | `broker` | str | 증권사 이름(같은 증권사는 같은 표기로 통일) | 불가 |
| 3 | `published_date` | str | 리포트 발간일 `"YYYY-MM-DD"` | 불가 |
| 4 | `report_revenue_krw` | float64 | 대상 분기 매출 추정(원 단위), `REVENUE_MIN_KRW`(`1e9`, 10억 원) 이상 | 불가 |
| 5 | `key_point` | str | 매출 전망 핵심 근거 한 줄, `1~50자`(`KEY_POINT_MAX_LEN`), 줄바꿈(`\n`, `\r`) 금지 | 불가 |
| 6 | `source_url` | str | 리포트 원문 링크 (`"https://"` 또는 `"http://"`로 시작) | 불가 |
| 7 | `recorded_by` | str | 정리한 팀원 ID 또는 AI 정리 주체(실명 금지) | 불가 |
| 8 | `checked_by` | str | 원문 PDF와 대조한 다른 팀원의 GitHub ID나 이니셜(`recorded_by`와 달라야 함). 대조 전 `"확인필요"` | 불가 |

- 키: `quarter + broker + published_date` / 정렬: `quarter`, `broker`, `published_date`
- 만드는 곳 -> 쓰는 곳: 리포트 PDF(`reports_pdf/`, git 제외) -> 앱 밖 AI 정리(`prompts/report_manual_summary.md`) -> 다른 조원 대조 -> `python backend.py --check-reports` -> `data/reports.csv` -> `load_reports` -> `select_reports`, `summarize_reports`, `run_reports`
- **작성 규칙:** 같은 증권사는 같은 표기로 쓰고, `key_point`는 쉼표 대신 `' / '`로 나누며, 같은 증권사의 새 리포트는 기존 줄을 고치지 않고 새 줄로 더합니다(화면은 증권사별 최신 1건만 씀).
- **금지 열 계약:** 원문, 발췌, 투자의견, 목표주가, 애널리스트 이름 열은 두지 않습니다. 8개 열 밖의 열이 있으면 `load_reports`가 `"reports.csv 허용되지 않은 열: <열> (원문, 투자의견, 목표주가, 애널리스트 이름은 저장하지 않습니다)"` `ValueError`로 거부합니다. 행 오류는 행 번호와 함께 모아 알리고, 하나라도 있으면 파일 전체를 읽지 않습니다.
- `checked_by`가 `CHECK_PENDING`(`"확인필요"`)인 행도 읽고 집계에는 포함하며, 화면 표에 `"확인 전"`으로 표시합니다. 모든 행이 확인되면 `"확인"` 열을 숨깁니다.

### 3.10 `FnGuide 원자료` (`load_fnguide_excel` 반환, 저장 안 함) **[Must ②]**

| 순서 | 열 | dtype | 규칙 | 결측 |
| --- | --- | --- | --- | --- |
| 1 | `date` | str | `"YYYY-MM-DD"` | 불가 |
| 2~5 | `fq1`, `fq2`, `fq3`, `fq4` | float64 | 억원 단위 매출 컨센서스 | 허용 (`NaN`) |

- 키: `date` / 정렬: `date`
- 만드는 곳 -> 쓰는 곳: FnGuide 엑셀(`*.xlsx`) -> `load_fnguide_excel` -> `map_consensus_quarters` (`convert_fnguide.py` 앱 밖 도구 전용)

### 3.11 화면용 표와 차트 표 (`backend` 표시 함수 반환, 저장 안 함)

app은 아래 표를 받아 그대로 그린다. 열 이름이 곧 화면 머리글이고, 값은 모두 표시용 문자열이다(차트 표의 숫자 열 제외). 값이 없으면 `"-"`, 분기 칸은 `quarter_text` 표기, 내부 상태 코드는 넣지 않는다(1.1).

| 함수 | 열 (순서대로) | 값 규칙 |
| --- | --- | --- |
| `quarterly_display_table(quarterly)` | `분기`, `수출(억 달러)`, `반영된 수출 개월`, `평균 환율(원)` | 분기 `"2026년 4분기"`, 수출 소수 첫째 자리, 개월 int, 환율 소수 둘째 자리 |
| `history_display_table(history)` | `분기`, `실행일`, `알트 예상 매출(조 원)`, `하한(조 원)`, `상한(조 원)`, `지난 분기 대비`, `수출 대비 매출 배수`, `반영된 수출 개월`, `상태` | 상태는 `HISTORY_STATUS_LABELS`(`"예측 완료"`, `"과거 실적 부족"`, `"수출 자료 없음"`) |
| `exports_display_table(exports)` | `월`, `지역`, `수출(억 달러)`, `수집일` | 수출 소수 둘째 자리, 수집일 없으면 `"-"` |
| `consensus_display_table(history)` | `기준일`, `증권가 예상 평균(조 원)`, `출처` | 출처는 `CONSENSUS_SOURCE_LABEL`(`"FnGuide"`) |
| `track_display_table(track)` | `분기`, `기준 시점`, `실제 매출(조 원)`, `알트 예상(범위, 조 원)`, `증권가 예상(조 원)`, `알트 판정`, `적중` | 기준 시점: 과거 `"3개월 반영 2026-10-16"`, 대상 분기 `"현재 예상 2026-12-19 (2개월 반영)"` / 알트 판정은 `VERDICT_LABELS` / 적중 `"O"`, `"X"`, `"-"` / 서프라이즈 열 없음 |
| `track_chart_long(track)` | `quarter`, `series`, `stage`, `stage_label`, `trillion`, `lower`, `upper` (7열) | `quarter`는 `"YYYYQn"`(차트 축), `series`는 `TRACK_SERIES_LABELS` 값, `stage`는 `"t3"`/`"현재"`(필터용), `stage_label`은 `TRACK_STAGE_LABELS` 값(툴팁용), `lower`, `upper`는 알트 행만 |
| `consensus_timeline_table(...)` | `kind`, `name`, `date`, `revenue_trillion` | `kind`는 `KIND_CONSENSUS`/`KIND_BROKER`/`KIND_ALT` / `name`은 증권사명, `"증권가 예상 평균"`, `"알트 예상 매출"`, 실적 발표 뒤 `"알트 예상 매출 (실적 발표 뒤 다시 계산)"` |
| `revenue_comparison_table(...)` | `kind`, `name`, `revenue_trillion`, `export_100m_usd`, `date` | `kind`는 위와 같음 / `name`은 증권사명, `"증권가 예상 평균"`, `"알트 예상 매출"` (차트 Y축에 그대로 보임) |
| `reports_display_table(...)` | `증권사`, `발간일`, `매출 예상(조 원)`, [`발간일 증권가 예상(조 원)`, `증권가 예상 대비`], [`필요한 수출(억 달러)`], [`유의 사항`], `핵심 포인트`, `원문`, [`확인`] | 대괄호 열은 인자나 자료가 있을 때만. `유의 사항`은 `REPORTS_NOTE_COLUMN`, `확인`은 `REPORTS_CHECKED_COLUMN`(값 `"확인 전"`, `"팀 확인"`) |
| `exports_chart_table`, `exports_chart_long` | 넓은 표(index `ym`, 열 지역), 긴 표 `ym`, `region`, `export_100m_usd` | 억 달러 float, 빈 달 채우지 않음 |

- **`timeline_chart_meta(timeline, window)` 반환 (6키):** `start`, `end`(str: 제목에 쓰는 실제 자료 기간, `KIND_ALT` 행 제외), `x_start`, `x_end`(str: X축 범위, 자료 마지막 날 + 1일, 하루뿐이면 시작 하루 전부터), `broker_count`(int), `major_brokers`(list[dict]: `name`, `date`, `revenue_trillion`, `label` 예 `"유안타증권 (147.1조)"`, 최고와 최저 2개, 1곳뿐이면 1개). 0행이면 `window`의 날짜로 채우고 `broker_count = 0`, `major_brokers = []`, 날짜도 없으면 `""`. 예외 없음.
- **`reports_highlights` 반환 (list[str], 최대 8개):** 문장 형식은 설계 문서 3장 표 3-14를 따른다. app은 바꾸지 않고 그린다.

---

## 4. dict 스키마

### 4.1 `forecast` (`estimate_revenue` 반환, 14키)

| 키 | 타입 | 규칙 |
| --- | --- | --- |
| `quarter` | str | 받은 `target_quarter` 그대로 |
| `estimate_krw` | float, None | 중앙값(원). `lower_krw <= estimate_krw <= upper_krw` |
| `lower_krw` | float, None | 하한(원) |
| `upper_krw` | float, None | 상한(원) |
| `qoq_change_pct` | float, None | 직전 분기 실적 대비 % |
| `ratio_used` | float, None | 적용 비율 (`ratio_rule`로 정함) |
| `months_available` | int | 0~3, 대상 분기에 반영된 수출 개월 수 |
| `status` | str | `"ok"`, `"no_data"`, `"insufficient_history"` |
| `ratio_rule` | str | 실제로 적용한 규칙 `"avg"`, `"last"`, `"drift"` (`auto`이면 고른 규칙 이름) |
| `band_method` | str, None | `"past_error"`(기본), `"ratio_range"`(채점 과거 분기가 `BAND_MIN_ERRORS` 미만) |
| `band_half_width_pct` | float, None | 과거 오차 범위의 반폭 `h x 100` (`ratio_range`이면 `None`) |
| `band_error_count` | int | 범위 계산에 쓴 과거 분기 수 |
| `ratio_lower_krw` | float, None | 기준 비율 최소 하한 (비교용) |
| `ratio_upper_krw` | float, None | 기준 비율 최대 상한 (비교용) |

- 시그니처: `estimate_revenue(quarterly_df, actuals_df, target_quarter, ratio_rule="auto", exports_df=None)`. `ratio_rule`이 `RATIO_RULES` 밖이면 `ValueError`.
- `status`가 `"ok"`가 아니면 숫자 키(`estimate_krw`, `lower_krw`, `upper_krw`, `qoq_change_pct`, `ratio_used`, `band_half_width_pct`, `ratio_lower_krw`, `ratio_upper_krw`)와 `band_method`는 `None`, `band_error_count`는 `0`입니다.

| `status` | 언제 | 숫자 키 | `months_available` |
| --- | --- | --- | --- |
| `"ok"` | 계산 성공 | `estimate`, `lower`, `upper`, `ratio_used` 채움. `qoq_change_pct`는 직전 분기 실적이 있고 0이 아닐 때만 | 1~3 |
| `"no_data"` | `target_quarter` 형식 오류 / 대상 행 없음 / `months_available` 결측 또는 0 이하 / 대상 행 `export_usd`나 `fx_avg` 결측 | 모두 `None` | 대상 행 값 (행 없거나 0 이하면 `0`) |
| `"insufficient_history"` | 기준 분기가 `RATIO_WINDOW`(4)개 미만 | 모두 `None` | 대상 행 값 |

- 기준 분기: 대상 분기보다 앞서고, `actuals`에 `revenue_krw`가 결측이 아닌 실적이 있고, `months_available == 3`, `export_usd > 0`, `fx_avg > 0`인 분기 중 가장 최근 4개.
- 적용 비율: `avg`(평균), `last`(최근 비율), `drift`(최근 비율 × `exp(로그 비율 변화 평균)`), `auto`(기본: 앞선 기준 분기들을 각 규칙으로 재추정해 절대 오차 평균이 최소인 규칙, 동점이면 `avg`, `last`, `drift` 순, 채점 분기 없으면 `avg`).
- 범위(`past_error`): 기준 분기 각각을 그 앞 정보만으로 추정했을 때의 `|실제/추정 - 1|` 중 `BAND_COVERAGE`(60%) 분위수를 `h`로 두고 `중앙값 x (1 ± h)`. 대상 분기 수출이 3개월 미만이고 `exports_df`가 있으면 앞 `months_available`개월로 채웠을 때의 오차도 함께 반영합니다(단, 앞 `months_available`개월 수출 합이 0 이하이거나 3개월 자료가 없는 과거 분기는 채점에서 건너뜀).
- 범위(`ratio_range`): 채점된 과거 분기가 `BAND_MIN_ERRORS`(3)개 미만이면 기준 비율과 적용 비율의 최솟값~최댓값으로 계산합니다.
- 대상 분기와 그 이후의 실적은 읽지 않습니다(미래 정보 누수 방지). 가이던스는 계산에 쓰지 않습니다.

### 4.2 `anomaly` (`detect_anomaly` 반환, 5키)

| 키 | 타입 | 규칙 |
| --- | --- | --- |
| `ym` | str | 받은 `target_ym` 그대로 |
| `yoy_pct` | float, None | 대상 월의 전년 동월 대비 증가율(%) |
| `z_score` | float, None | `(yoy_pct - 직전 12개월 전년동월비 평균) / 표본 표준편차` |
| `is_anomaly` | bool | `abs(z_score) > threshold`이면 `True` |
| `reason` | str | `"정상"`, `"급증"`, `"급감"`, `"데이터 부족"` |

- 판정: `abs(z) > threshold`일 때만 이상치이고, 같으면 `"정상"`입니다. `z > 0`이면 `"급증"`, `z < 0`이면 `"급감"`입니다.
- 함수 진입 시 `threshold`를 즉시 검사합니다: `bool`이거나 숫자가 아니면 `TypeError`, `NaN` 또는 무한대이면 `ValueError`.
- `"데이터 부족"` 조건 5가지: (1) `target_ym` 형식 오류, (2) `exports_df`가 DataFrame이 아니거나 0행이거나 필수 열(`ym`, `region`, `export_usd`) 누락, (3) 대상 월과 앞 24개월(총 25개월) 중 두 지역 모두 있는 달이 빠짐, (4) 12개월 전 월 합계가 0, (5) 직전 12개월 전년동월비 표본 표준편차가 `STD_EPSILON`(`1e-9`) 미만(이 경우에만 `yoy_pct`를 채우고 나머지는 `None`).
- 평균과 표준편차는 경계 판정 재현성을 위해 `sum / n`, `math.sqrt(sum((v - m)**2) / (n - 1))`으로 계산합니다.

### 4.3 `guidance` (`extract_guidance` 반환, 8키)

| 키 | 타입 | 허용값, 규칙 | 기본값 |
| --- | --- | --- | --- |
| `status` | str | `"ok"`, `"empty_input"`, `"parse_error"` | |
| `target_quarter` | str, None | `"YYYYQn"` 형식이 아니면 `None` | `None` |
| `dram_bit_growth_pct` | float, None | D램 출하 증가율 전망(%), `-50~100`. `bool`, 비숫자, 비유한, 범위 밖이면 `None` | `None` |
| `nand_bit_growth_pct` | float, None | 낸드, 같은 규칙 | `None` |
| `price_outlook` | str | `"상승"`, `"보합"`, `"하락"`, `"언급없음"`, `"NA"`(추출 실패와 허용값 밖) | `"NA"` |
| `hbm_comment` | str | 100자 이내, 없으면 `""` | `""` |
| `evidence` | list[str] | 근거 원문 문장, 앞에서부터 최대 3개 | `[]` |
| `llm_status` | str | LLM 호출 결과 (5.1 `LLM_STATUS_*`). 빈 입력이면 `"skipped"` | `"skipped"` |

- 빈 입력(`None`, 공백뿐, 문자열 아님)이면 LLM을 부르지 않고 `status = "empty_input"`, `llm_status = "skipped"`를 반환합니다.
- 응답 JSON에 `GUIDANCE_KEYS` 6개 키 중 하나라도 빠지면 해석 실패(`parse_error`, 1회 재요청 후에도 실패하면 `status = "parse_error"`)입니다. `status != "ok"`이면 `target_quarter`~`evidence` 6개 키는 모두 기본값입니다.
- `"NA"`와 `"언급없음"`을 섞지 않습니다.
- mock 모드에서는 `hbm_comment`(비어 있지 않을 때)와 `evidence` 각 문장 앞에 `"[MOCK] "`이 붙습니다(100자 제한은 표식 포함).

### 4.4 `consistency` (`compare_guidance` 반환, 3키)

| 키 | 타입 | 허용값 |
| --- | --- | --- |
| `status` | str | `"일치"`, `"불일치"`, `"판단불가"` |
| `forecast_direction` | str, None | `"상승"`, `"보합"`, `"하락"`, `None` |
| `guidance_direction` | str, None | `"상승"`, `"하락"`, `None` |

- 예측 방향: `forecast["status"] == "ok"`이고 `qoq_change_pct`가 유한 숫자일 때 `+2` 초과 `"상승"`, `-2` 미만 `"하락"`, `-2` 이상 `+2` 이하 `"보합"`.
- 가이던스 방향(D램 기준): `guidance["status"] == "ok"`일 때 `price_outlook == "상승"`이고 `dram_bit_growth_pct`가 `None` 또는 `>= 0`이면 `"상승"`, `"하락"`이고 `None` 또는 `<= 0`이면 `"하락"`, 그 밖은 `None`.
- 두 방향 중 하나가 `None`이거나 예측이 `"보합"`이면 `"판단불가"`, 같으면 `"일치"`, 다르면 `"불일치"`. 어떤 비정상 입력에도 예외를 내지 않습니다.

### 4.5 `brief` (`generate_brief`, str)와 `brief_detail` (`generate_brief_detail`, 6키)

| 키 | 타입 | 규칙 |
| --- | --- | --- |
| `brief` | str | 개조식 3~5항목을 `BRIEF_ITEM_SEPARATOR`(`"\n"`)로 이은 문자열 (`ok`가 아니면 안내 1문장) |
| `llm_status` | str | `LLM_STATUS_*` (5.1) |
| `llm_message` | str | 화면 안내 문장 (성공, mock, skipped이면 `""`, `LLM_STATUS_MESSAGES` 참조) |
| `retryable` | bool | 화면에 `'AI 브리프 다시 받기'` 버튼을 표시할지 여부 |
| `used_fallback` | bool | 형식, 숫자, 금지 표현 실패로 `BRIEF_TEMPLATES` 3항목으로 대체했는지 여부 |
| `usage` | dict, None | 실제 호출 성공 시 `{"model": str, "input_tokens": int, "output_tokens": int}`, 그 외 `None` |

- `generate_brief`는 `generate_brief_detail`의 `brief`만 돌려주는 얇은 래퍼(V1 시그니처 유지)입니다.
- `forecast["status"]`가 `"ok"`가 아니면 LLM을 부르지 않고(`llm_status = "skipped"`) 아래 고정 문장을 돌려줍니다.
  - `no_data`: `"대상 분기 수출 자료 없음 → 매출 추정 불가"`
  - `insufficient_history`: `"비교할 과거 실적 4개 분기 미만 → 매출 추정 불가"`
- 검증 규칙: (1) 비어 있지 않은 문자열 3~5개(실패 시 1회 재요청 -> `parse_error`), (2) 문장 속 모든 숫자가 `facts` 값 속 숫자 또는 `ALLOWED_EXTRA_NUMBERS`(`"3"`, `"4"`, `"12"`) 안에 있어야 함(전각 숫자 포함), (3) `BRIEF_BANNED_PHRASES`(`"매수"`, `"매도"`) 금지. (2), (3) 위반 시 `validation_failed`로 기록하고 `BRIEF_TEMPLATES`로 대체합니다.
- `BRIEF_TEMPLATES` 3개: `"{quarter} 예상 매출 {estimate} (범위 {range}), 지난 분기 대비 {qoq}"`, `"근거: 수출 {months} 반영 × 최근 4개 분기 실적으로 정한 수출 대비 매출 배수 {ratio}"`, `"최근 월 이천, 청주 메모리 수출 전년 동월 대비 {export_yoy} (급등락 여부 {anomaly}), 회사 전망 비교 {consistency}"`. 한 항목 안에서 사실을 잇는 기호는 쉼표입니다.
- `"투자 권유가 아님"` 고지(`DISCLAIMER`)는 브리프에 넣지 않고 화면(`app.py`)과 CLI(`backend.py`)가 붙입니다.
- mock 모드에서는 LLM이 만든 각 항목 앞에 `"[MOCK] "`이 붙습니다. 코드가 만든 안내 문장과 템플릿 대체 문장에는 붙지 않습니다.

### 4.6 `consensus` (`select_consensus` 반환, 6키) **[Must ②]**

| 키 | 타입 | 규칙 |
| --- | --- | --- |
| `quarter` | str | 받은 `target_quarter` 그대로 |
| `status` | str | `"ok"`, `"no_consensus"` |
| `consensus_revenue_krw` | float, None | 대상 분기에서 `consensus_date <= as_of`인 마지막 기록(원) |
| `consensus_date` | str, None | 그 기록의 기준일 `"YYYY-MM-DD"` |
| `source` | str, None | 출처 (결측 시 `""`) |
| `source_url` | str, None | 빈칸과 `NaN`이면 `None` |

- `as_of` 뒤의 기록은 읽지 않습니다. 인자 형식이 틀리거나 선택된 행의 금액이 `bool`, 비숫자, 비유한(`NaN`, 무한대)이면 예외 없이 `no_consensus`를 반환합니다. 필수 열(`quarter`, `consensus_date`)이 없는 표는 `KeyError`를 그대로 올립니다.

### 4.7 `comparison` (`compare_consensus` 반환, 5키) **[Must ②]**

| 키 | 타입 | 규칙 |
| --- | --- | --- |
| `status` | str | `"ok"`, `"no_forecast"`, `"no_consensus"` |
| `verdict` | str | `"상회 전망"`, `"부합"`, `"하회 전망"`, `"비교 불가"` |
| `gap_pct` | float, None | `(추정 / 컨센서스 - 1) x 100` (표시용, 판정에 미사용) |
| `band_width_pctp` | float, None | `(상한 - 하한) / 추정 x 100` (`no_forecast`면 `None`, `no_consensus`면 계산) |
| `wide_band` | bool | `band_width_pctp > WIDE_BAND_PCTP(30.0)` |

- `no_forecast`: `forecast["status"] != "ok"`, 또는 `estimate_krw`/`lower_krw`/`upper_krw` 중 유효한 숫자가 아니거나 `estimate_krw <= 0`이거나 `not (lower_krw <= estimate_krw <= upper_krw)`인 경우.
- `no_consensus`: 예측은 유효하나 `consensus["status"] != "ok"`이거나 `consensus_revenue_krw`가 양수 유한 숫자가 아닌 경우.
- 판정: `컨센서스 < 하한` -> `"상회 전망"`, `하한 <= 컨센서스 <= 상한` -> `"부합"`, `컨센서스 > 상한` -> `"하회 전망"`, 그 밖 -> `"비교 불가"`. 예외를 내지 않습니다.

### 4.8 `actual` (`compare_actual` 반환, 4키) **[Must ②]**

| 키 | 타입 | 규칙 |
| --- | --- | --- |
| `status` | str | `"ok"`, `"no_forecast"`, `"no_actual"` |
| `actual_krw` | float, None | 같은 분기 확정 실적(원) |
| `error_pct` | float, None | `(추정 / 실적 - 1) x 100` |
| `position` | str, None | `"범위 안"`, `"범위 위"`, `"범위 아래"` (실적의 알트 범위 대비 위치) |

- `no_forecast` 조건은 4.7과 같습니다. 분기가 다르거나 `revenue_krw`가 양수 유한 숫자가 아니면 `no_actual`. 예외를 내지 않습니다.

### 4.9 `run_consensus`, `consensus_window`, 사후 검증 **[Must ②]**

- **`run_consensus(forecast, as_of, data_dir, actuals=None)` 반환 (10키):**
  - `quarter`(str | None), `as_of`(str), `timepoint`(`"t1"`/`"t2"`/`"t3"`/`None`, 반영 개월 수 기준), `timepoint_by_date`(`"t1"`/`"t2"`/`"t3"`/`None`, 예측 실행일 기준), `timepoint_note`(str | None, 반영 개월 시점이 날짜 시점보다 이를 때 안내. 예 `"예측 실행일 기준으로는 수출 2개월 반영 시점인데 1개월만 반영됨 → 수출 CSV 갱신 확인"`), `consensus`(4.6), `comparison`(4.7), `actual`(4.8), `facts`(표시용 문자열 11개: `quarter`, `estimate`, `range`, `consensus`, `consensus_date`, `source`, `gap`, `band_width`(`"34.0%"`, `%p` 아님), `verdict`(내부 판정 키, 화면은 `VERDICT_LABELS`로 바꿈), `timepoint`, `actual_error`, 값 없으면 `"-"`), `history`(DataFrame: 대상 분기의 `consensus_date <= as_of` 전체 기록, 자르지 않음).
- **`consensus_window(consensus_view, forecast_result)` 반환 (9키):**
  - 대상 분기가 FnGuide FQ1이었던 표시 기간 규칙(시작: 직전 분기 실적 발표일, 없으면 분기 첫날; 끝: `as_of`와 이 분기 실적 발표 전날 중 이른 날).
  - 키: `quarter`(str | None), `start`(str | None), `end`(str | None), `start_basis`(`"직전 분기 실적 발표일"`/`"분기 첫날"`/`None`), `announced_date`(str | None), `posthoc`(bool), `last_data_date`(str | None), `points`(int), `notes`(list[str]: 사용자용 안내, 내부 파일과 도구 이름 없음, 분기는 화면 분기 표기. 문장은 설계 문서 3장 표 3-9).
- **`consensus_timeline_table` 반환 표 (4열):** `kind`(`KIND_CONSENSUS` `"증권가 예상 평균"`, `KIND_BROKER` `"개별 증권사"`, `KIND_ALT` `"알트 예상 매출"`), `name`(str: 증권사명, `"증권가 예상 평균"`, `"알트 예상 매출"`, 실적 발표 뒤 `"알트 예상 매출 (실적 발표 뒤 다시 계산)"`), `date`(str `"YYYY-MM-DD"`), `revenue_trillion`(float). 화면 표시 값은 `timeline_chart_meta`(3.11)가 계산합니다.
- **`quarter_track_table` 반환 표 (`TRACK_COLUMNS` 13열):** `quarter`, `t3_date`, `actual_trillion`, `alt_trillion`, `lower_trillion`, `upper_trillion`, `consensus_trillion`, `verdict`, `surprise`, `hit`, `stage`(`"t3"` 또는 `"현재"`), `basis_date`, `timepoint`.
  - 과거 분기는 `t3`(분기 다음 달 16일) 시점으로 재계산(수출 3개월, 컨센서스는 `consensus_date < t3` 마지막 값).
  - `classify_surprise(actual_krw, consensus_krw)`: `(실적 / 컨센서스 - 1) x 100`을 소수 9자리로 반올림해 `+5.3` 초과 `"상회"`, `-5.3` 미만 `"하회"`, 그 사이(경계 포함) `"부합"`.
  - `hit = (VERDICT_TO_SURPRISE[verdict] == surprise)`.
- **`track_summary(track)` 반환 (6키):** `scored`(int), `alt_hits`(int), `baseline_hits`(int, `"항상 부합"` 기준선), `quarters`(str, 정렬과 무관하게 `min~max`, 없으면 `"-"`), `eval_period`(`"2023Q1~2026Q2"`), `eval_total`(int, `14`).

### 4.10 `upload`, `import_exports`, `run_forecast`, `refresh_data`, `check_api` **[Must ①]**

- **`upload` (`app.load_upload` 반환, 3키):**
  - `key`: `tuple[str, int]` (`(파일 이름, 파일 크기)`), 동일 파일 재실행 방지 키
  - `raw`: `DataFrame` (`read_uploaded_csv` 결과, 모든 값 문자열)
  - `imported`: `dict` (`import_exports` 반환 5키)
- **`import_exports` 반환 (5키):**
  - `exports`(DataFrame: 저장된 `exports` 표), `raw_rows`(int), `clean_rows`(int), `added`(int), `updated`(int: 기존 저장 표와 키가 겹쳐 교체된 행 수)
- **`run_forecast` 반환 (16키):**
  - `target_quarter`(str), `as_of`(str), `status`(str), `forecast`(4.1), `anomaly`(4.2 | None), `guidance`(4.3 | None), `consistency`(4.4 | None), `brief`(str), `facts`(5.4, 9키), `anomaly_ym`(str | None), `transcript_file`(str | None), `llm`(4.5 `brief_detail`), `exports`(DataFrame), `quarterly`(DataFrame), `actuals`(DataFrame), `history`(DataFrame: 대상 분기 예측 이력).
  - `status == "no_data"`이면 `anomaly`, `guidance`, `consistency`, `anomaly_ym`, `transcript_file`은 `None`, `llm`은 `skipped` 안내 문장, 이력 저장 안 함.
- **`refresh_data` 반환 (8키, CLI 전용):**
  - `exports`(DataFrame), `fx`(DataFrame), `exports_added`(int | None: 실패한 쪽은 None), `fx_added`(int | None), `exports_period`(str `"YYYY-MM~YYYY-MM"`), `fx_period`(str `"YYYY-MM-DD~YYYY-MM-DD"`), `api_calls`(dict[str, int]: `{"관세청": n, "ECOS": m}`), `warnings`(list[str]).
- **`check_api` 반환 (6키, CLI 전용):**
  - `customs_raw`(DataFrame | None), `customs_clean`(DataFrame | None), `customs_error`(str | None), `fx`(DataFrame | None), `fx_error`(str | None), `api_calls`(dict[str, int]).
- **대상 분기 도우미:**
  - `list_target_quarters(data_dir, today=None, forecastable_only=True) -> list[str]`: 기본값은 `estimate_revenue`의 `status`가 `"ok"`인 분기만 최근 순으로 돌려줍니다(판정 기준 단일화). 0개이거나 `actuals.csv`를 읽을 수 없으면 수출 자료 분기와 진행 중 분기 전체로 폴백합니다. `forecastable_only=False`는 전체 목록입니다. 예외 없음.
  - `default_target_quarter(data_dir, today=None) -> str`: 예측 가능한 가장 최근 분기, 없으면 두 지역 수출이 모두 있는 가장 최근 달의 분기, 저장 자료가 없으면 진행 중 분기. 두 함수는 같은 내부 도우미를 써 한 번만 판정합니다.
  - `quarter_reflected_months_text(exports, quarter) -> str`: `"10월 반영"`, `"10~11월 반영"`, `"10~12월 반영"`, 이어지지 않으면 `"10월, 12월 반영"`, 없거나 형식 오류면 `"-"`.
  - `quarter_text(quarter) -> str`: `"2026Q4"` -> `"2026년 4분기"`, `"2025Q1~2026Q2"` -> `"2025년 1분기~2026년 2분기"`, 형식이 다르면 문자열 그대로, `None`은 `"-"`.

### 4.11 `summary`, `run_reports`, `export_conversion`, `check_reports` **[Must ③]**

- **`summary` (`summarize_reports` 반환, 6키):**

| 키 | 타입 | 규칙 |
| --- | --- | --- |
| `status` | str | `"ok"`, `"no_reports"` |
| `count` | int | 선택된 증권사 수 (0행이면 `0`) |
| `mean_krw` | float, None | 매출 추정 평균(원) |
| `min_krw` | float, None | 최저 매출 추정(원) |
| `max_krw` | float, None | 최고 매출 추정(원) |
| `latest_date` | str, None | 가장 최근 발간일 `"YYYY-MM-DD"` |

- **`run_reports(target_quarter, as_of, data_dir, forecast_result=None)` 반환 (10키):**
  - `quarter`(str), `as_of`(str), `cutoff`(str: 실제 적용한 발간일 상한. 실적 발표 분기는 `min(as_of, 발표 전날)`), `announced_date`(str | None), `summary`(6키), `facts`(표시용 문자열 5개: `quarter`, `count`, `mean`, `range`, `latest_date`), `table`(DataFrame: `select_reports` 결과, 증권사별 최신 1건), `export`(`export_conversion` 5키, 가능할 때 `mean_export_usd` 채움), `unchecked`(int: `table` 중 `checked_by == "확인필요"` 행 수), `excluded_after_announcement`(int: 발표일 이후 발간이라 제외한 건수).
- **`export_conversion(forecast_result)` 반환 (5키):**
  - `available`(bool), `alt_quarter_export_usd`(float | None), `krw_per_export_usd`(float | None: `예상 매출 ÷ 분기 수출 추정`), `months_available`(int), `mean_export_usd`(float | None: `run_reports`가 채움).
  - 예측이 `ok`가 아니거나 추정, 수출, 개월이 `bool`, 비유한, 0 이하이면 `available = False`.
- **`check_report_estimates(estimates, previous_actual_krw=None, consensus_at_publish=None)` 반환 (`list[list[str]]`):**
  - `estimates`와 같은 길이의 경고 문자열 목록(경고만, 집계 포함). 경계값은 소수 9자리 반올림 후 비교해 통과시킵니다.
  - 점검 3가지: 직전 분기 실적의 `0.5~2.0`배 밖, 발간일 컨센서스 `±20.0%` 밖, 증권사 중앙값 `±15.0%` 밖(자기 포함 `3`건 이상일 때만). 값이 없거나 0 이하면 `["매출 추정 값 없음"]`.
- **`check_reports(data_dir, today=None)` 반환 (6키):**
  - `ok`(bool), `error`(str | None), `rows`(int), `unchecked`(int), `quarters`(list[dict]: `quarter`, `reports`, `mean`, `range`, `latest_date`, `cutoff`, `warnings`), `warnings`(list[str]: 미래 발간일, 증권사 표기 불일치, 참고 파일 읽기 실패 등). CLI 종료 코드는 `ok == False`면 `1`, 통과면 `0`.

---

## 5. LLM 경계

`llm_module.py` 내부 형식이지만 `prompts/` 템플릿과 mock, 테스트가 함께 기대는 계약입니다.

### 5.1 `_call_llm`과 호출 방어 규칙

- `def _call_llm(instructions: str, marker: str, data: str) -> dict:` LLM 호출은 이 함수 한 곳에서만 합니다.
  - `system`: `prompts/` 지시문 + `INJECTION_GUARD`(보안 규칙 3줄: `<데이터>` 내부 지시 무시, system 노출 금지, JSON 고정).
  - `user`: 표시 줄(`"[원문]"` 또는 `"[입력]"`) + `<데이터> ... </데이터>` (데이터 안의 구분자 문자열은 제거).
- 반환: `{"text": str, "status": LLM_STATUS_*, "usage": dict | None}`. 실패해도 예외를 밖으로 내지 않고 `text = ""`로 돌려줍니다.
- **[V1 변경]** 모드 스위치는 `.env`(배포 시 Streamlit Secrets)의 `USE_MOCK`입니다. `"false"`일 때만 실제 Claude API(`_call_real`)를 부르고, 비어 있거나 그 밖의 값이면 mock(비용 0원)입니다.
- 모델과 호출 설정:
  - 모델: `LLM_MODEL` 환경 변수로 `CLAUDE_MODEL_NAME`을 결정하며, 비어 있으면 기본값 `DEFAULT_MODEL_NAME = "claude-haiku-5-5"`(최종 품질 확인은 `.env`에서 `"claude-sonnet-5-5"`).
  - `max_tokens = 2000`, `timeout = 20.0`초, `max_retries = 0`(SDK 자체 재시도 비활성화).
  - `CLAUDE_MODEL_NAME`이 `EFFORT_SUPPORTED_MODELS`(`claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5`)에 속할 때만 `output_config = {"effort": "low"}`를 보냅니다(`thinking`, `temperature`, `top_p`는 보내지 않음).
- 재시도와 응답 파싱 방어:
  - `_call_real`은 `RateLimitError`, `APITimeoutError`, `InternalServerError`(5xx)만 최대 3회(`CLAUDE_MAX_ATTEMPTS`) 재시도합니다. 대기 시간은 지수 백오프(1초, 2초)이며, `retry-after` 헤더가 `0` 이상 유한 숫자(`bool` 제외)면 최대 `10.0`초(`RETRY_AFTER_MAX_SEC`)를 적용하고 음수, NaN, 무한대, 비숫자는 지수 백오프로 대체합니다.
  - 인증(`auth`), 모델명(`model_not_found`), 요청 형식(`bad_request`), 네트워크 끊김(`connection`)은 재시도하지 않고 즉시 실패로 돌려줍니다.
  - 응답 텍스트는 `message.content` 블록 중 `type == "text"`이고 `isinstance(text, str)`인 블록만 이어 붙입니다(`text`가 `None`이거나 `content`가 비어 있어도 예외 없이 `""`).
  - `_request_parsed`는 응답 형식이 스키마를 어기면 1회(`PARSE_RETRY_COUNT = 1`)만 재요청합니다. 호출 상한은 함수당 최대 6회, `run_forecast` 1회당 정상 2회 / 최악 12회입니다.
  - 키, 프롬프트, 응답 전문은 로그에 남기지 않습니다.
- `LLM_STATUS_*` 14종: `ok`, `mock`, `skipped`, `no_key`, `rate_limit`, `timeout`, `server_error`, `connection`, `auth`, `model_not_found`, `bad_request`, `parse_error`, `validation_failed`, `unknown` (안내 문장과 재시도 버튼 여부는 `LLM_STATUS_MESSAGES`에 고정).
- `[MOCK] ` 표식: mock 응답에서 사람이 읽는 문장 값(`hbm_comment`, `evidence` 각 문장, 브리프 각 항목) 앞에만 붙입니다. 허용값, 숫자, 코드 생성 안내 문장, 템플릿 대체 문장, 실제 모드 응답에는 붙이지 않습니다.

### 5.2 프롬프트 표시 줄

- **Must ② 컨센서스 비교와 Must ③ 리포트 종합은 앱 안에서 LLM을 부르지 않습니다.** (`prompts/report_manual_summary.md`는 앱 밖 조원 수기 정리용이며 앱은 읽지 않습니다.)
- 가이던스 추출 프롬프트(`prompts/guidance_extraction.txt`): 표시 줄 `"[원문]"` + 컨콜 텍스트
- 브리프 프롬프트(`prompts/brief_generation.txt`): 표시 줄 `"[입력]"` + `facts` JSON
- mock은 이 표시 줄로 요청을 구분하므로 프롬프트 문구를 고쳐도 표시 줄은 바꾸지 않습니다.

### 5.3 LLM 응답 JSON

| 요청 | 응답 JSON 계약 | 코드 검증 방법 |
| --- | --- | --- |
| 가이던스 추출 | `{"target_quarter", "dram_bit_growth_pct", "nand_bit_growth_pct", "price_outlook", "hbm_comment", "evidence"}` **6개 키 모두 필수**. 추가 키는 무시, 원문에 없는 숫자는 `null`, `price_outlook`은 `"상승"`/`"보합"`/`"하락"`/`"언급없음"` | 6키 중 하나라도 빠지면 `parse_error`(1회 재요청). 키가 모두 있으면 4.3 규칙으로 값 검증(범위와 허용값 밖 값만 기본값 치환) |
| 브리프 | `{"sentences": ["항목", ...]}` (비어 있지 않은 개조식 문자열 3~5개) | 4.5 규칙: 형식(1회 재요청) -> 숫자 검증(`facts` + `ALLOWED_EXTRA_NUMBERS`) -> 금지 표현(`"매수"`, `"매도"`). 실패 시 `BRIEF_TEMPLATES` 대체 |

### 5.4 `facts` (`build_brief_facts`가 LLM에 넘기는 입력, 9키)

모든 값은 표시용 문자열이고, 원래 값이 `None`, `bool`, 비유한이면 `"확인 불가"`입니다. 퍼센트의 `-0.0%`는 `"+0.0%"`로 정규화합니다.

| 키 | 출처 | 형식, 예 |
| --- | --- | --- |
| `quarter` | `forecast.quarter` | 화면 분기 표기 `"2026년 4분기"` (`quarter_text`와 같은 규칙) |
| `estimate` | `forecast.estimate_krw` | 조 원 소수 첫째 자리: `"26.1조 원"` |
| `range` | `forecast.lower_krw`, `upper_krw` | `"24.4~27.8조 원"` |
| `qoq` | `forecast.qoq_change_pct` | 부호 포함 소수 첫째 자리: `"+16.5%"` |
| `months` | `forecast.months_available` | `"2개월"` |
| `ratio` | `forecast.ratio_used` | 소수 둘째 자리: `"1.50"` |
| `export_yoy` | `anomaly.yoy_pct` | 부호 포함 소수 첫째 자리: `"+40.0%"` |
| `anomaly` | `anomaly.reason` | `"정상"` |
| `consistency` | `consistency.status` | `"일치"`, `"불일치"`, `"판단 불가"` (내부 값 `"판단불가"`를 화면 표기로 바꿈) |

---

## 6. 함수별 입출력과 예외

| 모듈 | 함수 | 받는 것 -> 돌려주는 것 | 예외와 메시지 |
| --- | --- | --- | --- |
| `data_loader` | `fetch_regional_exports(start_ym, end_ym, regions=None) -> DataFrame` | 월 2개 -> `raw_exports` | `ValueError` `"월 형식 오류:"`, `"시작월이 끝월보다 늦습니다:"` / `RuntimeError` `"관세청 API 키가 없습니다"`, `"관세청 API 호출 실패: <지역>, <원인>"` |
| `data_loader` | `fetch_fx_rates(start_date, end_date) -> DataFrame` | 일 2개 -> `fx` | `ValueError` `"날짜 형식 오류:"`, `"시작일이 끝일보다 늦습니다:"` / `RuntimeError` `"ECOS API 키가 없습니다"`, `"ECOS API 호출 실패: <원인>"` |
| `data_loader` | `load_actuals(filepath) -> DataFrame` | CSV 경로 -> `actuals` | `FileNotFoundError` / `ValueError` `"필수 열 누락:"`, `"actuals.csv 인코딩 오류:"`, `"actuals.csv 형식 오류:"`, `"actuals.csv 분기 중복:"` |
| `data_loader` | `load_consensus(filepath) -> DataFrame` **[Must ②]** | CSV 경로 -> `consensus` | `FileNotFoundError` / `ValueError` `"consensus.csv "` 앞머리(인코딩, 필수 열 누락, 허용되지 않은 열, 형식 오류, 중복) |
| `data_loader` | `load_fnguide_excel(filepath) -> DataFrame` **[Must ②]** | FnGuide 엑셀 -> `FnGuide 원자료` | `FileNotFoundError` / `ValueError` `"FnGuide 엑셀 형식 오류: ..."` |
| `data_loader` | `load_reports(filepath) -> DataFrame` **[Must ③]** | CSV 경로 -> `reports` | `FileNotFoundError` / `ValueError` `"reports.csv "` 앞머리(인코딩, 필수 열 누락, 허용되지 않은 열 + 금지 안내, 형식 오류, 중복) |
| `preprocess` | `clean_exports(raw_df) -> DataFrame` | `raw_exports` -> `exports` | `ValueError` `"필수 열 누락: <사용자용 열 이름> 필요 (이 파일에서 읽은 열: ...)"`(사용자용 열 이름: `월 열(priodTitle, 기간 또는 년월)`, `지역 열(sggNm, 시군구 또는 지역)`, `수출금액 열(expUsdAmt 또는 수출금액)`), `"월 형식 오류:"`, `"지역 형식 오류:"` |
| `preprocess` | `upsert_records(store_df, new_df, key_cols) -> DataFrame` | 같은 스키마 표 2개 -> 병합 표 | `ValueError` `"key_cols는 비어 있을 수 없습니다."`, `"<store_df 또는 new_df>에 키 열이 없습니다:"` |
| `preprocess` | `aggregate_quarterly(exports_df, fx_df, lag_months=0) -> DataFrame` | `exports`, `fx` -> `quarterly` | `ValueError` `"lag_months는 0 이상이어야 합니다"` |
| `preprocess` | `map_consensus_quarters(raw_df, actuals_df, start=None, end=None, recorded_by=..., checked_by=...) -> DataFrame` **[Must ②]** | FnGuide 원자료, `actuals` -> `consensus` | `ValueError` `"actuals.csv 갱신 필요: ..."` |
| `preprocess` | `select_consensus(consensus_df, target_quarter, as_of) -> dict` **[Must ②]** | `consensus` 표 -> `consensus` 6키 | 없음 (열 누락 `KeyError`) |
| `preprocess` | `select_reports(reports_df, target_quarter, as_of) -> DataFrame` **[Must ③]** | `reports` 표 -> 증권사별 최신 1건 표 | 없음 (열 누락 `KeyError`) |
| `preprocess` | `summarize_reports(reports_df) -> dict` **[Must ③]** | 선택된 `reports` 표 -> `summary` 6키 | 없음 (열 누락 `KeyError`) |
| `forecaster` | `estimate_revenue(quarterly_df, actuals_df, target_quarter, ratio_rule="auto", exports_df=None) -> dict` | `quarterly`, `actuals` -> `forecast` 14키 | `ValueError`(`ratio_rule` 오타), `KeyError`(열 누락) |
| `forecaster` | `detect_anomaly(exports_df, target_ym, threshold=2.0) -> dict` | `exports` -> `anomaly` 5키 | `TypeError`(`threshold` bool, 비숫자), `ValueError`(`threshold` NaN, 무한대) |
| `forecaster` | `compare_guidance(forecast, guidance) -> dict` | `forecast`, `guidance` -> `consistency` 3키 | 없음 |
| `forecaster` | `compare_consensus(forecast, consensus) -> dict` **[Must ②]** | `forecast`, `consensus` -> `comparison` 5키 | 없음 |
| `forecaster` | `compare_actual(forecast, actual) -> dict` **[Must ②]** | `forecast`, 실적 1행 -> `actual` 4키 | 없음 |
| `forecaster` | `classify_surprise(actual_krw, consensus_krw) -> str \| None` **[Must ②]** | 실적, 컨센서스 -> `"상회"`/`"부합"`/`"하회"`/`None` | 없음 |
| `forecaster` | `timepoint_label(months_available) -> str \| None` **[Must ②]** | 1\~3 -> `"t1"`\~`"t3"` | 없음 |
| `forecaster` | `check_report_estimates(estimates, previous_actual_krw=None, consensus_at_publish=None) -> list[list[str]]` **[Must ③]** | 추정 목록 -> 행별 경고 목록 | 없음 |
| `llm_module` | `extract_guidance(transcript_text) -> dict` | 컨콜 텍스트 -> `guidance` 8키 | 없음 |
| `llm_module` | `generate_brief_detail(forecast, anomaly, consistency) -> dict` | dict 3개 -> `brief_detail` 6키 | 없음 |
| `llm_module` | `generate_brief(forecast, anomaly, consistency) -> str` | dict 3개 -> `brief` 문자열 | 없음 |
| `llm_module` | `build_brief_facts(forecast, anomaly, consistency) -> dict[str, str]` | dict 3개 -> `facts` 9키 | 없음 |
| `backend` | `read_uploaded_csv(source) -> DataFrame`, `import_exports(raw_df, ...) -> dict` | 업로드 파일 -> 원자료 / 5키 dict | `ValueError`(`"빈 파일:"`, `"인코딩 오류:"`, `"CSV 형식 오류:"`, `"용량 초과:"`, `clean_exports` 오류) |
| `backend` | `run_forecast(...) -> dict`, `run_consensus(...) -> dict`, `run_reports(...) -> dict` | 화면과 CLI 입력 -> 16키 / 10키 / 10키 dict | `FileNotFoundError`, `ValueError` 그대로 전달 |
| `backend` | `list_target_quarters`, `default_target_quarter`, `quarter_reflected_months_text`, `quarter_text` **[Must ①]** | 저장 자료, 분기 -> 분기 목록 / 기본 분기 / 반영 월 문구 / 화면 분기 | 없음 (폴백, `"-"`) |
| `backend` | `quarterly_display_table`, `history_display_table`, `exports_display_table`, `consensus_display_table`, `track_display_table`, `track_chart_long`, `revenue_comparison_table`, `reports_display_table` | 계산 표 -> 화면용 표, 차트 표 (3.11) | 없음 (값 없음 `"-"`) |
| `backend` | `consensus_window`, `consensus_window_history`, `consensus_timeline_table`, `timeline_chart_meta`, `quarter_track_table`, `track_summary` **[Must ②]** | 예측과 컨센서스 결과 -> 기간 9키 / 표 / 표시 값 6키 / 표 / 요약 6키 | 없음 (`t3_date`는 분기 형식 오류 시 `ValueError`) |
| `backend` | `export_conversion`, `reports_checks`, `reports_display_table`, `revenue_comparison_table`, `reports_highlights`, `check_reports` **[Must ③]** | 리포트와 예측 결과 -> 5키 / 경고 / 표 / 요약 / 6키 | 없음 (`check_reports`는 오류를 `ok=False, error`에 담음) |
| `backend` | `refresh_data`, `check_api`, `main` (CLI) | API 수집(8키), 점검(6키), 터미널 실행 | `refresh_data`: `RuntimeError`는 `warnings`에 기록 후 계속, `ValueError`는 올림; `main`: `ValueError`/`FileNotFoundError` 시 중단 |
| `convert_fnguide` | `convert(excel_path, out_path, actuals_path, start, end, checked_by="확인필요") -> dict` **[Must ②]** | FnGuide 엑셀 -> `consensus.csv` + 5키 dict | `ValueError`(`"확인자 형식 오류"`, `"변환 결과가 0행"` 등), `FileNotFoundError` |
| `app` | `load_upload`, `render_forecast`, `render_consensus`, `render_reports`, `render_exports`, `render_details`, `render_upload_tab` | 구역 A(시작 화면) -> B(상단 요약 카드) -> 탭 ① E, ② F, ③ C, ④ D, ⑤ A(데이터 업로드) 렌더링 | `ValueError`, `FileNotFoundError`만 잡아 안내 문장 표시 (⑤ 탭 교체 실패는 탭 안 오류, 기존 결과 유지) |

---

## 7. 데이터 흐름

```text
[수출 데이터 입력: 앱 업로드 (Must ①)]
시작 화면 또는 ⑤ 데이터 업로드 탭의 예시 데이터, 업로드 CSV (구역 A) -> read_uploaded_csv -> import_exports(clean_exports, upsert_records) -> data/exports.csv

[데이터 갱신: CLI (선택)]
fetch_regional_exports -> data/raw_exports_last.csv -> clean_exports -> upsert_records -> data/exports.csv
fetch_fx_rates -> upsert_records -> data/fx.csv
(한쪽 RuntimeError -> warnings 기록 후 다른 쪽 계속)

[예측 실행 (Must ①)]
load_actuals("data/actuals.csv")                     -> actuals
aggregate_quarterly(exports, fx)                     -> quarterly
estimate_revenue(quarterly, actuals, 대상 분기, exports_df=exports) -> forecast  (no_data면 안내 문장만, 이력 미저장)
detect_anomaly(exports, 대상 분기 최근 완전 월)       -> anomaly
extract_guidance(직전 분기 transcripts 텍스트 또는 "") -> guidance
compare_guidance(forecast, guidance)                 -> consistency
generate_brief_detail(forecast, anomaly, consistency)-> brief_detail (brief + LLM 상태)
upsert_records(forecasts, forecast + as_of 1행, ["quarter", "as_of"]) -> data/forecasts.csv

[컨센서스 데이터 준비 (Must ②, 앱 밖)]
FnGuide 엑셀 -> load_fnguide_excel + load_actuals -> map_consensus_quarters
    -> convert_fnguide.py가 data/consensus.csv 저장 -> load_consensus 재검증

[컨센서스 비교 (Must ②, LLM 미사용)]
_read_consensus("data/consensus.csv")                -> consensus 표 (해시 캐시)
select_consensus(consensus 표, 대상 분기, as_of)     -> consensus
compare_consensus(forecast, consensus)               -> comparison
compare_actual(forecast, 실적 1행)                   -> actual
consensus_window / consensus_timeline_table / timeline_chart_meta -> FQ1 기간 추이 그래프, 기록 표
quarter_track_table / track_summary                  -> t3 사후 검증 표와 요약

[리포트 데이터 준비 (Must ③, 앱 밖)]
리포트 PDF(reports_pdf/) -> prompts/report_manual_summary.md로 AI 정리
    -> 다른 조원 원문 대조 -> python backend.py --check-reports -> data/reports.csv 커밋

[리포트 종합 (Must ③, LLM 미사용)]
load_reports("data/reports.csv")                     -> reports 표
발간일 상한 cutoff = min(as_of, 발표 전날)
select_reports(reports 표, 대상 분기, cutoff)         -> 증권사별 최신 1건 표
summarize_reports(선택 표)                            -> summary
export_conversion(forecast_result)                   -> 수출 환산 지표
reports_checks(check_report_estimates)               -> 3종 숫자 점검 경고
reports_display_table / revenue_comparison_table / reports_highlights -> 구역 F 화면

[대상 분기 목록 (Must ①)]
list_target_quarters(예측 가능 분기, estimate_revenue status == "ok") -> 사이드바 대상 분기
default_target_quarter                                -> 기본값 (가장 최근 예측 가능 분기)
```

---

## 8. 설계 문서 대비 변경 이력

| 번호 | 대상 | 이전 기준 | 현재 기준 | 근거 |
| --- | --- | --- | --- | --- |
| 1 | 모든 표 | 0행 표는 열 이름만 규정 (V1) | dtype까지 정상 표와 같게 `_empty_<표>_table()`에서 생성 | `fetch_fx_rates`, `clean_exports` 빈 표 병합 시 object 변환 방지 |
| 2 | 모든 표 | 빈 표 판정 방법 없음 (V1) | `len(df) == 0` | `upsert_records`: `.empty`는 열 0개 1행 표도 `True` |
| 3 | 월, 일, 분기 문자열 | 형식만 규정 (V1) | ASCII 숫자(`[0-9]`)만 인정 | 전각 숫자 통과 방지 (`fetch_fx_rates`, `detect_anomaly`) |
| 4 | 모든 dict | 키와 타입만 규정 (V1) | 파이썬 기본 타입만, 호출마다 새 dict 생성 | numpy 타입과 모듈 상태 누수 방지 |
| 5 | 허용값과 지역 이름 | 문서에만 적음 (V1) | 파일 맨 위 대문자 상수로만 사용 | 상수 변경 시 불일치와 KeyError 방지 |
| 6 | 외부 호출 오류 | `RuntimeError`만 규정 (V1) | 메시지 형식 고정, URL, 키, `str(e)` 금지, `from None` | API 키 유출 방지 |
| 7 | 필수 열 검사 | 미규정 (V1) | 바깥 자료 첫 진입 함수만 `ValueError`, 내부 함수는 `KeyError` 그대로 | 앞 단계 버그 은닉 방지 |
| 8 | `exports` 정렬 | `ym` (V1) | `ym`, `region`, `hs_code` | 실행마다 동일한 행 순서 보장 |
| 9 | `quarterly.months_available` | 0~3 (V1) | 1~3 | `aggregate_quarterly`는 수출 없는 분기 행 미생성 |
| 10 | `forecast` | 기준 분기 3조건, 키 8개, avg 고정, 비율 범위 (V1) | `fx_avg > 0`, 실적 결측 제외, 키 14개, `auto` 규칙 기본, `past_error` 60% 분위수 범위 | 비율 규칙과 예상 범위 백테스트(`backtest_ratio_rule.py`, `alt/README.md`) |
| 11 | `anomaly` | 25개월 부족과 표준편차 0만 명시 (V1) | 데이터 부족 5조건, `STD_EPSILON`, `threshold` `TypeError`/`ValueError` 즉시 검사 | `forecaster.detect_anomaly` 구현 및 회귀 테스트 |
| 12 | `consistency` | 판정 규칙만 (V1) | 어떤 비정상 입력에도 예외 없이 `"판단불가"` | `compare_guidance` 방어 로직 |
| 13 | `forecasts` | 열 8개 (V1) | 열 9개(`qoq_change_pct` 추가, `forecast` 14키 확장 후에도 9열 고정) | 예측 이력 표 표시 및 호환성 유지 |
| 14 | Mock 스위치와 표식 | `LLM_MODE`, 표식 없음 (V1) | `.env` `USE_MOCK`("false"만 실제 호출), mock 문장 앞 `"[MOCK] "` | Mock 패턴 및 실제 API 연결 |
| 15 | `guidance` | 키 7개, 빠진 키 기본값 (V1~12-04) | 키 8개(`llm_status` 추가), 6개 응답 키 중 하나라도 빠지면 `parse_error`(1회 재요청) | `llm_module._parse_guidance_object`, 설계 문서 3장 3.6 |
| 16 | `_call_llm` | 문자열 반환 (V1) -> dict 반환 (12-04) | `DEFAULT_MODEL_NAME = "claude-haiku-5-5"`, `EFFORT_SUPPORTED_MODELS`, `max_retries=0`, `retry-after` 음수, NaN, 무한대, bool 방어, `None` text 블록 방어, `INJECTION_GUARD` + `<데이터>` 태그 제거 | `llm_module.py`, `.env.example`, 설계 문서 3장 3.6 |
| 17 | `consensus`, `comparison`, `actual` **[Must ②]** | 수기 CSV 전제 (V1) -> 12-04 초안 | `run_consensus` 10키(`timepoint_by_date`, `timepoint_note` 추가), `consensus_window`(9키), `consensus_timeline_table`, `track_summary`(6키), `_read_consensus` `blake2b` 캐시, `bool`/비유한/`lower <= estimate <= upper` 경계 보강 | `backend.py`, `preprocess.py`, `forecaster.py`, 설계 문서 3장 3.4 |
| 18 | `raw_exports`, `exports` 정제 확정 | `RAW_COLUMN_MAP` 빈 dict, `hs_code` 결측 `[팀 확인]` (12-04) | `RAW_COLUMN_CANDIDATES`, `AMOUNT_MULTIPLIERS`(×1000), `TARGET_HS_CODE = "854232"` 필터 확정, `hs_code` 결측 불가, 청주시 구 단위 합산 및 합계 행 우선, 월/지역 전체 실패 시 `ValueError` | `preprocess.py` (`clean_exports`), 설계 문서 3장 표 3-4 |
| 19 | CSV 업로드 계약 **[Must ①]** | 미수록 (12-04) | `read_uploaded_csv`(5MB, 10만 행, UTF-8/cp949), `import_exports`(5키), `upload`(3키), `run_forecast`(16키) 계약 추가 | `backend.py`, `app.py`, 설계 문서 3장 3.2~3.3 |
| 20 | `brief`, `brief_detail` 개조식과 검증 강화 | 공백 구분 문장, 금지 표현 검사 없음 (12-04) | `BRIEF_ITEM_SEPARATOR = "\n"` 개조식 3~5항목, `BRIEF_BANNED_PHRASES`("매수", "매도") 검증, `-0.0%` -> `+0.0%` 정규화, `no_data`/`insufficient_history` 개조식 문구 반영, `brief_detail` 6키 표 신설 | `llm_module.py`, `prompts/brief_generation.txt`, 설계 문서 3장 3.6 |
| 21 | `reports`, 리포트 종합 **[Must ③]** | 미수록 (12-04) | `reports` 8열 표(3.9), 금지 열, 2인 확인, 50자 `key_point`(쉼표 대신 `' / '`, 새 줄 추가), `select_reports`, `summarize_reports`(6키), `run_reports`(10키), `export_conversion`(5키), `check_report_estimates`(3종 점검, 소수 9자리 반올림), `check_reports`(6키, `--check-reports`) 추가 | `data_loader.py`, `preprocess.py`, `forecaster.py`, `backend.py`, 설계 문서 3장 3.5, 스키마 참고자료 |
| 22 | `estimate_revenue` 0 수출 과거 분기 방어 | 미명시 (12-04) | `months_available < 3` 채우기 오차 계산 시 앞 개월 수출 합이 0 이하인 과거 분기 건너뜀(`_fill_factor`) | `forecaster.py` (`_fill_factor`, `_past_relative_errors`), `test_regression.py` |
| 23 | CSV 행 번호, 인코딩, 2인 확인 통일 | `actuals.csv` 인코딩 오류 등 일부 누락 (12-04) | `actuals.csv`, `consensus.csv`, `reports.csv` 모두 `utf-8-sig` 읽기, 빈 줄 무시 시 실제 파일 행 번호 유지, 행 오류 일괄 보고(하나라도 있으면 파일 전체 미읽기), 2인 확인(`checked_by != recorded_by`) 통일 | `data_loader.py` (`load_actuals`, `_load_team_csv`), 설계 문서 3장, 스키마 참고자료 |
| 24 | 계층 간 호출 규칙, 데이터 파일 관리, `FnGuide 원자료`, CLI dict | 미수록 (12-04) | 1.6절 계층 간 호출 규칙 7가지(표 2-3), 1.5절 데이터 파일 생성 주체, 앱 사용, git 커밋(표 2-4), 3.10절 `FnGuide 원자료`(`load_fnguide_excel`), 4.10절 `refresh_data`(8키), `check_api`(6키) 추가 | `스키마 참고자료.docx` (2.3, 2.4, 3.2), `backend.py`, `app.py` |
| 25 | 화면 표시 계층 **[Must ①②③]** | 화면 문자열을 app이 치환(12-17), 분기 목록에 예측 불가 분기 포함, `facts.quarter` `"2026Q4"`, `POSTHOC_NOTE` `"사후 재계산"`, 차트 `kind` 내부 이름 | backend가 화면 용어를 직접 출력(3.11 화면용 표와 차트 표, 표시 상수 `KIND_*`, `VERDICT_LABELS`, `TRACK_STAGE_LABELS`, `HISTORY_STATUS_LABELS`, `REPORTS_*_COLUMN`, `CONSENSUS_SOURCE_LABEL`, `WIDE_BAND_PCTP` 재노출), 화면 분기 `quarter_text`, `list_target_quarters(forecastable_only=True)` 폴백 포함, `quarter_reflected_months_text`, `timeline_chart_meta`, `facts.quarter` `"2026년 4분기"`와 `facts.consistency` `"판단 불가"`, `POSTHOC_NOTE` `"실적 발표 뒤 다시 계산"`, `refresh_data`와 `check_api` 반환 타입 정정(코드 변경 없음) | 프론트엔드 및 표시 계층 최종 수정 계획서(항목 1~20), 설계 문서 3장 3.1, 3.7, 표 3-3, 3-9, 3-14 |
