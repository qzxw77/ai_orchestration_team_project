# 3장 함수 명세서

Must 3개를 이루는 함수의 시그니처, 입출력 타입, 예외와 경계 동작을 현재 저장소의 alt 폴더 코드 기준으로 적는다. 함수 이름, 반환 키, 메시지 앞머리, CSV 열은 공유 계약이라 바꾸려면 이 장을 먼저 고치고 그 계약을 쓰는 기능 담당의 리뷰를 받는다.

### 읽는 법

함수 표는 세 열이다. 시그니처는 코드의 def 줄과 같게 적고, 동작과 반환은 정상 경로와 돌려주는 값, 예외와 경계는 예외 종류, 메시지 앞머리, 빈 입력과 경계값 처리다. 5장 테스트 매핑의 정상, 경계, 예외 케이스가 이 두 열에서 나온다.

시그니처 칸 위의 회색 꼬리표는 위치다 (구역 A~F, 모듈 이름, CLI). 반환 뒤 괄호의 표 이름과 키 수(예: forecast 14키)는 3.2의 데이터 계약을 따른다.

Must 절(3.3~3.5)은 같은 순서로 적는다: 흐름, 규칙, UI (app.py), 백엔드 (backend.py), 모듈 (hynix_nowcast), 명령과 앱 밖 절차. LLM 함수는 3.6에 모았다.

## 3.1 공통 규칙

날짜는 'YYYY-MM-DD', 월은 'YYYY-MM', 분기는 'YYYYQn' 문자열로 주고받고 ASCII 숫자만 인정한다.

금액은 원 단위 float(수출만 달러), 퍼센트는 100을 곱한 float이다. 반올림은 화면 문자열에서만 하고(조 원 소수 첫째 자리, 부호 있는 %), 값이 없으면 화면은 '-', LLM에 넘기는 facts만 '확인 불가'로 쓴다.

dict는 정해진 키를 항상 모두 담고 값은 파이썬 기본 타입만 쓴다 (NaN 대신 None). 표는 정해진 열 순서, 키 오름차순, 행 번호 0부터이고 0행 표도 정상 표와 dtype이 같다. 받은 표와 dict는 바꾸지 않는다.

예외를 내지 않는 비교 함수(compare_*, classify_surprise, check_report_estimates, timepoint_*, LLM 함수)는 숫자 자리에 bool, NaN, 무한대, 문자열이 오면 없는 값으로 본다. select_*, summarize_reports는 분기나 날짜 인자가 틀리면 예외 없이 빈 결과를 돌려주고, 표 안의 값은 load_* 검증을 거쳤다고 보고 다시 검사하지 않는다.

시그니처의 DataFrame은 pandas.DataFrame, Path는 pathlib.Path, date는 datetime.date다. data_dir 기본값 DEFAULT_DATA_DIR은 alt/data이고 환경 변수 ALT_DATA_DIR로 바꾼다.

### 오류 규칙

**표 3-1. 오류 처리 규칙**

| 상황 | 처리 | 해당 함수 |
| --- | --- | --- |
| 외부 API 실패, 키 없음 | RuntimeError '<API 이름> 호출 실패: <원인>', '<API 이름> 키가 없습니다' (API 이름은 '관세청 API', 'ECOS API')<br>원인에는 예외 이름, HTTP 상태, API 결과 코드만 담는다 (키가 든 URL 차단, from None) | fetch_regional_exports, fetch_fx_rates |
| 사람이 고쳐야 하는 입력 | ValueError 한국어 한 줄. 행 오류는 모아서 한 번에 알림 | read_uploaded_csv, clean_exports, load_*, map_consensus_quarters, run_forecast, refresh_data, convert |
| 파일 없음 | FileNotFoundError 그대로 (run_forecast, run_consensus, run_reports도 그대로 전달) | load_actuals, load_consensus, load_reports, load_fnguide_excel |
| 자료 부족, 빈 입력 | 예외 없이 status 또는 0행으로 알림 | estimate_revenue, detect_anomaly, compare_*, select_*, summarize_reports, LLM 함수 |
| 호출 실수 (열이 없는 표, ratio_rule 오타, 숫자가 아닌 threshold) | KeyError, ValueError, TypeError 그대로 (숨기지 않음) | estimate_revenue, detect_anomaly, select_*, summarize_reports |
| LLM 호출 실패 | 예외 없이 LLM_STATUS_* 상태 코드 (3.6) | _call_llm |

화면 구역 함수는 ValueError와 FileNotFoundError만 잡아 원인과 확인할 곳을 보여 주고, 나머지 예외는 잡지 않는다.

메시지 앞머리(예: '빈 파일:', 'actuals.csv 형식 오류:', 'reports.csv 허용되지 않은 열:')는 계약이다. 업로드 구역(A)은 앞머리로 고치는 방법을 고르고, 나머지 구역은 메시지를 그대로 보여 준다. 함수별 앞머리는 3.3~3.5의 각 행에 적는다.

## 3.2 데이터 계약

표의 열과 dict의 키(데이터 계약)는 docs/schema.md에 둔다. 이 장의 반환 표기 중 괄호 안 이름과 키 수는 그 문서의 정의를 가리키며, 키를 더하거나 바꾸면 schema.md와 이 장을 함께 고친다.

- **표:** exports, quarterly, fx, actuals, consensus, reports, forecasts
- **dict:** upload, forecast, anomaly, guidance, consistency, consensus, comparison, actual, summary, brief detail

## 3.3 Must ① 매출 예측

**흐름:** 업로드 CSV(구역 A) → read_uploaded_csv → import_exports(clean_exports, upsert_records) → data/exports.csv → run_forecast(load_actuals, aggregate_quarterly, estimate_revenue, detect_anomaly, extract_guidance, compare_guidance, generate_brief_detail) → B, C, D 구역.

**검증:** tests/test_upload_backend.py, test_ratio_rule.py, test_band.py, test_llm_module.py, test_regression.py, test_app_screens.py (함수별 매핑은 5장)

### UI (app.py)

구역 A~D는 Must ①, E는 ②, F는 ③이다. app.py 맨 아래 실행 순서는 A → B → E → F → C → D다.

**표 3-2. Must ① 화면 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[구역 A]`<br>`load_upload() -> dict` | 업로드 전: 안내와 필요한 열 표를 보여 주고 st.stop<br>새 파일(key = (파일 이름, 크기)가 다름)일 때만 read_uploaded_csv, import_exports<br>반환 upload dict (key, raw, imported)<br>session_state upload_key, upload_result | ValueError st.error(원인 + 고치는 방법), 저장 안 함, st.stop<br>정제 0행 st.warning 뒤 저장 자료로 계속<br>그 밖의 예외는 잡지 않음 |
| `[구역 B]`<br>`render_forecast(upload: dict) -> dict \| None` | 사이드바에서 대상 분기 선택 (목록 list_target_quarters, 기본값 default_target_quarter)<br>(업로드 key, 분기)가 같고 '최신 자료로 다시 예측'을 누르지 않으면 보관한 결과를 씀, 아니면 run_forecast<br>ok면 지표 4개(예상 매출, 예상 범위, 직전 분기 대비, 반영된 수출 개월)와 이상치, 가이던스 비교<br>반환 run_forecast 결과 (ok가 아니어도 돌려줌)<br>session_state forecast_cache_key, forecast_result | ValueError, FileNotFoundError 보관 결과를 비우고 st.error, None 반환<br>ok가 아님 st.warning 안내 (no_data면 fx.csv 확인 캡션 추가) |
| `[구역 C]`<br>`render_exports(upload: dict) -> None` | 업로드 반영 지표 4개(올린 행, 정제 후 반영된 행, 새로 추가된 행, 기존 행 갱신)<br>사이드바 기간(6~36개월, 기본 25)과 지역 선택, 월별 수출 선 그래프<br>session_state exports_months, exports_regions (위젯 상태만) | 차트 자료 없음, 지역 미선택 st.info<br>부르는 backend 함수가 예외를 내지 않아 잡는 예외 없음 |
| `[구역 D]`<br>`render_details(upload: dict, result: dict \| None) -> None` | ok면 브리프(줄마다 글머리표)와 LLM 상태, 실제 호출 성공이면 모델과 토큰 수 캡션<br>탭 4개: 정제된 수출 자료, 분기 집계, 예측 이력, 올린 원본 CSV | LLM 실패 st.warning, retryable이면 'AI 브리프 다시 받기' → forecast_cache_key = None, st.rerun<br>result가 None 브리프와 예측에 딸린 탭(분기 집계, 예측 이력)은 안내만<br>status가 ok가 아님 브리프를 그리지 않음 (B 구역이 안내) |

### 백엔드 (backend.py)

**표 3-3. Must ① 백엔드 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `read_uploaded_csv(source: object) -> DataFrame` | 경로나 업로드 파일 객체를 모든 열 문자열로 읽음 (탐색 가능한 스트림은 읽기 전 처음으로 되감음). UTF-8(BOM 허용)로 못 읽으면 처음으로 되돌려 cp949<br>반환 모든 값이 문자열인 원자료 표 (빈칸은 빈 문자열) | ValueError '빈 파일:', '인코딩 오류:', 'CSV 형식 오류:', '용량 초과:'<br>경계 5MB 상한을 먼저 보고(bool size 무시), 10만 행 상한은 상한 + 1행만 읽어 판단 (같으면 통과)<br>크기를 잴 수 없는 입력 행 상한으로만 막음 |
| `import_exports(raw_df: DataFrame, data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None) -> dict` | clean_exports → upsert_records(새 값 우선) → exports.csv 저장<br>collected_at 열이 없으면 정제 뒤 올린 날짜로 채움<br>반환 dict 5키 (exports, raw_rows, clean_rows, added, updated) | ValueError clean_exports 메시지 그대로, 저장 안 함<br>같은 파일 재업로드 added 0, updated n<br>열 이름만 모두 0 |
| `read_exports(data_dir: Path = DEFAULT_DATA_DIR) -> DataFrame` | 저장된 exports 표를 읽음<br>반환 exports | 파일 없음 또는 0바이트 빈 파일 dtype을 지정한 0행 |
| `run_forecast(target_quarter: str, data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None, threshold: float = 2.0) -> dict` | 분기 형식 검사 → load_actuals → aggregate_quarterly → estimate_revenue<br>no_data가 아니면 detect_anomaly → 직전 분기 컨콜로 extract_guidance → compare_guidance → generate_brief_detail → forecasts.csv에 (quarter, as_of) 1행 upsert<br>반환 dict 16키 | no_data 안내 문장만 (LLM 0회, 이력 저장 안 함)<br>insufficient_history 가이던스 LLM 1회와 이력 저장, 브리프는 안내 한 줄<br>컨콜 파일 없음 가이던스는 LLM 없이 empty_input, 방향 비교 판단불가<br>같은 날 다시 실행 그날 이력 행을 덮어씀<br>ValueError '분기 형식 오류:', actuals.csv 오류, '컨콜 파일 인코딩 오류:'<br>FileNotFoundError actuals.csv 없음 |
| `list_target_quarters(data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None) -> list[str]` | 수출 자료가 있는 분기와 진행 중인 분기, 최근 분기부터 | 저장 자료 없음 진행 중인 분기 1개 |
| `default_target_quarter(data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None) -> str` | 두 지역 수출이 모두 있는 가장 최근 달의 분기 (진행 중 분기는 첫 달 공표 전이면 no_data라 피함) | 저장 자료 없음 진행 중인 분기 |
| `exports_chart_table(exports: DataFrame, last_months: int = 25) -> DataFrame`<br>`exports_chart_long(exports: DataFrame, last_months: int = 25) -> DataFrame` | 차트용 넓은 표(index ym, 열 지역)와 긴 표(ym, region, export_100m_usd), 억 달러<br>대상 지역, 자료가 있는 최근 n개월만 | 빈 달은 채우지 않음<br>자료 없음 0행 |
| `quarterly_display_table(quarterly: DataFrame) -> DataFrame`<br>`history_display_table(history: DataFrame) -> DataFrame`<br>`exports_display_table(exports: DataFrame) -> DataFrame` | 억 달러, 조 원, 부호 있는 %로 바꾼 화면 전용 표 (한글 열, 문자열 값)<br>계산과 저장에는 쓰지 않음 | 값 없음 '-' |
| `[CLI: python backend.py]`<br>`refresh_data(data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None, full: bool = False, start_ym: str \| None = None) -> dict` | 환율과 수출을 이어 받아 저장 (환율은 마지막 날부터, 수출은 마지막 달 3개월 전부터, 처음이거나 full이면 2021-01부터; 시작일·시작월은 today 이하로 보정)<br>관세청 원자료는 정제 전에 raw_exports_last.csv로 저장<br>반환 dict 8키 | 한쪽이 RuntimeError warnings에 남기고 다른 쪽 계속 (그쪽 *_added는 None)<br>ValueError '수집 시작 달 형식 오류:', 관세청 응답 정제 실패 (메시지 끝에 받은 원자료 경로, 수출은 저장 안 함, 환율은 저장됨) |
| `[CLI: python backend.py --check-api]`<br>`check_api(today: date \| None = None) -> dict` | 요청 2번(관세청 경기도 최근 공표 2개월, ECOS 최근 14일)으로 키, 응답 형식, 정제 가능 여부만 확인<br>반환 dict 6키, 저장 안 함 | RuntimeError, ValueError customs_error, fx_error에 문자열로 담음 (예외를 내지 않음) |

### 모듈 (hynix_nowcast)

모듈 순서는 2장 표 2-2의 순서를 따른다: data_loader → preprocess → forecaster. llm_module은 3.6.

**표 3-4. Must ① 모듈 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[data_loader]`<br>`fetch_regional_exports(start_ym: str, end_ym: str, regions: tuple[str, ...] \| None = None) -> DataFrame` | 시도(이천 41, 청주 43) 단위로 12개월씩 나눠 페이지 끝까지 받음<br>반환 관세청 응답 열(값은 문자열) + collected_at(실행일). 시도 안 다른 시군구 행도 그대로 | ValueError '월 형식 오류:', '시작월이 끝월보다 늦습니다:'<br>RuntimeError '관세청 API 키가 없습니다', '관세청 API 호출 실패: <지역>, <원인>' (100페이지 초과 포함)<br>행 없음 collected_at 열만 있는 0행 |
| `[data_loader]`<br>`fetch_fx_rates(start_date: str, end_date: str) -> DataFrame` | ECOS 원/달러 매매기준율 일별, 1000행씩 페이지<br>반환 fx (date 오름차순, 같은 날짜는 마지막 값) | ValueError '날짜 형식 오류:', '시작일이 끝일보다 늦습니다:'<br>RuntimeError 'ECOS API 키가 없습니다', 'ECOS API 호출 실패: <원인>'<br>자료 없음(INFO-200) 0행. 날짜나 값이 잘못됐거나 0 이하인 행은 뺌 |
| `[data_loader]`<br>`load_actuals(filepath: str) -> DataFrame` | quarter, revenue_krw, announced_date를 행마다 검사해 quarter 오름차순<br>반환 actuals | FileNotFoundError 그대로<br>ValueError (오류 행을 모아 한 번에) '필수 열 누락:', 'actuals.csv 형식 오류:', 'actuals.csv 분기 중복:', 'actuals.csv 인코딩 오류:'<br>경계 빈 줄 무시, 천 단위 쉼표 허용, 매출 0 이하와 달력에 없는 날짜는 형식 오류 |
| `[preprocess]`<br>`clean_exports(raw_df: DataFrame) -> DataFrame` | 필수 원자료 열은 월, 지역, 수출액 (표준, 관세청 API, 한글 열 이름 허용, 천 달러 열은 × 1000)<br>이천, 청주(구 단위는 합산, 합계 행이 있으면 합계 행) HS 854232 행만, 같은 키는 최근 수집일 값<br>반환 exports | ValueError '필수 열 누락: ... (원자료 열: ...)', '월 형식 오류:', '지역 형식 오류:' (열은 찾았지만 모든 행을 읽지 못할 때)<br>금액 결측, 음수, 무한대 행은 제거, 0은 유효<br>품목 코드 열 없음 854232로 봄<br>0행 입력 열 검사 없이 0행 |
| `[preprocess]`<br>`upsert_records(store_df: DataFrame, new_df: DataFrame, key_cols: list[str]) -> DataFrame` | 같은 키면 new_df 행을 남기고 키 오름차순<br>입력 표는 바꾸지 않음 | ValueError 'key_cols는 비어 있을 수 없습니다.', '<store_df 또는 new_df>에 키 열이 없습니다:'<br>경계 키 열 검사는 행이 있는 표만<br>둘 다 0행 store_df 복사 |
| `[preprocess]`<br>`aggregate_quarterly(exports_df: DataFrame, fx_df: DataFrame, lag_months: int = 0) -> DataFrame` | 두 지역이 모두 있는 달만 합산 (가짜 급감 방지), months_available 1~3<br>fx_avg는 분기 일별 평균 (lag_months는 수출에만 적용)<br>반환 quarterly | ValueError 'lag_months는 0 이상이어야 합니다' (음수, bool, 비정수 거부)<br>환율 없는 분기 fx_avg NaN<br>수출 없음 0행 |
| `[forecaster]`<br>`estimate_revenue(quarterly_df: DataFrame, actuals_df: DataFrame, target_quarter: str, ratio_rule: str = 'auto', exports_df: DataFrame \| None = None) -> dict` | 기준 분기 = 대상보다 앞서고 실적이 있으며 3개월이 다 차고 수출과 환율이 0보다 큰 최근 4개 분기<br>중앙값 = 분기 수출 추정(대상 수출 × 3 ÷ 반영 개월) × 적용 비율 × 분기 평균 환율<br>auto는 기준 분기로 avg, last, drift를 채점해 절대 오차 평균이 가장 작은 규칙<br>범위는 과거 오차 60% 분위수 h로 중앙값 × (1 ± h). 대상 수출이 3개월 미만이고 exports_df가 있으면 남은 달 채우기 오차도 h에 반영<br>반환 forecast 14키 | no_data 분기 형식 오류, 대상 행 없음, 반영 개월 0, 수출이나 환율 결측<br>insufficient_history 기준 분기 4개 미만 (숫자 키는 None)<br>동점 avg, last, drift 순으로 앞선 규칙. 채점할 분기가 없으면 avg<br>채점 분기 3개 미만 ratio_range (앞 반영 개월 수출 합이 0 이하인 과거 분기는 채우기 오차 채점에서 건너뜀)<br>대상 분기와 그 뒤 실적은 읽지 않음<br>ValueError ratio_rule 오타, KeyError 열 누락 |
| `[forecaster]`<br>`detect_anomaly(exports_df: DataFrame, target_ym: str, threshold: float = 2.0) -> dict` | 대상 월과 직전 12개월의 전년 동월비(25개월 필요)로 z-score<br>abs(z) > threshold면 이상치, 양수 급증, 음수 급감<br>반환 anomaly 5키 | abs(z) = threshold 정상<br>데이터 부족 형식 오류, 0행, 필요한 달 없음, 12개월 전 합계 0, 표준편차 1e-9 미만 (이때만 yoy_pct를 채움)<br>TypeError threshold가 bool이거나 숫자가 아님 / ValueError threshold가 NaN 또는 무한대 (함수 진입 시 즉시 검사) |
| `[forecaster]`<br>`compare_guidance(forecast: dict, guidance: dict) -> dict` | 예측 방향: qoq +2% 초과 상승, -2% 미만 하락, 그 사이 보합<br>가이던스 방향: price_outlook 상승이고 D램 출하가 없거나 0 이상이면 상승, 하락이고 없거나 0 이하면 하락<br>반환 consistency 3키 (일치, 불일치, 판단불가) | 하나라도 방향 없음, 예측 보합 판단불가 (가이던스 보합, 언급없음, NA는 방향 없음)<br>예외 없음 dict 아님, bool, NaN도 판단불가 |

### 명령 (CLI)

**표 3-5. Must ① 명령**

| 명령 | 동작 | 예외와 경계 |
| --- | --- | --- |
| `python backend.py [--quarter] [--no-refresh] [--full-refresh --start]` | refresh_data(--no-refresh면 생략) → run_forecast(분기 생략 시 default_target_quarter) → 결과와 LLM 안내 출력 | RuntimeError는 경고 뒤 저장 자료로 진행, ValueError와 FileNotFoundError는 '[중단] <메시지>' 출력 뒤 끝냄 |
| `python backtest_ratio_rule.py --exports data/exports.csv` | 비율 규칙과 예상 범위를 시점 기준으로 백테스트 (그 시점에 발표된 자료만 사용) | 수출은 다음 달 15일 공개로 가정, --exports 생략 시 samples/exports_normal.csv |

## 3.4 Must ② 컨센서스 비교

**흐름:** FnGuide 엑셀 → convert_fnguide.py(load_fnguide_excel, map_consensus_quarters, load_consensus로 재검증) → data/consensus.csv → _read_consensus → select_consensus → compare_consensus, compare_actual → run_consensus → render_consensus. 판정과 지표는 예측 실행일 이전 최신 컨센서스로 정하고, 추이 그래프와 기록 표는 그 분기가 FQ1이었던 기간만 보여 준다.

**검증:** tests/test_consensus.py, test_regression.py, test_app_screens.py (함수별 매핑은 5장)

### 판정 규칙

**표 3-6. 컨센서스 판정 규칙 (compare_consensus)**

| 조건 | 판정 | comparison.status |
| --- | --- | --- |
| 컨센서스 < 하한 | 상회 전망 (알트가 컨센서스보다 높게 봄) | ok |
| 하한 ≤ 컨센서스 ≤ 상한 (경계 포함) | 부합 | ok |
| 컨센서스 > 상한 | 하회 전망 | ok |
| 예측이 ok가 아니거나, 추정, 하한, 상한 중 하나라도 숫자가 아니거나, 추정이 0 이하이거나 하한 ≤ 추정 ≤ 상한이 아님 | 비교 불가 | no_forecast (범위 폭 None) |
| 컨센서스가 없거나 0 이하 | 비교 불가 | no_consensus (범위 폭은 계산) |

차이(gap_pct) = (알트 추정 ÷ 컨센서스 - 1) × 100은 표시만 하고 판정에 쓰지 않는다. 범위 폭(band_width_pctp) = (상한 - 하한) ÷ 알트 추정 × 100이 WIDE_BAND_PCTP(30.0, 검증 기준 4의 범위 폭 상한)를 넘으면 '판정 확신 낮음'을 함께 보여 준다.

컨센서스는 as_of(예측 실행일) 이전(같은 날 포함) 값만 쓴다 (미래 값 미사용).

시점은 반영 개월 수로 정하고(timepoint_label), 예측 실행일로 정한 시점(timepoint_by_date)보다 이르면 '수출 CSV 갱신 확인'을 안내한다.

### 그래프 기간 규칙 (consensus_window)

**표 3-7. 컨센서스 추이 그래프 기간 규칙**

| 구분 | 규칙 |
| --- | --- |
| 시작 | 직전 분기 실적 발표일 (발표 당일 FQ1이 이 분기로 넘어옴). actuals.csv에 없으면 분기 첫날 + 안내 |
| 끝 | 예측 실행일과 이 분기 실적 발표 전날 중 이른 날 |
| 컨센서스 선 | 기간 안 자료 마지막 날에서 끝남. 마지막 값을 예측 실행일까지 잇지 않음 |
| 알트 가로선 | 기간 시작부터 끝까지. 실적이 발표된 분기는 이름에 '사후 재계산' |
| 증권사 점 | ③의 증권사별 최신 추정 중 발간일이 기간 안인 것 (밖이면 ③ 표에만) |
| 판정, 지표 | 기간과 상관없이 예측 실행일 이전 최신 컨센서스 (run_consensus) |

예: 2026Q4를 2026-12-06에 보면 기간은 2026-10-28~2026-12-06이고 자료는 11-18까지 16일치(116.4~127.6조 원)다. run_consensus의 history는 자르지 않는다. 리포트의 발간일 컨센서스는 그 분기가 FQ2~FQ4이던 때 값도 쓰기 때문이다.

### UI (app.py)

**표 3-8. Must ② 화면 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[구역 E]`<br>`render_consensus(result: dict \| None) -> None` | ok면 지표 4개(알트 추정, 컨센서스(기준일), 차이, 판정), 근거 줄(시점, 주의, 실적 발표 시 오차), 범위 막대<br>FQ1 기간 추이 그래프와 증권사 점(run_reports를 오류 표시 없이 읽음), 사후 검증 그래프와 표, 기록 표<br>session_state 없음 (부작용 없는 읽기라 Rerun마다 다시 계산) | result None st.info<br>파일 없음 st.warning, 형식 오류 st.error(원인 + 확인할 곳), 그 밖의 예외는 잡지 않음<br>no_forecast st.info<br>no_consensus st.info + 사후 검증<br>window 기간이 없거나 FQ1 전이면 기록 expander 제목에 'None' 대신 안내 문구 표시 |

### 백엔드 (backend.py)

**표 3-9. Must ② 백엔드 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `run_consensus(forecast: dict, as_of: str, data_dir: Path = DEFAULT_DATA_DIR, actuals: DataFrame \| None = None) -> dict` | _read_consensus → select_consensus → compare_consensus → compare_actual → 시점(timepoint_label, timepoint_by_date)<br>반환 dict 10키 (facts는 문자열 11개, 값이 없으면 '-') | 반영 개월 시점 < 날짜 시점 timepoint_note('수출 CSV 갱신 확인')<br>history는 자르지 않음<br>actuals None 실적 비교 안 함 (no_actual)<br>FileNotFoundError, ValueError 그대로<br>부작용 없음 |
| `_read_consensus(data_dir: Path) -> DataFrame` | 내용 해시가 같으면 검증해 둔 표의 복사본, 다르면 load_consensus로 다시 검증<br>반환 consensus 복사본 (프로세스 전체가 공유) | FileNotFoundError, ValueError load_consensus와 같음, 실패 결과는 저장 안 함 |
| `consensus_window(consensus_view: dict \| None, forecast_result: dict \| None) -> dict` | 표 3-7의 기간 규칙<br>반환 dict 9키 | 아직 FQ1이 아님, 기간 안 자료 없음 notes에 안내<br>직전 분기 발표일 없음 분기 첫날부터 + 안내<br>형식 오류 start, end가 None |
| `consensus_window_history(consensus_view: dict \| None, forecast_result: dict \| None) -> DataFrame` | history 중 기간 안 행만 (원래 history는 그대로) | 기간을 정할 수 없음 0행 |
| `consensus_timeline_table(consensus_view: dict \| None, reports_view: dict \| None, forecast_result: dict \| None) -> DataFrame` | 기간 안 컨센서스, 발간일이 기간 안인 증권사 추정, 알트 가로선 2점을 날짜 오름차순으로<br>반환 열 kind, name, date, revenue_trillion | 리포트 없음 reports_view=None<br>기간 안 컨센서스와 리포트가 모두 없음 0행<br>예측이 ok가 아님 알트 점 없음 |
| `quarter_track_table(forecast_result: dict \| None, data_dir: Path = DEFAULT_DATA_DIR) -> DataFrame` | 실적이 나온 분기마다 t3 시점으로 다시 계산(컨센서스는 t3 전날까지 마지막 값)해 판정, 서프라이즈, 적중<br>예측 대상 분기는 '현재' 행<br>반환 TRACK_COLUMNS 13열 | 추정이 ok가 아니거나 3개월 미만인 분기 뺌<br>'현재' 행 예측이 ok이고 실적이 아직 없을 때만<br>예측 결과 없음 0행<br>consensus.csv를 못 읽음 컨센서스 없이 |
| `track_summary(track: DataFrame) -> dict` | 평가 기간 2023Q1~2026Q2 중 적중이 정해진 분기만 세고 '항상 부합' 기준선과 나란히 (보고용, 합격 기준 아님; quarters는 정렬과 무관하게 min~max)<br>반환 dict 6키 (scored, alt_hits, baseline_hits, quarters, eval_period, eval_total) | 셀 분기 없음 scored 0, quarters '-' |
| `timepoint_by_date(quarter: str, as_of: str) -> str \| None` | 날짜 기준 t1 = 둘째 달 16일, t2 = 셋째 달 16일, t3 = 다음 달 16일부터 | t1 전, 형식 오류 None |
| `t3_date(quarter: str) -> str` | 분기 종료 다음 달 16일 (예: 2025Q4 → 2026-01-16) | ValueError '분기 형식 오류:' |
| `consensus_display_table(history: DataFrame) -> DataFrame`<br>`track_display_table(track: DataFrame) -> DataFrame`<br>`track_chart_long(track: DataFrame) -> DataFrame`<br>`trillion_text(value: object) -> str` | 기록 표, 사후 검증 표, 차트용 긴 표<br>원 단위 금액을 '104.6조 원'으로, 부호 있는 %는 -0.0%를 '+0.0%'로 정규화 | 값 없음·bool·NaN·무한대 '-' (차트용 긴 표는 그 칸을 뺌) |

### 모듈 (hynix_nowcast)

**표 3-10. Must ② 모듈 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[data_loader]`<br>`load_fnguide_excel(filepath: str) -> DataFrame` | DataGuide 엑셀: 14행 헤더(13행 '매출액(억원)', 14행 FQ1~FQ4) 뒤 일별 값<br>반환 date, fq1~fq4(억원), date 오름차순 | FileNotFoundError 그대로<br>ValueError 'FnGuide 엑셀 형식 오류: ...' (손상되거나 읽을 수 없는 엑셀, 행이나 열 부족, 헤더, 날짜나 유한 숫자가 아닌 칸·bool, 같은 날짜 두 번)<br>값이 없는 날 NaN |
| `[data_loader]`<br>`load_consensus(filepath: str) -> DataFrame` | 7열 밖의 열 거부, 행별 분기, 날짜, 금액(10억 원 이상), URL(http, https), 필수 글자 칸, checked_by ≠ recorded_by, 중복 키 검사<br>반환 consensus | FileNotFoundError 그대로<br>ValueError 앞머리는 모두 'consensus.csv '로 시작: '인코딩 오류:', '필수 열 누락:', '허용되지 않은 열:', '형식 오류:'(빈 줄은 무시하되 실제 파일 행 번호 유지), '중복:'<br>열 이름만 0행 |
| `[preprocess]`<br>`map_consensus_quarters(raw_df: DataFrame, actuals_df: DataFrame, start: str \| None = None, end: str \| None = None, recorded_by: str = 'convert_fnguide.py', checked_by: str = '확인필요') -> DataFrame` | 날짜 d의 FQk = (발표일이 d 이하인 마지막 분기) + k, 발표 당일부터 다음 분기<br>억원 × 1e8<br>반환 consensus | ValueError 'actuals.csv 갱신 필요: ...' (d 이전 발표 분기가 없거나, FQ1 분기가 끝나고 60일이 지났는데 실적이 없음)<br>빈 칸 넣지 않음, FQ1~FQ4가 모두 빈 날은 건너뜀 |
| `[preprocess]`<br>`select_consensus(consensus_df: DataFrame, target_quarter: str, as_of: str) -> dict` | 대상 분기의 as_of 이전(같은 날 포함) 최신 1건<br>반환 consensus 6키 | 없음, 인자 형식 오류, 유한하지 않은 금액·bool·비숫자 예외 없이 no_consensus (나머지 값 키 모두 None; source_url 결측·NaN은 None)<br>KeyError 열이 없는 표 |
| `[forecaster]`<br>`compare_consensus(forecast: dict, consensus: dict) -> dict` | 표 3-6의 판정 규칙<br>반환 comparison 5키 | 예외 없음 dict 아님, 키 없음, bool, NaN, 무한대, 문자열은 비교 불가 |
| `[forecaster]`<br>`compare_actual(forecast: dict, actual: dict \| None) -> dict` | error_pct = (알트 추정 ÷ 실적 - 1) × 100, 실적이 알트 범위 안, 위, 아래 중 어디인지<br>반환 actual 4키 | 예측이 ok가 아니거나 추정·하한·상한이 유한 숫자가 아니거나 추정이 0 이하이거나 하한 ≤ 추정 ≤ 상한이 아님 no_forecast<br>분기가 다름, 실적이 양수 숫자가 아님 no_actual<br>예외 없음 |
| `[forecaster]`<br>`classify_surprise(actual_krw: object, consensus_krw: object) -> str \| None` | (실적 ÷ 컨센서스 - 1) × 100이 +5.3% 초과면 '상회', -5.3% 미만이면 '하회', 그 사이 '부합' (사후 검증 전용) | 경계 ±5.3% 부합<br>값이 양수 숫자가 아님 None |
| `[forecaster]`<br>`timepoint_label(months_available: object) -> str \| None` | 반영 개월 1, 2, 3 → 't1', 't2', 't3' | 그 밖의 값, bool None |

### 명령 (CLI)

**표 3-11. Must ② 변환 스크립트**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[convert_fnguide.py]`<br>`convert(excel_path: str, out_path: Path, actuals_path: Path, start: str \| None, end: str \| None, checked_by: str = '확인필요') -> dict` | 엑셀 읽기 → 분기 매핑 → CSV 저장 → load_consensus로 다시 검증<br>명령: python convert_fnguide.py <엑셀> --checked-by <ID> (시작일 기본 2022-01-01)<br>반환 dict 5키 (rows, first_date, last_date, quarters, out) | ValueError '확인자 형식 오류' (빈칸, 쉼표, 따옴표, 줄바꿈), '변환 결과가 0행'<br>그 밖에는 load_fnguide_excel, load_actuals, map_consensus_quarters, load_consensus 메시지 그대로 |

## 3.5 Must ③ 리포트 종합

**흐름:** 리포트 PDF(reports_pdf/, git 제외) → AI 정리(prompts/report_manual_summary.md) → 다른 조원의 원문 대조 → python backend.py --check-reports → PR → data/reports.csv → run_reports → render_reports.

**검증:** tests/test_reports.py, test_regression.py, test_app_screens.py (함수별 매핑은 5장)

### 집계와 점검 규칙

증권사별 최신 1건만 집계한다 (한 증권사에 통계가 쏠리지 않게). 발간일 상한은 예측 실행일이고, 실적이 발표된 분기는 발표 전날이다 (뺀 건수는 excluded_after_announcement). 각 리포트는 발간일 이전(같은 날 포함) 최신 컨센서스와 비교한다 (run_consensus의 history 전체 사용).

아래 숫자 점검 3가지는 경고만 하고 집계에는 포함한다 (경계값은 통과). checked_by가 '확인필요'(CHECK_PENDING)인 행도 집계에 넣고 '확인 전'으로 표시하며, 모두 확인되면 '확인' 열이 사라진다.

수출 기준 환산: 계수 = 알트 예상 매출 ÷ 알트 분기 수출 추정 (= 적용 비율 × 분기 평균 환율). 각 추정 ÷ 계수는 그 매출에 필요한 이천, 청주 분기 수출이다 (참고값).

**표 3-12. 리포트 숫자 점검 기준 (check_report_estimates)**

| 점검 | 기준 | 찾으려는 실수 | 상수 |
| --- | --- | --- | --- |
| 직전 분기 실적 대비 | 0.5~2배 밖 | 단위 착오, 다른 분기 값 | REPORT_PREV_RATIO_MIN, REPORT_PREV_RATIO_MAX |
| 발간일 컨센서스 대비 | ±20% 밖 | 영업이익과 매출 혼동 | REPORT_CONSENSUS_GAP_PCT |
| 증권사 추정 중앙값 대비 | ±15% 밖, 자기 포함 3건 이상일 때만 | 한 건만 튀는 값 (2건이면 어느 쪽이 튀는지 모름) | REPORT_PEER_GAP_PCT, REPORT_PEER_MIN |

### UI (app.py)

**표 3-13. Must ③ 화면 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[구역 F]`<br>`render_reports(result: dict \| None) -> None` | ok면 매출 지표 4개, 수출 기준 지표 4개(환산할 수 있을 때), 핵심 정리, 비교 차트, 표(원문 링크는 도메인만), 집계 범위 캡션<br>session_state 없음. key_point는 st.dataframe으로만 (마크다운으로 해석하지 않음) | result None st.info<br>파일 없음 st.warning, 형식 오류 st.error(원인 + --check-reports 안내), 그 밖의 예외는 잡지 않음<br>no_reports st.info(미등록 + 집계 범위) |

### 백엔드 (backend.py)

**표 3-14. Must ③ 백엔드 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `run_reports(target_quarter: str, as_of: str, data_dir: Path = DEFAULT_DATA_DIR, forecast_result: dict \| None = None) -> dict` | load_reports → 발간일 상한(예측 실행일과 발표 전날 중 이른 날) → select_reports → summarize_reports → export_conversion<br>반환 dict 10키 | FileNotFoundError, ValueError 그대로<br>발표 뒤 발간 빼고 excluded_after_announcement에 건수<br>forecast_result None 발표일 상한과 수출 환산 없음<br>부작용 없음 |
| `export_conversion(forecast_result: dict \| None) -> dict` | 계수 = 알트 예상 매출 ÷ 분기 수출 추정<br>반환 dict 5키 (mean_export_usd는 run_reports가 채움) | 예측 없음, ok가 아님, 추정·수출·개월이 0 이하·bool·비유한이면 available False |
| `reports_checks(reports_view: dict, consensus_view: dict \| None, forecast_result: dict \| None) -> list[list[str]]` | 직전 분기 실적과 발간일 컨센서스를 찾아 check_report_estimates에 넘김<br>반환 table 행 순서의 확인할 점 목록 | 없는 자료 그 비교만 건너뜀<br>경고일 뿐 집계와 판정은 바꾸지 않음 |
| `reports_display_table(table: DataFrame, krw_per_export_usd: float \| None = None, consensus_history: DataFrame \| None = None, checks: list[list[str]] \| None = None) -> DataFrame` | 증권사, 발간일, 매출 추정, 핵심 포인트, 원문 열<br>인자가 있을 때만 발간일 컨센서스와 컨센 대비, 수출 환산(유한 양수 계수만), 점검 열 | 점검 열 길이가 표 행 수와 같고 확인할 점이 하나라도 있을 때만<br>확인 열 '확인필요' 행이 있을 때만 ('확인 전', '팀 확인') |
| `revenue_comparison_table(reports_view: dict \| None, consensus_view: dict \| None, forecast_result: dict \| None) -> DataFrame` | 비교 차트용 표 (kind, name, revenue_trillion, export_100m_usd, date), 매출 오름차순 | 숫자가 아닌 값 넣지 않음<br>환산 계수 없음 export_100m_usd NaN |
| `reports_highlights(reports_view: dict, consensus_view: dict \| None, forecast_result: dict \| None) -> list[str]` | 핵심 정리 최대 8개 (증권사 요약, 증권사 간 차이, 발간일 컨센서스 대비 — 평균 차이 0이면 '컨센서스와 같은 수준', 리포트 평균과 컨센서스, 알트와 리포트, 실적 오차, 점검 필요, 원문 대조 전) | 자료가 없는 항목 건너뜀<br>리포트 없음 빈 목록 |
| `export_text(value_usd: object) -> str` | 달러 금액을 '1,234.5억 달러'로 | 값 없음·bool·NaN·무한대 '-' |
| `[CLI: python backend.py --check-reports]`<br>`check_reports(data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None) -> dict` | load_reports 형식 검사 → 분기마다 앱과 같은 집계와 점검 → 파일 전체: 오늘 뒤 발간일, 표기만 다른 증권사 이름, 실적 발표 뒤 발간<br>반환 dict 6키 | 형식 오류, 파일 없음 예외 대신 ok False와 error<br>보조 파일(actuals, consensus)을 못 읽음 그 비교만 건너뛰고 warnings에<br>명령 종료 코드 형식 오류면 1, 통과면 0 |

### 모듈 (hynix_nowcast)

**표 3-15. Must ③ 모듈 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[data_loader]`<br>`load_reports(filepath: str) -> DataFrame` | load_consensus와 같은 공통 검사 + source_url 필수, key_point 50자 한 줄<br>반환 reports | FileNotFoundError 그대로<br>ValueError 앞머리는 모두 'reports.csv '로 시작: '인코딩 오류:', '필수 열 누락:', '허용되지 않은 열:'(금지 안내 덧붙임), '형식 오류:'(빈 줄은 무시하되 실제 파일 행 번호 유지), '중복:'<br>8열 밖의 열 거부<br>'확인필요' 행 읽고 표시만 다르게 |
| `[preprocess]`<br>`select_reports(reports_df: DataFrame, target_quarter: str, as_of: str) -> DataFrame` | as_of 이전(같은 날 포함) 증권사별 최신 1건, 발간일 내림차순(같으면 증권사 오름차순) | 인자 형식 오류, 해당 리포트 없음 0행 (열과 dtype 유지)<br>KeyError 열(quarter, published_date, broker)이 없는 표 (인자 형식과 무관하게 즉시 발생) |
| `[preprocess]`<br>`summarize_reports(reports_df: DataFrame) -> dict` | 건수, 평균, 최저, 최고, 최신 발간일<br>반환 summary 6키 | 0행 no_reports, count 0, 나머지 None<br>1행 평균 = 최저 = 최고<br>KeyError 열이 없는 표 |
| `[forecaster]`<br>`check_report_estimates(estimates: list, previous_actual_krw: object = None, consensus_at_publish: list \| None = None) -> list[list[str]]` | 표 3-12의 점검 3가지, 행마다 확인할 점 목록 (예: '직전 분기 실적의 2.40배') | 값이 없거나 0 이하 '매출 추정 값 없음'<br>비교 자료 없음 그 비교만 건너뜀<br>경계값 통과 (0.5~2배 비율도 소수 9자리 반올림으로 부동소수점 경계 오차 방지)<br>예외 없음 |

### 앱 밖 절차

**표 3-16. Must ③ 앱 밖 프롬프트**

| 파일 | 동작 | 예외와 경계 |
| --- | --- | --- |
| prompts/report_manual_summary.md (앱 밖 AI 정리 프롬프트, 앱은 읽지 않음) | 출력: CSV 줄, 근거 표(쪽, 원문 숫자와 단위), 못 찾음 목록<br>대상 분기 매출 추정만 적음 | 열 이름 줄, 50자, '확인필요'가 load_reports 계약과 같음 (5.1)<br>영업이익, 연간 값, 계산한 값은 금지 |

## 3.6 LLM 함수의 JSON 스키마 계약과 방어 동작

LLM을 쓰는 함수는 Must ①의 extract_guidance와 generate_brief_detail 두 개뿐이고 Must ②③은 LLM을 쓰지 않는다. 해석과 검사가 공개 함수 본문에 있어 아래 계약은 mock과 실제 응답에 똑같이 적용된다.

```text
extract_guidance / generate_brief_detail
  -> _request_parsed   형식이 틀리면 1번만 다시 요청 (PARSE_RETRY_COUNT = 1)
  -> _call_llm         LLM 호출의 유일한 지점, USE_MOCK이면 _mock_response
  -> _call_real        Claude API 요청, RateLimit, Timeout, 5xx만 최대 3번
```

**표 3-17. LLM 호출 설정**

| 설정 | 값 |
| --- | --- |
| USE_MOCK | 환경 변수 USE_MOCK이 'false'일 때만 실제 호출, 값이 없거나 그 밖이면 mock (비용 0원). 배포 사이트는 Streamlit Secrets 값을 환경 변수로 옮겨 씀 |
| LLM_MODEL | 기본 claude-haiku-5-5 (개발), 최종 품질 확인은 .env에서 claude-sonnet-5-5 |
| 출력과 시간 제한 | max_tokens 2000 (stop_reason이 max_tokens면 경고 기록), 요청당 20초, effort 'low' (thinking, temperature는 보내지 않음) |
| 재시도 | RateLimit, Timeout, 5xx만 최대 3번 (대기 1초, 2초, retry-after가 0 이상 유한 숫자면 최대 10초 적용, 음수·NaN·무한대·비숫자는 지수 백오프로 대체). SDK 자체 재시도는 끔 (max_retries=0) |
| 메시지 구성 | system = prompts 지시문 + INJECTION_GUARD(보안 규칙 3줄) / user = '[원문]' 또는 '[입력]' + <데이터> ... </데이터> (데이터 속 구분자 문자열은 지움) / 응답은 text 블록 중 문자열(str)인 text만 이어 붙임 (text가 None이거나 content가 비어 있어도 예외 없이 빈 문자열로 처리) |

### `extract_guidance(transcript_text: str) -> dict` (guidance 8키)

입력은 대상 분기의 직전 분기 컨콜 정리문(data/transcripts/<직전 분기>.txt, 없으면 빈 문자열)이고 '[원문]' + 구분자로 감싸 보낸다 (system = prompts/guidance_extraction.txt + 보안 규칙). 응답은 아래 스키마의 6키가 모두 있어야 해석에 성공한다 (추가 키는 무시, 증감률이 범위로 나오면 낮은 쪽, 숫자가 없으면 null로 답하게 지시).

```json
{"type": "object",
 "required": ["target_quarter", "dram_bit_growth_pct",
   "nand_bit_growth_pct", "price_outlook", "hbm_comment", "evidence"],
 "properties": {
   "target_quarter": {"type": ["string", "null"],
                      "pattern": "^[0-9]{4}Q[1-4]$"},
   "dram_bit_growth_pct": {"type": ["number", "null"],
                           "minimum": -50, "maximum": 100},
   "nand_bit_growth_pct": {"type": ["number", "null"],
                           "minimum": -50, "maximum": 100},
   "price_outlook": {"type": "string",
                     "enum": ["상승", "보합", "하락", "언급없음"]},
   "hbm_comment": {"type": "string", "maxLength": 100},
   "evidence": {"type": "array", "maxItems": 3,
                "items": {"type": "string"}}}}
```

**표 3-18. extract_guidance 응답 처리**

| 상황 | 처리 | status / llm_status |
| --- | --- | --- |
| 빈 입력 (None, 공백뿐, 문자열 아님) | LLM을 부르지 않음 | empty_input / skipped |
| mock 모드 | 규칙 기반 응답 (hbm_comment, evidence 앞에만 '[MOCK] ') | ok / mock |
| 코드 펜스, 앞뒤 설명 문장 | 코드 펜스를 지우고 첫 '{'부터 마지막 '}'까지 다시 해석 | 해석되면 ok |
| JSON이 아니거나 6키 중 하나라도 없음 | 1번 다시 요청, 그래도 실패 | parse_error / parse_error |
| RateLimit, Timeout, 5xx | 최대 3번 시도 뒤 실패 | parse_error / rate_limit, timeout, server_error |
| 인증, 권한, 모델명, 요청 형식, 연결 끊김 | 다시 시도하지 않음 | parse_error / auth, model_not_found, bad_request, connection |
| 키 없음 (USE_MOCK=false) | 요청을 보내지 않음 | parse_error / no_key |
| 값이 허용값 밖 | 그 키만 기본값: target_quarter와 증감률(bool 포함 숫자가 아니거나 범위 밖)은 None, price_outlook은 'NA'(추출 실패와 '언급없음'을 섞지 않음), hbm_comment는 빈 문자열 또는 앞 100자, evidence는 문자열만 앞 3개 | ok / ok |

가이던스 추출 실패는 화면에서 '직전 분기 가이던스와 방향 비교: 판단불가'로만 보인다 (기존 동작). V1은 '빠진 키는 기본값'이었지만 지금은 6키 중 하나라도 없으면 해석 실패다.

### `generate_brief_detail(forecast: dict, anomaly: dict, consistency: dict) -> dict` (brief detail 6키)

```json
{"type": "object", "required": ["sentences"],
 "properties": {"sentences": {
   "type": "array", "minItems": 3, "maxItems": 5,
   "items": {"type": "string", "minLength": 1, "pattern": "\\S"}}}}
```

**표 3-19. generate_brief_detail 계약**

| 항목 | 계약 |
| --- | --- |
| 입력 | build_brief_facts로 만든 facts 9개 문자열 (코드가 계산한 숫자와 정해진 판정 단어만, 사용자 텍스트 없음)을 '[입력]' + 구분자로 감싸 보냄 (system = prompts/brief_generation.txt + 보안 규칙) |
| 응답 | 위 스키마. 개조식 항목 3~5개 (한 항목 40자 안팎), 화면은 줄바꿈으로 나눠 글머리표로 그림 |
| 검사 1: 형식 | 3~5개의 비어 있지 않은 문자열이 아니면 1번 다시 요청, 그래도 틀리면 parse_error |
| 검사 2: 숫자 | 문장 속 숫자가 모두 facts 값 속 숫자이거나 3, 4, 12(ALLOWED_EXTRA_NUMBERS)여야 함 (부호는 보지 않고 전각 숫자도 같은 값). 어기면 validation_failed |
| 검사 3: 금지 표현 | '매수', '매도'가 있으면 validation_failed |
| 실패 때 | BRIEF_TEMPLATES 3항목에 facts를 채워 대체 (used_fallback True). 화면은 st.warning 안내, retryable이면 '다시 받기' 버튼 |
| 부르지 않는 경우 | forecast status가 no_data('대상 분기 수출 자료 없음 → 매출 추정 불가'), insufficient_history('비교할 과거 실적 4개 분기 미만 → 매출 추정 불가')면 안내 한 줄 (skipped) |
| 고지 | '투자 권유가 아님'은 브리프에 넣지 않고 화면 캡션(DISCLAIMER)과 CLI가 붙임 |

generate_brief(forecast: dict, anomaly: dict, consistency: dict) -> str는 generate_brief_detail의 brief만 돌려주는 얇은 함수(V1 시그니처 유지)다. build_brief_facts(forecast: dict, anomaly: dict, consistency: dict) -> dict[str, str]는 9키를 모두 채우고 값이 없으면 '확인 불가', -0.0%는 +0.0%로 쓴다.

### 실패 상태 코드와 화면 (LLM_STATUS_MESSAGES)

**표 3-20. LLM 실패 상태 코드와 화면 안내**

| llm_status (언제) | 화면 안내 (llm_message) | 다시 받기 |
| --- | --- | --- |
| ok, mock, skipped (성공, mock, 호출 안 함) | 없음 (실제 호출 성공이면 모델과 토큰 수 캡션) | - |
| no_key (USE_MOCK=false인데 키 없음) | API 키가 없어 AI 브리프를 만들지 못했습니다. .env의 ANTHROPIC_API_KEY를 확인해 주세요. | 없음 |
| rate_limit (요청 몰림 (3번 시도 뒤)) | 요청이 몰려 AI 응답을 받지 못했습니다. 30초 뒤 다시 시도해 주세요. | 있음 |
| timeout (20초 초과 (3번 시도 뒤)) | AI 응답이 늦어 시간이 초과됐습니다. 다시 시도해 주세요. | 있음 |
| server_error (5xx (3번 시도 뒤)) | AI 서버가 일시적으로 응답하지 않습니다. 잠시 뒤 다시 시도해 주세요. | 있음 |
| connection (네트워크 끊김) | 인터넷 연결을 확인한 뒤 다시 시도해 주세요. | 있음 |
| auth (키 오류, 권한 없음) | API 키가 올바르지 않거나 권한이 없습니다. .env의 ANTHROPIC_API_KEY를 확인해 주세요. | 없음 |
| model_not_found (모델 이름 오류) | 모델 이름을 찾을 수 없습니다. .env의 LLM_MODEL을 확인해 주세요. | 없음 |
| bad_request (요청 형식 문제) | AI 요청 형식에 문제가 있어 응답을 받지 못했습니다. 담당자에게 알려 주세요. | 없음 |
| parse_error (형식 재요청 뒤에도 실패) | AI 응답 형식이 올바르지 않아 기본 문장으로 보여 줍니다. | 있음 |
| validation_failed (facts 밖 숫자, 금지 표현) | AI 문장이 검증(숫자, 표현)을 통과하지 못해 기본 문장으로 보여 줍니다. | 있음 |
| unknown (그 밖 (패키지 없음 등)) | 예상하지 못한 오류로 AI 브리프를 만들지 못했습니다. 다시 시도해 주세요. | 있음 |

### 호출 횟수와 비용 상한

정상: run_forecast 1번에 LLM 요청 2번 (가이던스 1, 브리프 1). 최악: 함수 하나에 최대 6번(시도 3번 × 요청 2번), run_forecast 1번에 최대 12번이라 30초를 넘을 수 있다.

결과는 session_state(forecast_result)에 보관해 위젯 조작으로는 다시 부르지 않는다. 다시 부르는 경우는 분기 변경, '최신 자료로 다시 예측', 'AI 브리프 다시 받기' 세 가지뿐이다.

개발과 테스트는 USE_MOCK=true와 가짜 클라이언트(tests/test_llm_module.py, tests/test_regression.py)로 하고, 실제 호출은 E2E에서만 한다 (14주차 3.3 API 사용 한도 관리).