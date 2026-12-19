# 3장 함수 명세서

Must 3개를 이루는 함수의 시그니처, 입출력 타입, 예외와 경계 동작을 alt 폴더 코드 기준으로 적는다. 함수 이름, 반환 키, 메시지 앞머리, CSV 열은 공유 계약이라 바꾸려면 이 장을 먼저 고치고 그 계약을 쓰는 기능 담당의 리뷰를 받는다.

### 읽는 법

함수 표는 세 열이다. 시그니처는 코드의 def 줄과 같게 적고, 동작과 반환은 정상 경로와 돌려주는 값, 예외와 경계는 예외 종류, 메시지 앞머리, 빈 입력과 경계값 처리다. 5장 테스트 매핑의 정상, 경계, 예외 케이스가 이 두 열에서 나온다.

시그니처 칸 위의 회색 꼬리표는 위치다 (구역 A~F, 모듈 이름, CLI). 반환 뒤 괄호의 표 이름과 키 수(예: forecast 14키)는 3.2의 데이터 계약을 따른다.

Must 절(3.3~3.5)은 같은 순서로 적는다: 흐름, 규칙, UI (app.py), 백엔드 (backend.py), 모듈 (hynix_nowcast), 명령과 앱 밖 절차. LLM 함수는 3.6, 화면 문구와 표시 기준은 3.7에 모았다.

## 3.1 공통 규칙

날짜는 'YYYY-MM-DD', 월은 'YYYY-MM', 분기는 'YYYYQn' 문자열로 주고받고 ASCII 숫자만 인정한다. 화면 표시 시 분기는 'YYYY년 N분기'로 표기한다(좁은 차트 축은 'YYYYQn' 허용). 이 표기는 backend 표시 도우미 `quarter_text()` 하나로 만들고, 표시용 표의 분기 열, 안내 문구, 브리프 facts의 quarter, app이 모두 같은 함수를 쓴다.

금액은 원 단위 float(수출만 달러), 퍼센트는 100을 곱한 float이다. 반올림은 화면 문자열에서만 하고(조 원 소수 첫째 자리, 부호 있는 %), 기준값 대비 비율(예상 범위 폭, 증권사 간 추정 차이)은 '%p'가 아닌 '%'로 표기한다. 값이 없으면 화면은 '-', LLM에 넘기는 facts만 '확인 불가'로 쓴다.

dict는 정해진 키를 항상 모두 담고 값은 파이썬 기본 타입만 쓴다 (NaN 대신 None). 표는 정해진 열 순서, 키 오름차순, 행 번호 0부터이고 0행 표도 정상 표와 dtype이 같다. 받은 표와 dict는 바꾸지 않는다.

내부 로직 상수와 상태 키(`forecaster.py`의 `"ok"`, `"no_data"`, `"t1"`, `"상회 전망"`, `"부합"`, `"하회 전망"`, `"판단불가"`, `"정상"` 등)는 백엔드 로직 계약을 그대로 유지한다. 화면 표시 계층(`backend.py`의 표시용 표와 문구 함수, `preprocess.py`/`backend.py`의 사용자 오류 메시지, `prompts/brief_generation.txt`, `app.py`)은 금융 비전공자가 이해하기 쉬운 통일 용어(증권가 예상 평균, 알트 예상 매출, 필요한 수출액, 수출 대비 매출 배수, 회사 전망, 알트 팀 등)를 직접 출력한다.

화면에 보이는 값(표 칸, 차트 축과 툴팁, 안내 문구)에는 내부 코드(`t1`, `t2`, `t3`, `ok`, `insufficient_history`, '매출 컨센서스', '알트 추정', 'FQ1')를 쓰지 않는다. 차트 구분 이름과 표 열 이름은 backend 표시 상수(`KIND_CONSENSUS`, `KIND_BROKER`, `KIND_ALT`, `REPORTS_NOTE_COLUMN`, `REPORTS_CHECKED_COLUMN`)로 두고, app은 문자열을 직접 쓰지 않고 상수만 참조한다 (값을 바꿀 때 필터와 캡션 조건이 조용히 어긋나지 않게).

문서에서 원 숫자 ①~⑤만 쓰면 화면 탭 번호다. 기능 번호는 'Must ①'처럼 앞에 Must를 붙여 구분한다.

예외를 내지 않는 비교 함수(compare_*, classify_surprise, check_report_estimates, timepoint_*, LLM 함수)는 숫자 자리에 bool, NaN, 무한대, 문자열이 오면 없는 값으로 본다. select_*, summarize_reports는 분기나 날짜 인자가 틀리면 예외 없이 빈 결과를 돌려주고, 표 안의 값은 load_* 검증을 거쳤다고 보고 다시 검사하지 않는다.

시그니처의 DataFrame은 pandas.DataFrame, Path는 pathlib.Path, date는 datetime.date다. data_dir 기본값 DEFAULT_DATA_DIR은 alt/data이고 환경 변수 ALT_DATA_DIR로 바꾼다.

### 오류 규칙

**표 3-1. 오류 처리 규칙**

| 상황 | 처리 | 해당 함수 |
| --- | --- | --- |
| 외부 API 실패, 키 없음 | RuntimeError '<API 이름> 호출 실패: <원인>', '<API 이름> 키가 없습니다' (API 이름은 '관세청 API', 'ECOS API')<br>원인에는 예외 이름, HTTP 상태, API 결과 코드만 담는다 (키가 든 URL 차단, from None) | fetch_regional_exports, fetch_fx_rates |
| 사람이 고쳐야 하는 입력 | ValueError 개조식 한국어 평문 한 줄 (마크다운 서식 없음). 행 오류는 모아서 한 번에 알림 | read_uploaded_csv, clean_exports, load_*, map_consensus_quarters, run_forecast, refresh_data, convert |
| 파일 없음 | FileNotFoundError 그대로 (run_forecast, run_consensus, run_reports도 그대로 전달) | load_actuals, load_consensus, load_reports, load_fnguide_excel |
| 자료 부족, 빈 입력 | 예외 없이 status 또는 0행으로 알림 | estimate_revenue, detect_anomaly, compare_*, select_*, summarize_reports, LLM 함수 |
| 호출 실수 (열이 없는 표, ratio_rule 오타, 숫자가 아닌 threshold) | KeyError, ValueError, TypeError 그대로 (숨기지 않음) | estimate_revenue, detect_anomaly, select_*, summarize_reports |
| LLM 호출 실패 | 예외 없이 LLM_STATUS_* 상태 코드 (3.6) | _call_llm |

화면 구역 함수는 ValueError와 FileNotFoundError만 잡아 원인과 확인할 곳을 보여 주고, 나머지 예외는 잡지 않는다. 사용자 파일에서 온 문자열(파일명, 원본 열 이름, 값 예시)을 화면에 표시할 때는 항상 `_md_plain()`으로 이스케이프한다. backend 오류 메시지에는 사용자 파일의 열 이름과 값 예시가 섞이므로 메시지 일부가 아니라 전체를 `_md_plain()`에 통과시킨다.

메시지 앞머리(예: '빈 파일:', '용량 초과:', '필수 열 누락:', 'actuals.csv 형식 오류:', 'reports.csv 허용되지 않은 열:')는 계약이다. 업로드 구역(A)은 앞머리로 고치는 방법을 고르고, 나머지 구역은 메시지를 그대로 보여 준다. 함수별 앞머리는 3.3~3.5의 각 행에 적는다.

## 3.2 데이터 계약

표의 열과 dict의 키(데이터 계약)는 docs/schema.md에 둔다. 이 장의 반환 표기 중 괄호 안 이름과 키 수는 그 문서의 정의를 가리키며, 키를 더하거나 바꾸면 schema.md와 이 장을 함께 고친다.

- **표:** exports, quarterly, fx, actuals, consensus, reports, forecasts
- **dict:** upload, forecast, anomaly, guidance, consistency, consensus, comparison, actual, summary, brief detail

## 3.3 Must ① 매출 예측

**흐름:** 시작 화면 또는 ⑤ 데이터 업로드 탭(구역 A: 예시 데이터 버튼 또는 CSV 업로드) → read_uploaded_csv → import_exports(clean_exports, upsert_records) → data/exports.csv → run_forecast(load_actuals, aggregate_quarterly, estimate_revenue, detect_anomaly, extract_guidance, compare_guidance, generate_brief_detail) → 상단 고정 요약 카드(구역 B) 및 5개 탭(① E, ② F, ③ C, ④ D, ⑤ A).

**검증:** tests/test_upload_backend.py, test_ratio_rule.py, test_band.py, test_llm_module.py, test_regression.py, test_app_screens.py (함수별 매핑은 5장)

### UI (app.py)

화면 상단은 서비스 제목과 면책 고지(`backend.DISCLAIMER`)만 두고 긴 부제는 두지 않는다. 사이드바는 데이터 로드 후 위에서 아래로 **대상 분기 선택('최신 자료로 다시 예측' 버튼 포함) → 어려운 용어 쉽게 보기(접이식 사전) → 분석 대상 및 활용 데이터(현재 자료 파일명 1줄 포함) → 자료 출처(최하단)** 순서로 구성한다 (문구는 3.7 표 3-22). 데이터 로드 뒤 메인 상단에는 '현재 자료' 캡션을 두지 않는다 (사이드바 1줄과 ⑤ 탭의 현재 자료 상태로 보여 줌). 사이드바의 용어 사전, 분석 대상 및 활용 데이터, 자료 출처는 `_render_sidebar_info()` 하나가 그리고, 데이터 로드 뒤에는 `render_forecast()` 다음에 부른다. 시작 화면에서 st.stop으로 멈추는 곳은 모두 `_stop_with_sidebar()`를 거쳐 이 함수로 사이드바 정보를 먼저 그린다.

지표 숫자 크기와 제목 위계는 `.streamlit/config.toml` 테마 옵션으로 정하고 CSS는 쓰지 않는다. st.metric의 보조 문구 중 설명형(예상 범위의 산출 폭, 증권가 예상 대비의 기준 값, 반영된 수출의 반영 월)은 `delta_arrow="off"`로 화살표 없이 보이고, 지난 분기 대비 변화율만 화살표를 쓴다.

실행 순서는 상단 고정 영역(A 초기 진입 → B 상단 요약 카드) 뒤, 하단 5개 탭(`① 시장 기대 비교` E, `② 증권사 리포트 종합` F, `③ 생산 거점 수출 현황` C, `④ 상세 데이터 표` D, `⑤ 데이터 업로드` A)으로 나눠 그린다.

**표 3-2. Must ① 화면 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[구역 A]`<br>`load_upload() -> dict` | 데이터 로드 전: 시작 카드에 '예시 데이터로 바로 분석하기' 버튼(`samples/exports_normal.csv` 정적 경로 연결), CSV 업로더, 접이식 형식 안내('직접 준비한 CSV 파일 형식 보기')를 보여 주고 st.stop<br>새 파일(key = (파일 이름, 크기)가 다름) 또는 예시 버튼 클릭 시 read_uploaded_csv → import_exports 파이프라인 실행<br>반환 upload dict (key, raw, imported)<br>session_state upload_key, upload_result, upload_display_name, upload_is_sample, upload_sample_requested(시작 화면 버튼 콜백이 켜고 다음 실행 시작에서 처리) | ValueError st.error(원인 전체 `_md_plain` 적용 + 고치는 방법), 저장 안 함, `_stop_with_sidebar()`<br>예시 파일 누락 시 ValueError로 안내<br>분석에 쓴 행 0행 st.warning 뒤 저장 자료로 계속<br>그 밖의 예외는 잡지 않음 |
| `[구역 A]`<br>`render_upload_tab(upload: dict) -> None` | ⑤ 데이터 업로드 탭(소제목 '분석할 수출 자료 바꾸기'). 현재 자료 상태(파일 이름, 전체 행 중 분석에 쓴 행), '예시 데이터로 바로 분석하기' 버튼(key upload_sample_tab), CSV 업로더(key upload_file_tab), CSV 형식 안내 표 (문구는 3.7 표 3-24)<br>버튼과 업로더는 탭 안에서 바로 처리한다. 성공하면 session_state를 갱신하고 upload_last_tab_key에 지금 탭 업로더 파일의 key(없으면 None)를 기록한 뒤 st.rerun()으로 상단 요약과 ①~④ 탭을 새 자료로 다시 그림<br>업로더 파일 key가 upload_last_tab_key 또는 upload_key와 같으면 다시 처리하지 않음 (업로더에 남은 이전 파일이 예시 데이터 선택을 덮어쓰지 않게). 업로더를 비우면 upload_last_tab_key = None<br>session_state upload_last_tab_key | 교체 업로드와 예시 데이터 로드의 ValueError는 파일을 저장하지 않고 기존 upload_result를 유지한 채 탭 내부에 st.error(원인 + 고치는 방법)만 표시 (st.stop 없음)<br>실패한 파일은 key를 기록하지 않아, 업로더에 남아 있는 동안 Rerun마다 같은 오류를 다시 보여 줌 (저장 없음). X로 지우면 안내도 사라짐<br>그 밖의 예외는 잡지 않음 |
| `[구역 B]`<br>`render_forecast(upload: dict) -> dict \| None` | 사이드바 최상단에서 대상 분기 선택 (목록 list_target_quarters, 기본값 default_target_quarter, 한글 분기 표기, 도움말 '예측 가능한 분기만 표시 (두 지역 수출, 환율, 과거 4개 분기 실적 필요)') + '최신 자료로 다시 예측' 버튼(secondary)<br>(업로드 key, 분기)가 같고 버튼을 누르지 않으면 보관한 결과를 씀, 아니면 run_forecast<br>ok면 `backend.run_consensus()`를 오류 표시 없이 읽어 상단 고정 요약 카드('SK하이닉스 YYYY년 N분기 분석 결과 한눈에 보기', 4열 비율 [1.0, 1.35, 1.0, 0.9], 문구는 3.7 표 3-23)에 핵심 지표 4개(알트 예상 매출, 예상 범위, 증권가 예상 대비: 괄호 없이 '예상보다 높음'/'예상 수준'/'예상보다 낮음', 자료 없으면 `'-'`, 반영된 수출: 'N / 3개월'과 반영 월), '분석 참고' 배너(반영 개월, 예상 범위 폭 %, 산출 근거를 한 줄에 하나씩 글머리표로, 1개월 이하 또는 범위 폭 `WIDE_BAND_PCTP`(30%) 초과 시 주의 강조. 기준값은 backend가 다시 내보낸 상수를 씀), AI 핵심 요약 브리프와 LLM 상태('AI 브리프 다시 받기' 버튼 포함), 최근 월 수출 급등락 여부, 회사 전망 방향 비교(판단 불가 시 구체 사유 괄호 표시) 출력<br>반환 run_forecast 결과 (ok가 아니어도 돌려줌)<br>session_state forecast_cache_key, forecast_result | ValueError, FileNotFoundError 보관 결과를 비우고 st.error, None 반환<br>ok가 아님 st.warning 안내 (no_data면 fx.csv 확인 캡션 추가)<br>consensus.csv가 없거나 해당 분기 값이 없으면 3번째 지표는 `'-'`로 표시하고 나머지 카드는 정상 출력<br>LLM 실패 st.warning, retryable이면 'AI 브리프 다시 받기'(key forecast_llm_retry) → forecast_cache_key = None, st.rerun |
| `[구역 C]`<br>`render_exports(upload: dict) -> None` | ③ 생산 거점 수출 현황 탭(소제목 '자료 반영 결과와 월별 수출 (이천시, 청주시)'). 자료 반영 지표 4개(올린 행, 분석에 쓴 행, 새로 추가된 행, 기존 행 갱신)<br>탭 본문 상단 2열에 차트 기간(6~36개월, 기본 25) 슬라이더와 지역 멀티셀렉트 배치, 지역 전용 색(알트 파랑, 증권가 주황, 증권사 회색과 겹치지 않는 색)의 월별 수출 선 그래프 (월 축 라벨 비스듬히)<br>session_state exports_months, exports_months_saved, exports_regions, exports_regions_saved | 예상하지 못한 예외로 실행이 중간에 멈춰 ③ 탭 위젯이 그려지지 않은 뒤에도 백업 키(`*_saved`)에서 직전 선택 값 복원 (교체 실패는 st.stop이 없어 위젯 키가 정리되지 않지만 이 안전장치는 유지)<br>차트 자료 없음, 지역 미선택 st.info<br>부르는 backend 함수가 예외를 내지 않아 잡는 예외 없음 |
| `[구역 D]`<br>`render_details(upload: dict, result: dict \| None) -> None` | ④ 상세 데이터 표 탭. 소제목 없이 하위 탭 4개: 분석에 쓴 수출 자료, 분기별 집계, 예측 기록, 올린 원본 CSV (AI 요약 브리프는 구역 B 상단 요약 카드에서 표시) | result가 None 예측에 딸린 하위 탭(분기별 집계, 예측 기록)은 안내만 표시 |

### 백엔드 (backend.py)

**표 3-3. Must ① 백엔드 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `read_uploaded_csv(source: object) -> DataFrame` | 경로나 업로드 파일 객체를 모든 열 문자열로 읽음 (탐색 가능한 스트림은 읽기 전 처음으로 되감음). UTF-8(BOM 허용)로 못 읽으면 처음으로 되돌려 cp949<br>반환 모든 값이 문자열인 원자료 표 (빈칸은 빈 문자열) | ValueError '빈 파일:', '인코딩 오류:', 'CSV 형식 오류:', '용량 초과:' (개조식: `'용량 초과: 5.5MB (상한 5MB)'`, `'용량 초과: 데이터 행 상한 100,000행 초과'`)<br>경계 5MB 상한을 먼저 보고(bool size 무시), 10만 행 상한은 상한 + 1행만 읽어 판단 (같으면 통과)<br>크기를 잴 수 없는 입력 행 상한으로만 막음 |
| `import_exports(raw_df: DataFrame, data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None) -> dict` | clean_exports → upsert_records(새 값 우선) → exports.csv 저장<br>collected_at 열이 없으면 정제 뒤 올린 날짜로 채움<br>반환 dict 5키 (exports, raw_rows, clean_rows, added, updated) | ValueError clean_exports 메시지 그대로, 저장 안 함<br>같은 파일 재업로드 added 0, updated n<br>열 이름만 모두 0 |
| `read_exports(data_dir: Path = DEFAULT_DATA_DIR) -> DataFrame` | 저장된 exports 표를 읽음<br>반환 exports | 파일 없음 또는 0바이트 빈 파일 dtype을 지정한 0행 |
| `run_forecast(target_quarter: str, data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None, threshold: float = 2.0) -> dict` | 분기 형식 검사 → load_actuals → aggregate_quarterly → estimate_revenue<br>no_data가 아니면 detect_anomaly → 직전 분기 컨콜로 extract_guidance → compare_guidance → generate_brief_detail → forecasts.csv에 (quarter, as_of) 1행 upsert<br>반환 dict 16키 | no_data 안내 문장만 (LLM 0회, 이력 저장 안 함)<br>insufficient_history 가이던스 LLM 1회와 이력 저장, 브리프는 안내 한 줄<br>컨콜 파일 없음 가이던스는 LLM 없이 empty_input, 방향 비교 판단불가<br>같은 날 다시 실행 그날 이력 행을 덮어씀<br>ValueError '분기 형식 오류:', actuals.csv 오류, '컨콜 파일 인코딩 오류:'<br>FileNotFoundError actuals.csv 없음 |
| `list_target_quarters(data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None, forecastable_only: bool = True) -> list[str]` | 기본값(`forecastable_only=True`): 두 지역 수출, 환율, 과거 4개 분기 실적을 모두 충족해 매출 예측이 가능한 분기만 최근 순으로 반환. 판정은 조건을 따로 구현하지 않고 `estimate_revenue`의 status가 ok인지로 정한다 (판정 기준 단일화). default_target_quarter와 같은 내부 도우미를 써 Rerun마다 두 번 계산하지 않음<br>`forecastable_only=False`: 수출 자료가 있는 분기와 진행 중인 분기 전부 반환 | 예측 가능한 분기가 0개이거나 actuals.csv를 읽을 수 없으면 전체 목록(수출 자료 분기 + 진행 중 분기)으로 안전 폴백<br>저장 자료 없음 진행 중인 분기 1개 |
| `default_target_quarter(data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None) -> str` | 예측 가능한 가장 최근 분기 (없으면 두 지역 수출이 모두 있는 가장 최근 달의 분기) | 저장 자료 없음 진행 중인 분기 |
| `quarter_reflected_months_text(exports: DataFrame, quarter: str) -> str` | 대상 분기에서 두 지역 수출이 모두 집계된 달을 짧은 한글 기간 문구로 반환 (예: `'10월 반영'`, `'10~11월 반영'`, `'10~12월 반영'`) | 집계된 달이 없거나 분기 형식 오류 `'-'` |
| `quarter_text(quarter: object) -> str` | 'YYYYQn'을 'YYYY년 N분기'로, 'YYYYQn\~YYYYQn' 구간을 'YYYY년 N분기\~YYYY년 N분기'로 바꾸는 화면 표시 도우미. 표시용 표, 안내 문구, 브리프 facts, app이 함께 씀 (app에는 분기 표기 함수를 두지 않음) | 형식이 다르면 문자열 그대로, None은 `'-'` (예외 없음) |
| `exports_chart_table(exports: DataFrame, last_months: int = 25) -> DataFrame`<br>`exports_chart_long(exports: DataFrame, last_months: int = 25) -> DataFrame` | 차트용 넓은 표(index ym, 열 지역)와 긴 표(ym, region, export_100m_usd), 억 달러<br>대상 지역, 자료가 있는 최근 n개월만 | 빈 달은 채우지 않음<br>자료 없음 0행 |
| `quarterly_display_table(quarterly: DataFrame) -> DataFrame`<br>`history_display_table(history: DataFrame) -> DataFrame`<br>`exports_display_table(exports: DataFrame) -> DataFrame` | 억 달러, 조 원, 부호 있는 %로 바꾼 화면 전용 표 (화면 용어 열 이름과 문자열 값)<br>분기별 집계: 분기, 수출(억 달러), 반영된 수출 개월, 평균 환율(원)<br>예측 기록: 분기, 실행일, 알트 예상 매출(조 원), 하한(조 원), 상한(조 원), 지난 분기 대비, 수출 대비 매출 배수, 반영된 수출 개월, 상태(`HISTORY_STATUS_LABELS`: ok `'예측 완료'`, insufficient_history `'과거 실적 부족'`, no_data `'수출 자료 없음'`)<br>분기별 집계와 예측 기록의 분기 열은 `quarter_text` 표기 | 값 없음 '-' |
| `[CLI: python backend.py]`<br>`refresh_data(data_dir: Path = DEFAULT_DATA_DIR, today: date \| None = None, full: bool = False, start_ym: str \| None = None) -> dict` | 환율과 수출을 이어 받아 저장 (환율은 마지막 날부터, 수출은 마지막 달 3개월 전부터, 처음이거나 full이면 2021-01부터; 시작일과 시작월은 today 이하로 보정)<br>관세청 원자료는 정제 전에 raw_exports_last.csv로 저장<br>반환 dict 8키 | 한쪽이 RuntimeError warnings에 남기고 다른 쪽 계속 (그쪽 *_added는 None)<br>ValueError '수집 시작 달 형식 오류:', 관세청 응답 정제 실패 (메시지 끝에 받은 원자료 경로, 수출은 저장 안 함, 환율은 저장됨) |
| `[CLI: python backend.py --check-api]`<br>`check_api(today: date \| None = None) -> dict` | 요청 2번(관세청 경기도 최근 공표 2개월, ECOS 최근 14일)으로 키, 응답 형식, 정제 가능 여부만 확인<br>반환 dict 6키, 저장 안 함 | RuntimeError, ValueError customs_error, fx_error에 문자열로 담음 (예외를 내지 않음) |

### 모듈 (hynix_nowcast)

모듈 순서는 2장 표 2-2의 순서를 따른다: data_loader → preprocess → forecaster. llm_module은 3.6.

**표 3-4. Must ① 모듈 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[data_loader]`<br>`fetch_regional_exports(start_ym: str, end_ym: str, regions: tuple[str, ...] \| None = None) -> DataFrame` | 시도(이천 41, 청주 43) 단위로 12개월씩 나눠 페이지 끝까지 받음<br>반환 관세청 응답 열(값은 문자열) + collected_at(실행일). 시도 안 다른 시군구 행도 그대로 | ValueError '월 형식 오류:', '시작월이 끝월보다 늦습니다:'<br>RuntimeError '관세청 API 키가 없습니다', '관세청 API 호출 실패: <지역>, <원인>' (100페이지 초과 포함)<br>행 없음 collected_at 열만 있는 0행 |
| `[data_loader]`<br>`fetch_fx_rates(start_date: str, end_date: str) -> DataFrame` | ECOS 원/달러 매매기준율 일별, 1000행씩 페이지<br>반환 fx (date 오름차순, 같은 날짜는 마지막 값) | ValueError '날짜 형식 오류:', '시작일이 끝일보다 늦습니다:'<br>RuntimeError 'ECOS API 키가 없습니다', 'ECOS API 호출 실패: <원인>'<br>자료 없음(INFO-200) 0행. 날짜나 값이 잘못됐거나 0 이하인 행은 뺌 |
| `[data_loader]`<br>`load_actuals(filepath: str) -> DataFrame` | quarter, revenue_krw, announced_date를 행마다 검사해 quarter 오름차순<br>반환 actuals | FileNotFoundError 그대로<br>ValueError (오류 행을 모아 한 번에) '필수 열 누락:', 'actuals.csv 형식 오류:', 'actuals.csv 분기 중복:', 'actuals.csv 인코딩 오류:'<br>경계 빈 줄 무시, 천 단위 쉼표 허용, 매출 0 이하와 달력에 없는 날짜는 형식 오류 |
| `[preprocess]`<br>`clean_exports(raw_df: DataFrame) -> DataFrame` | 필수 원자료 열은 월, 지역, 수출액 (표준, 관세청 API, 한글 열 이름 허용, 천 달러 열은 × 1000)<br>이천, 청주(구 단위는 합산, 합계 행이 있으면 합계 행) HS 854232 행만, 같은 키는 최근 수집일 값<br>반환 exports | ValueError `'필수 열 누락: <사용자용 열 이름> 필요 (이 파일에서 읽은 열: ...)'`. 사용자용 열 이름(`REQUIRED_COLUMN_LABELS`)은 `월 열(priodTitle, 기간 또는 년월)`, `지역 열(sggNm, 시군구 또는 지역)`, `수출금액 열(expUsdAmt 또는 수출금액)`이고 빠진 열이 여럿이면 쉼표로 잇는다, `'월 형식 오류:'`, `'지역 형식 오류:'` (열은 찾았지만 모든 행을 읽지 못할 때)<br>금액 결측, 음수, 무한대 행은 제거, 0은 유효<br>품목 코드 열 없음 854232로 봄<br>0행 입력 열 검사 없이 0행 |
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

## 3.4 Must ② 시장 기대 비교 (컨센서스 비교)

**흐름:** FnGuide 엑셀 → convert_fnguide.py(load_fnguide_excel, map_consensus_quarters, load_consensus로 재검증) → data/consensus.csv → _read_consensus → select_consensus → compare_consensus, compare_actual → run_consensus → render_consensus. 판정과 지표는 예측 실행일 이전 최신 증권가 예상 평균으로 정하고, 추이 그래프와 기록 표는 그 분기가 다음 발표 분기(FQ1)였던 기간만 보여 준다.

**검증:** tests/test_consensus.py, test_regression.py, test_app_screens.py (함수별 매핑은 5장)

### 판정 규칙

**표 3-6. 증권가 예상 비교 판정 규칙 (compare_consensus)**

| 조건 | 내부 판정 키 (화면 표시) | comparison.status |
| --- | --- | --- |
| 증권가 예상 평균 < 하한 | 상회 전망 (예상보다 높음) | ok |
| 하한 ≤ 증권가 예상 평균 ≤ 상한 (경계 포함) | 부합 (예상 수준) | ok |
| 증권가 예상 평균 > 상한 | 하회 전망 (예상보다 낮음) | ok |
| 예측이 ok가 아니거나, 추정, 하한, 상한 중 하나라도 숫자가 아니거나, 추정이 0 이하이거나 하한 ≤ 추정 ≤ 상한이 아님 | 비교 불가 | no_forecast (범위 폭 None) |
| 증권가 예상 평균이 없거나 0 이하 | 비교 불가 | no_consensus (범위 폭은 계산) |

차이(gap_pct) = (알트 예상 매출 ÷ 증권가 예상 평균 - 1) × 100은 표시만 하고 판정에 쓰지 않는다. 범위 폭(band_width_pctp) = (상한 - 하한) ÷ 알트 예상 매출 × 100이 WIDE_BAND_PCTP(30.0)를 넘으면 상단 요약 카드의 '분석 참고 (주의)' 배너로 강조한다.

증권가 예상 평균은 as_of(예측 실행일) 이전(같은 날 포함) 값만 쓴다 (미래 값 미사용).

시점은 반영 개월 수로 정하고(timepoint_label), 예측 실행일로 정한 시점(timepoint_by_date)보다 이르면 '수출 CSV 갱신 확인'을 안내한다.

### 그래프 기간 및 시각화 규칙

**표 3-7. 증권가 예상 비교 그래프 규칙**

| 그래프 | 규칙 |
| --- | --- |
| 범위 막대 (`_show_consensus_band`) | 전체 회색 트랙 레일 위에 파란 알트 예상 범위 구간과 양 끝 캡 표시, 알트 예상 매출(`#2563EB`)과 증권가 예상 평균(`#D97706`) 흰 테두리 원형 마커와 점 위 수치(`'131.7조'`), 점 아래 이름('알트 예상 매출', '증권가 예상 평균') 직접 라벨. 그래프 위 한 줄 `'알트 예상 범위: 109.3~154.0조 원'`. 우측 범례는 두지 않는다 (color와 shape 범례가 따로 그려져 같은 항목이 두 번 나오지 않게)<br>X축 domain은 하한과 증권가 예상 평균 중 작은 값부터 상한과 증권가 예상 평균 중 큰 값까지에 폭의 6% 여백을 더해 명시한다. 두 값의 차이가 domain 폭의 12% 미만이면 라벨을 좌우로 나누고, 가장자리 10% 안의 점은 라벨을 안쪽으로 정렬해 잘림을 막음 |
| 추이 그래프 (`_show_consensus_timeline`) | 시작: 직전 분기 실적 발표일(없으면 분기 첫날) / 끝: 실제 데이터(증권가 예상과 리포트) 마지막 날 + 1일 여백으로 X축 축소(`clip=True`)<br>컨센서스 선(`#D97706` 계단선), 알트 가로 점선(`#2563EB`), 증권사 점(`#94A3B8` 흰 테두리 원)<br>기본 상태는 호버 툴팁으로 증권사명 확인. 체크박스 '주요 증권사 이름 표시'(`consensus_show_labels`, 기본 해제)를 켜면 최고, 최저 증권사 2곳 라벨 표시 (체크가 곧 '표시'가 되게 한 이름)<br>표시 기간, X축 범위, 라벨 대상 증권사, 증권사 수는 `backend.timeline_chart_meta()`가 계산하고 app은 그대로 그린다. 툴팁 이름은 표시 상수(증권가 예상 평균, 알트 예상 매출)를 쓰고, 날짜 눈금은 `tickCount` 6 안팎 |
| 과거 검증 그래프 (`_show_quarter_track`) | 조회 구간 라디오(`최근 8개 분기` 기본 / `전체 기간`, `consensus_track_period`)로 보는 범위를 바꾼다. `.interactive()`는 쓰지 않는다 (순서형 분기 축에는 확대가 걸리지 않아 Y축만 늘어나고, 휠이 페이지 스크롤을 가로채기 때문)<br>실제 매출(`#1F2937` 굵은 실선), 알트 예상 매출(`#2563EB` 파선 + 투명도 0.2 범위 막대), 증권가 예상 평균(`#D97706` 사각형 마커 실선), 현재 분기(속이 빈 마름모 + 점선 범위)<br>범례는 실선 레이어 기준 선 모양 기호(불투명), 분기 축 라벨은 가로(`labelAngle=0`), 툴팁 '기준'은 `stage_label`(실적 발표 뒤 다시 계산, 현재 예상) |
| 공통 스타일 (`_style_chart`) | 추이, 과거 검증, 리포트 비교, 수출 차트에 외곽 테두리 제거, 점선 가로 그리드(`#E5E7EB`), 상단 가로 범례, 축 글자 `#374151` 적용. `alt.layer(...)`로 합친 뒤 최상위 차트에만 적용한다 (`configure_*`는 레이어 안 차트에 쓸 수 없음) |

### UI (app.py)

**표 3-8. Must ② 화면 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[구역 E]`<br>`render_consensus(result: dict \| None) -> None` | ① 시장 기대 비교 탭. 소제목('#### 증권가 예상 평균과 비교')을 자료를 읽기 전에 먼저 그리고, `help` 툴팁에 출처(FnGuide 집계), 매출 비교, 추이 기간(직전 분기 실적 발표일부터 이번 분기 실적 발표 전날까지) 설명 수납 ('FQ1' 표현 없음, 기준일은 지표 라벨과 도움말에)<br>ok면 지표 4개(알트 예상 매출, 증권가 예상 평균(기준일), 알트와의 차이, 증권가 예상 대비: 상단 카드와 같은 이름, 도움말에 '(부합)' 같은 내부 키 괄호 없음), 판정 근거(상단 카드와 중복되는 반영 시점과 범위 폭 경고 제외, `timepoint_note`와 실적 발표 시 오차는 유지), 이중 트랙 범위 막대, 호버 중심 추이 그래프, 과거 성적과 단순 기준선 강조 배너(`alt_hits <= baseline_hits`이면 주의 경고) + 구간 전환 과거 검증 그래프와 표(서프라이즈 열 제외, `적중` 열 헤더 툴팁 "실제 매출이 증권가 예상 평균의 ±5.3% 안이면 '예상 수준'으로 보고 알트 판정과 같으면 O"), 일별 기록 expander (문구는 3.7 표 3-24)<br>위젯 key `consensus_show_labels`, `consensus_track_period` | result None st.info<br>파일 없음 st.warning, 형식 오류 st.error(원인 + 확인할 곳)를 제목 아래에 표시, 그 밖의 예외는 잡지 않음<br>no_forecast st.info<br>no_consensus st.info + 과거 검증<br>window 기간이 없거나 직전 발표 전이면 기록 expander 제목에 'None' 대신 안내 문구 표시 |

### 백엔드 (backend.py)

**표 3-9. Must ② 백엔드 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `run_consensus(forecast: dict, as_of: str, data_dir: Path = DEFAULT_DATA_DIR, actuals: DataFrame \| None = None) -> dict` | _read_consensus → select_consensus → compare_consensus → compare_actual → 시점(timepoint_label, timepoint_by_date)<br>반환 dict 10키 (facts는 문자열 11개, 값이 없으면 '-', `band_width`는 `'42.0%'` 형식) | 반영 개월 시점 < 날짜 시점 timepoint_note `'예측 실행일 기준으로는 수출 2개월 반영 시점인데 1개월만 반영됨 → 수출 CSV 갱신 확인'`<br>history는 자르지 않음<br>actuals None 실적 비교 안 함 (no_actual)<br>FileNotFoundError, ValueError 그대로<br>부작용 없음 |
| `_read_consensus(data_dir: Path) -> DataFrame` | 내용 해시가 같으면 검증해 둔 표의 복사본, 다르면 load_consensus로 다시 검증<br>반환 consensus 복사본 (프로세스 전체가 공유) | FileNotFoundError, ValueError load_consensus와 같음, 실패 결과는 저장 안 함 |
| `consensus_window(consensus_view: dict \| None, forecast_result: dict \| None) -> dict` | 직전 분기 실적 발표일~예측 실행일(또는 실적 발표 전날) 기간 계산<br>반환 dict 9키 (`notes`는 내부 파일, 도구 이름 없이 사용자용 한국어 안내, 분기는 'YYYY년 N분기') | notes 문구: 직전 분기 발표일 없음 `'직전 분기(2026년 3분기) 실적 발표일 자료 없음 → 분기 첫날부터 표시'`, 발표 전 `'예측 실행일(2026-12-19)이 직전 분기 실적 발표 전 → 아직 추이 집계 시작 전'`, 기간 안 자료 없음 `'<시작>~<끝> 증권가 예상 평균 자료 없음 (자료 반영 전)'`, 자료가 먼저 끝남 `'증권가 예상 자료 마지막 날 2026-11-18 → 그 뒤로 선을 잇지 않음 (이후 자료 반영 전)'`, 발표된 분기 `'실적 발표(2026-10-28) 전날까지 표시, 알트 값은 실적 발표 뒤 다시 계산한 값'`<br>형식 오류 start, end가 None |
| `consensus_window_history(consensus_view: dict \| None, forecast_result: dict \| None) -> DataFrame` | history 중 기간 안 행만 (원래 history는 그대로) | 기간을 정할 수 없음 0행 |
| `consensus_timeline_table(consensus_view: dict \| None, reports_view: dict \| None, forecast_result: dict \| None) -> DataFrame` | 기간 안 일별 증권가 예상 평균, 발간일이 기간 안인 개별 증권사 예상, 알트 예상 매출 가로선 2점을 날짜 오름차순으로<br>반환 열 kind(표시 상수 `KIND_CONSENSUS` `'증권가 예상 평균'`, `KIND_BROKER` `'개별 증권사'`, `KIND_ALT` `'알트 예상 매출'`), name(증권사명, `'증권가 예상 평균'`, `'알트 예상 매출'`, 실적 발표 뒤에는 `'알트 예상 매출 (실적 발표 뒤 다시 계산)'`, 괄호 안은 `POSTHOC_NOTE`), date, revenue_trillion | 리포트 없음 reports_view=None<br>기간 안 증권가 예상과 리포트가 모두 없음 0행<br>예측이 ok가 아님 알트 점 없음 |
| `timeline_chart_meta(timeline: DataFrame, window: dict) -> dict` | 추이 그래프를 그리는 데 필요한 값을 계산 (app이 DataFrame을 다루지 않게)<br>반환 dict 6키: start, end(제목에 쓰는 실제 자료 기간, 알트 가로선 제외), x_start, x_end(X축 범위: 자료 마지막 날 + 1일, 하루뿐이면 시작 하루 전부터), broker_count(int: 기간 안 증권사 점 수), major_brokers(list[dict]: 매출 예상 최고, 최저 증권사 name, date, revenue_trillion, label `'유안타증권 (147.1조)'`, 1곳뿐이면 1개) | 0행 표 window의 start, end로 채우고 broker_count 0, major_brokers []<br>window에도 날짜가 없으면 네 날짜 키 모두 `''`<br>예외 없음 |
| `quarter_track_table(forecast_result: dict \| None, data_dir: Path = DEFAULT_DATA_DIR) -> DataFrame` | 실적이 나온 분기마다 t3 시점으로 다시 계산(컨센서스는 t3 전날까지 마지막 값)해 판정, 내부 서프라이즈 구분, 적중을 한 표로 모음<br>예측 대상 분기는 '현재' 행<br>반환 TRACK_COLUMNS 13열 | 추정이 ok가 아니거나 3개월 미만인 분기 뺌<br>'현재' 행 예측이 ok이고 실적이 아직 없을 때만<br>예측 결과 없음 0행<br>consensus.csv를 못 읽음 컨센서스 없이 |
| `track_summary(track: DataFrame) -> dict` | 평가 기간 2023Q1\~2026Q2 중 적중이 정해진 분기만 세고 단순 기준(매번 '예상 수준' 고정) 적중 수와 나란히 계산 (보고용; quarters는 정렬과 무관하게 min\~max)<br>반환 dict 6키 (scored, alt_hits, baseline_hits, quarters, eval_period, eval_total) | 셀 분기 없음 scored 0, quarters '-' |
| `timepoint_by_date(quarter: str, as_of: str) -> str \| None` | 날짜 기준 t1 = 둘째 달 16일, t2 = 셋째 달 16일, t3 = 다음 달 16일부터 | t1 전, 형식 오류 None |
| `t3_date(quarter: str) -> str` | 분기 종료 다음 달 16일 (예: 2025Q4 → 2026-01-16) | ValueError '분기 형식 오류:' |
| `consensus_display_table(history: DataFrame) -> DataFrame`<br>`track_display_table(track: DataFrame) -> DataFrame`<br>`track_chart_long(track: DataFrame) -> DataFrame`<br>`trillion_text(value: object) -> str` | 화면 용어로 쓴 화면 전용 표와 차트 긴 표<br>기록 표: 기준일, 증권가 예상 평균(조 원), 출처(`'FnGuide'`)<br>과거 검증 표: 분기(`quarter_text`), 기준 시점(과거 `'3개월 반영 YYYY-MM-DD'`, 대상 분기 `'현재 예상 YYYY-MM-DD (N개월 반영)'`), 실제 매출(조 원), 알트 예상(범위, 조 원), 증권가 예상(조 원), 알트 판정(`VERDICT_LABELS`: `예상보다 높음`/`예상 수준`/`예상보다 낮음`/`비교 불가`), 적중(O, X, 판정할 수 없으면 '-'). 서프라이즈 열은 두지 않는다 (내부 `surprise` 열은 적중 계산에만 씀)<br>`TRACK_SERIES_LABELS`: 실제 매출, 알트 예상 매출, 증권가 예상 평균. `track_chart_long`은 툴팁용 `stage_label`(`'실적 발표 뒤 다시 계산'`, `'현재 예상'`)을 더한 7열<br>원 단위 금액을 '104.6조 원'으로, 부호 있는 %는 -0.0%를 '+0.0%'로 정규화 | 값 없음, bool, NaN, 무한대 '-' (차트용 긴 표는 그 칸을 뺌) |

### 모듈 (hynix_nowcast)

**표 3-10. Must ② 모듈 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[data_loader]`<br>`load_fnguide_excel(filepath: str) -> DataFrame` | DataGuide 엑셀: 14행 헤더(13행 '매출액(억원)', 14행 FQ1\~FQ4) 뒤 일별 값<br>반환 date, fq1\~fq4(억원), date 오름차순 | FileNotFoundError 그대로<br>ValueError 'FnGuide 엑셀 형식 오류: ...' (손상되거나 읽을 수 없는 엑셀, 행이나 열 부족, 헤더, 날짜나 유한 숫자가 아닌 칸과 bool, 같은 날짜 두 번)<br>값이 없는 날 NaN |
| `[data_loader]`<br>`load_consensus(filepath: str) -> DataFrame` | 7열 밖의 열 거부, 행별 분기, 날짜, 금액(10억 원 이상), URL(http, https), 필수 글자 칸, checked_by ≠ recorded_by, 중복 키 검사<br>반환 consensus | FileNotFoundError 그대로<br>ValueError 앞머리는 모두 'consensus.csv '로 시작: '인코딩 오류:', '필수 열 누락:', '허용되지 않은 열:', '형식 오류:'(빈 줄은 무시하되 실제 파일 행 번호 유지), '중복:'<br>열 이름만 0행 |
| `[preprocess]`<br>`map_consensus_quarters(raw_df: DataFrame, actuals_df: DataFrame, start: str \| None = None, end: str \| None = None, recorded_by: str = 'convert_fnguide.py', checked_by: str = '확인필요') -> DataFrame` | 날짜 d의 FQk = (발표일이 d 이하인 마지막 분기) + k, 발표 당일부터 다음 분기<br>억원 × 1e8<br>반환 consensus | ValueError 'actuals.csv 갱신 필요: ...' (d 이전 발표 분기가 없거나, FQ1 분기가 끝나고 60일이 지났는데 실적이 없음)<br>빈 칸 넣지 않음, FQ1~FQ4가 모두 빈 날은 건너뜀 |
| `[preprocess]`<br>`select_consensus(consensus_df: DataFrame, target_quarter: str, as_of: str) -> dict` | 대상 분기의 as_of 이전(같은 날 포함) 최신 1건<br>반환 consensus 6키 | 없음, 인자 형식 오류, 유한하지 않은 금액, bool, 비숫자 예외 없이 no_consensus (나머지 값 키 모두 None; source_url 결측과 NaN은 None)<br>KeyError 열이 없는 표 |
| `[forecaster]`<br>`compare_consensus(forecast: dict, consensus: dict) -> dict` | 표 3-6의 판정 규칙<br>반환 comparison 5키 | 예외 없음 dict 아님, 키 없음, bool, NaN, 무한대, 문자열은 비교 불가 |
| `[forecaster]`<br>`compare_actual(forecast: dict, actual: dict \| None) -> dict` | error_pct = (알트 추정 ÷ 실적 - 1) × 100, 실적이 알트 범위 안, 위, 아래 중 어디인지<br>반환 actual 4키 | 예측이 ok가 아니거나 추정, 하한, 상한이 유한 숫자가 아니거나 추정이 0 이하이거나 하한 ≤ 추정 ≤ 상한이 아님 no_forecast<br>분기가 다름, 실적이 양수 숫자가 아님 no_actual<br>예외 없음 |
| `[forecaster]`<br>`classify_surprise(actual_krw: object, consensus_krw: object) -> str \| None` | (실적 ÷ 컨센서스 - 1) × 100이 +5.3% 초과면 '상회', -5.3% 미만이면 '하회', 그 사이 '부합' (내부 과거 적중 계산 전용) | 경계 ±5.3% 부합<br>값이 양수 숫자가 아님 None |
| `[forecaster]`<br>`timepoint_label(months_available: object) -> str \| None` | 반영 개월 1, 2, 3 → 't1', 't2', 't3' | 그 밖의 값, bool None |

### 명령 (CLI)

**표 3-11. Must ② 변환 스크립트**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[convert_fnguide.py]`<br>`convert(excel_path: str, out_path: Path, actuals_path: Path, start: str \| None, end: str \| None, checked_by: str = '확인필요') -> dict` | 엑셀 읽기 → 분기 매핑 → CSV 저장 → load_consensus로 다시 검증<br>명령: python convert_fnguide.py <엑셀> --checked-by <ID> (시작일 기본 2022-01-01)<br>반환 dict 5키 (rows, first_date, last_date, quarters, out) | ValueError '확인자 형식 오류' (빈칸, 쉼표, 따옴표, 줄바꿈), '변환 결과가 0행'<br>그 밖에는 load_fnguide_excel, load_actuals, map_consensus_quarters, load_consensus 메시지 그대로 |

## 3.5 Must ③ 증권사 리포트 종합

**흐름:** 리포트 PDF(reports_pdf/, git 제외) → AI 정리(prompts/report_manual_summary.md) → 다른 팀원의 원문 대조 → python backend.py --check-reports → PR → data/reports.csv → run_reports → render_reports.

**검증:** tests/test_reports.py, test_regression.py, test_app_screens.py (함수별 매핑은 5장)

### 집계와 점검 규칙

증권사별 최신 1건만 집계한다 (한 증권사에 통계가 쏠리지 않게). 발간일 상한은 예측 실행일이고, 실적이 발표된 분기는 발표 전날이다 (뺀 건수는 excluded_after_announcement). 각 리포트는 발간일 이전(같은 날 포함) 최신 증권가 예상 평균과 비교한다 (run_consensus의 history 전체 사용).

아래 숫자 점검 3가지는 경고만 하고 집계에는 포함한다 (경계값은 통과). checked_by가 '확인필요'(CHECK_PENDING)인 행도 집계에 넣고 '확인 전'으로 표시하며, 모두 확인되면 '확인' 열이 사라진다.

수출 기준 환산: 계수 = 알트 예상 매출 ÷ 알트 분기 수출 예상 (= 수출 대비 매출 배수 × 분기 평균 환율). 각 예상 ÷ 계수는 그 매출에 필요한 이천, 청주 분기 수출액이다 (참고값).

**표 3-12. 리포트 숫자 점검 기준 (check_report_estimates)**

| 점검 | 기준 | 찾으려는 실수 | 상수 |
| --- | --- | --- | --- |
| 직전 분기 실적 대비 | 0.5~2배 밖 | 단위 착오, 다른 분기 값 | REPORT_PREV_RATIO_MIN, REPORT_PREV_RATIO_MAX |
| 발간일 증권가 예상 대비 | ±20% 밖 | 영업이익과 매출 혼동 | REPORT_CONSENSUS_GAP_PCT |
| 증권사 예상 중앙값 대비 | ±15% 밖, 자기 포함 3건 이상일 때만 | 한 건만 튀는 값 (2건이면 어느 쪽이 튀는지 모름) | REPORT_PEER_GAP_PCT, REPORT_PEER_MIN |

### UI (app.py)

**표 3-13. Must ③ 화면 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `[구역 F]`<br>`render_reports(result: dict \| None) -> None` | ② 증권사 리포트 종합 탭(소제목 '증권사 최신 리포트와 알트 예상 비교', 문구는 3.7 표 3-24). ok면 매출 지표 4개(리포트, 리포트 평균 예상, 최저~최고, 알트 예상 매출), 수출 기준 지표 4개(알트 분기 수출 예상, 증권가 예상에 필요한 수출, 리포트 평균에 필요한 수출, 수출 1달러당 매출), 핵심 정리(`reports_highlights` 문장을 그대로), 통일 팔레트 비교 차트(Y축 이름은 `revenue_comparison_table`의 name), 표(원문 링크는 도메인만), 집계 범위 캡션. '확인 전', '유의 사항' 캡션 줄은 표에 `REPORTS_CHECKED_COLUMN`, `REPORTS_NOTE_COLUMN` 열이 있을 때만<br>session_state 없음. key_point는 st.dataframe으로만 (마크다운으로 해석하지 않음) | result None st.info<br>파일 없음 st.warning, 형식 오류 st.error(원인 + 확인할 곳), 그 밖의 예외는 잡지 않음<br>no_reports st.info(미등록 + 집계 범위) |

### 백엔드 (backend.py)

**표 3-14. Must ③ 백엔드 함수**

| 시그니처 | 동작과 반환 | 예외와 경계 |
| --- | --- | --- |
| `run_reports(target_quarter: str, as_of: str, data_dir: Path = DEFAULT_DATA_DIR, forecast_result: dict \| None = None) -> dict` | load_reports → 발간일 상한(예측 실행일과 발표 전날 중 이른 날) → select_reports → summarize_reports → export_conversion<br>반환 dict 10키 | FileNotFoundError, ValueError 그대로<br>발표 뒤 발간 빼고 excluded_after_announcement에 건수<br>forecast_result None 발표일 상한과 수출 환산 없음<br>부작용 없음 |
| `export_conversion(forecast_result: dict \| None) -> dict` | 계수 = 알트 예상 매출 ÷ 분기 수출 예상<br>반환 dict 5키 (mean_export_usd는 run_reports가 채움) | 예측 없음, ok가 아님, 추정, 수출, 개월이 0 이하, bool, 비유한이면 available False |
| `reports_checks(reports_view: dict, consensus_view: dict \| None, forecast_result: dict \| None) -> list[list[str]]` | 직전 분기 실적과 발간일 증권가 예상 평균을 찾아 check_report_estimates에 넘김<br>반환 table 행 순서의 확인할 점 목록 | 없는 자료 그 비교만 건너뜀<br>경고일 뿐 집계와 판정은 바꾸지 않음 |
| `reports_display_table(table: DataFrame, krw_per_export_usd: float \| None = None, consensus_history: DataFrame \| None = None, checks: list[list[str]] \| None = None) -> DataFrame` | 증권사, 발간일, 매출 예상(조 원), 핵심 포인트, 원문 열<br>인자가 있을 때만 발간일 증권가 예상(조 원), 증권가 예상 대비, 필요한 수출(억 달러)(유한 양수 계수만), 유의 사항 열 | 유의 사항 열 길이가 표 행 수와 같고 확인할 점이 하나라도 있을 때만<br>확인 열 '확인필요' 행이 있을 때만 ('확인 전', '팀 확인')<br>두 열 이름은 표시 상수(`REPORTS_NOTE_COLUMN`, `REPORTS_CHECKED_COLUMN`)이고, app의 캡션 조건도 이 상수로 검사 |
| `revenue_comparison_table(reports_view: dict \| None, consensus_view: dict \| None, forecast_result: dict \| None) -> DataFrame` | 비교 차트용 표 (kind: 표시 상수 `'개별 증권사'`, `'증권가 예상 평균'`, `'알트 예상 매출'` / name: 증권사명, `'증권가 예상 평균'`, `'알트 예상 매출'`. name은 차트 Y축에 그대로 보이므로 '알트 추정', '매출 컨센서스' 같은 내부 이름을 쓰지 않음 / revenue_trillion, export_100m_usd, date), 매출 오름차순 | 숫자가 아닌 값 넣지 않음<br>환산 계수 없음 export_100m_usd NaN |
| `reports_highlights(reports_view: dict, consensus_view: dict \| None, forecast_result: dict \| None) -> list[str]` | 핵심 정리 최대 8개를 아래 순서와 형식으로 만든다 (app은 받은 문장을 그대로 글머리표로 그림)<br>1 `'증권사 11곳 평균 130.2조 원, 최고 유안타증권 147.1조 원, 최저 대신증권 125.4조 원'`<br>2 `'증권사 예상치 차이(최고-최저): 평균의 16.6%'`<br>3 `'발간일 증권가 예상 평균 대비: 11건 중 10건 상회, 평균 +3.3% → 증권사 최신 예상이 증권가 예상 평균보다 높은 쪽'` (낮으면 '낮은 쪽', 0이면 '증권가 예상 평균과 같은 수준')<br>4 `'리포트 평균 vs 증권가 예상 평균(2026-11-18, 127.4조 원): +2.2% → 리포트가 높음'` (기준일이 최신 리포트보다 이르면 끝에 `' (증권가 예상 평균 기준일이 최신 리포트보다 이전)'`)<br>5 `'알트 예상 매출 131.7조 원, 리포트 평균 대비 +1.1%, 리포트 범위 안'` (범위 밖이면 끝을 `'가장 낮은 리포트(125.4조 원)보다 낮음'` 또는 `'가장 높은 리포트(147.1조 원)보다 높음'`)<br>6 실적이 발표된 분기만 `'실적 104.6조 원 대비 리포트 평균 오차 -6.3% (실적 발표 전날 2026-10-27까지 발간된 리포트 기준)'`<br>7 `'다른 증권사와 차이가 큰 예상 1건: 유안타증권 (표의 '유의 사항' 열 참고)'`<br>8 `'추가 확인 예정 리포트 1건 포함 (원문 최종 확인 진행 중)'` | 자료가 없는 항목 건너뜀<br>리포트 없음 빈 목록 |
| `export_text(value_usd: object) -> str` | 달러 금액을 '1,234.5억 달러'로 | 값 없음, bool, NaN, 무한대 '-' |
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
| prompts/report_manual_summary.md (앱 밖 AI 정리 프롬프트, 앱은 읽지 않음) | 출력: CSV 줄, 근거 표(쪽, 원문 숫자와 단위), 못 찾음 목록<br>대상 분기 매출 예상만 적음 | 열 이름 줄, 50자, '확인필요'가 load_reports 계약과 같음 (5.1)<br>영업이익, 연간 값, 계산한 값은 금지 |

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
| 재시도 | RateLimit, Timeout, 5xx만 최대 3번 (대기 1초, 2초, retry-after가 0 이상 유한 숫자면 최대 10초 적용, 음수, NaN, 무한대, 비숫자는 지수 백오프로 대체). SDK 자체 재시도는 끔 (max_retries=0) |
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

가이던스 추출 실패 또는 자료 부재는 상단 요약 카드에서 '회사 전망과 방향 비교: 판단 불가 (구체 사유)'로 표시된다 (자료 없음, 추출 실패, 변화 ±2% 이내 보합, 방향 언급 없음 등으로 사유 분기).

### `generate_brief_detail(forecast: dict, anomaly: dict, consistency: dict) -> dict` (brief detail 6키)

```json
{"type": "object", "required": ["sentences"],
 "properties": {"sentences": {
   "type": "array", "minItems": 3, "maxItems": 5,
   "items": {"type": "string", "minLength": 1, "pattern": "\S"}}}}
```

**표 3-19. generate_brief_detail 계약**

| 항목 | 계약 |
| --- | --- |
| 입력 | build_brief_facts로 만든 facts 9개 문자열 (코드가 계산한 숫자와 정해진 판정 단어만, 사용자 텍스트 없음)을 '[입력]' + 구분자로 감싸 보냄 (system = prompts/brief_generation.txt + 보안 규칙) |
| 응답 | 위 스키마. 개조식 항목 3~5개 (한 항목 40자 안팎, 쉬운 용어 '수출 대비 매출 배수' 등 사용), 화면은 상단 요약 카드에서 줄바꿈으로 나눠 글머리표로 그림 |
| 검사 1: 형식 | 3~5개의 비어 있지 않은 문자열이 아니면 1번 다시 요청, 그래도 틀리면 parse_error |
| 검사 2: 숫자 | 문장 속 숫자가 모두 facts 값 속 숫자이거나 3, 4, 12(ALLOWED_EXTRA_NUMBERS)여야 함 (부호는 보지 않고 전각 숫자도 같은 값). 어기면 validation_failed |
| 검사 3: 금지 표현과 표시 형식 | '매수', '매도' 또는 마크다운 링크, 이미지, URL, HTML 태그가 있으면 validation_failed |
| 실패 때 | BRIEF_TEMPLATES 3항목에 facts를 채워 대체 (used_fallback True): `'{quarter} 예상 매출 {estimate} (범위 {range}), 지난 분기 대비 {qoq}'`, `'근거: 수출 {months} 반영 × 최근 4개 분기 실적으로 정한 수출 대비 매출 배수 {ratio}'`, `'최근 월 이천, 청주 메모리 수출 전년 동월 대비 {export_yoy} (급등락 여부 {anomaly}), 회사 전망 비교 {consistency}'`. mock 응답도 같은 틀에 '[MOCK] '을 붙인다. 화면은 st.warning 안내, retryable이면 'AI 브리프 다시 받기' 버튼 |
| 부르지 않는 경우 | forecast status가 no_data('대상 분기 수출 자료 없음 → 매출 추정 불가'), insufficient_history('비교할 과거 실적 4개 분기 미만 → 매출 추정 불가')면 안내 한 줄 (skipped) |
| 고지 | '투자 권유가 아님'은 브리프에 넣지 않고 화면 상단 고지(DISCLAIMER)와 CLI가 붙임 |

generate_brief(forecast: dict, anomaly: dict, consistency: dict) -> str는 generate_brief_detail의 brief만 돌려주는 얇은 함수다. build_brief_facts(forecast: dict, anomaly: dict, consistency: dict) -> dict[str, str]는 9키를 모두 채우고 값이 없으면 '확인 불가', -0.0%는 +0.0%로 쓴다. quarter 값은 화면 표기와 같은 'YYYY년 N분기'(`quarter_text`와 같은 규칙), consistency 값은 화면 표기와 같은 '일치', '불일치', '판단 불가'다 (숫자 2026, 4는 그대로라 숫자 검증 결과는 같음). prompts/brief_generation.txt의 facts 설명과 작성 규칙도 같은 용어('수출 대비 매출 배수', '급등락 여부', '회사 전망 비교', '지난 분기 대비')를 쓴다.

### 실패 상태 코드와 화면 (LLM_STATUS_MESSAGES)

**표 3-20. LLM 실패 상태 코드와 화면 안내**

| llm_status (언제) | 화면 안내 (llm_message) | 다시 받기 |
| --- | --- | --- |
| ok, mock, skipped (성공, mock, 호출 안 함) | 없음 (실제 호출 성공이면 모델과 토큰 수 캡션) | - |
| no_key (USE_MOCK=false인데 키 없음) | AI 연결 설정이 없어 AI 브리프를 만들지 못했습니다. 관리자에게 알려 주세요. | 없음 |
| rate_limit (요청 몰림 (3번 시도 뒤)) | 요청이 몰려 AI 응답을 받지 못했습니다. 30초 뒤 다시 시도해 주세요. | 있음 |
| timeout (20초 초과 (3번 시도 뒤)) | AI 응답이 늦어 시간이 초과됐습니다. 다시 시도해 주세요. | 있음 |
| server_error (5xx (3번 시도 뒤)) | AI 서버가 일시적으로 응답하지 않습니다. 잠시 뒤 다시 시도해 주세요. | 있음 |
| connection (네트워크 끊김) | 인터넷 연결을 확인한 뒤 다시 시도해 주세요. | 있음 |
| auth (키 오류, 권한 없음) | AI 연결 설정에 문제가 있어 AI 브리프를 만들지 못했습니다. 관리자에게 알려 주세요. | 없음 |
| model_not_found (모델 이름 오류) | AI 모델 설정에 문제가 있어 AI 브리프를 만들지 못했습니다. 관리자에게 알려 주세요. | 없음 |
| bad_request (요청 형식 문제) | AI 요청 형식에 문제가 있어 응답을 받지 못했습니다. 담당자에게 알려 주세요. | 없음 |
| parse_error (형식 재요청 뒤에도 실패) | AI 응답 형식이 올바르지 않아 기본 문장으로 보여 줍니다. | 있음 |
| validation_failed (facts 밖 숫자, 금지 표현) | AI 문장이 검증(숫자, 표현)을 통과하지 못해 기본 문장으로 보여 줍니다. | 있음 |
| unknown (그 밖 (패키지 없음 등)) | 예상하지 못한 오류로 AI 브리프를 만들지 못했습니다. 다시 시도해 주세요. | 있음 |

### 호출 횟수와 비용 상한

정상: run_forecast 1번에 LLM 요청 2번 (가이던스 1, 브리프 1). 최악: 함수 하나에 최대 6번(시도 3번 × 요청 2번), run_forecast 1번에 최대 12번이라 30초를 넘을 수 있다.

결과는 session_state(forecast_result)에 보관해 위젯 조작으로는 다시 부르지 않는다. 다시 부르는 경우는 분기 변경, '최신 자료로 다시 예측', 'AI 브리프 다시 받기', 새 데이터 업로드 교체 네 가지뿐이다.

개발과 테스트는 USE_MOCK=true와 가짜 클라이언트(tests/test_llm_module.py, tests/test_regression.py)로 하고, 실제 호출은 E2E에서만 한다.

## 3.7 화면 문구와 표시 기준

화면에 보이는 글자(제목, 지표, 배너, 캡션, 도움말, 표 머리글, 차트 축과 툴팁)의 기준이다. 5장 E2E의 기대 결과는 이 절의 문구를 따른다. 작은따옴표나 백틱 안의 글자는 화면에 그대로 나오는 문구이고, 숫자 예시는 2026-12-19 기준 저장소 자료로 계산한 값이다.

- **개조식:** 핵심을 앞에, 한 줄에 한 가지, 명사형 종결로 쓴다 (app.py 팀 규칙 5). 여러 사실을 한 줄에 잇지 않고 글머리표로 나눈다.
- **기호:** 화면 문구에는 가운뎃점과 긴 줄표를 쓰지 않는다. 사실을 잇던 곳은 줄을 나누고, 낱말을 잇던 곳은 쉼표나 '와/과'로 쓴다. 범위는 물결표, 흐름은 화살표(→)를 쓴다. 도움말(help) 본문은 이 기호 규칙만 적용하고 내용은 유지한다.
- **분기와 내부 코드:** 분기는 `quarter_text()`의 'YYYY년 N분기'(차트 축만 'YYYYQn'). 화면 값에는 3.1의 내부 코드를 쓰지 않는다.
- **이스케이프:** 사용자 파일에서 온 글자는 `_md_plain()`, 마크다운으로 그리는 문장 속 물결표는 `_md_tilde()`로 이스케이프한다 (취소선 방지).
- **같은 값은 같은 이름:** 알트 예상 매출, 증권가 예상 평균, 증권가 예상 대비, 지난 분기 대비, 반영된 수출 개월, 실적 발표 뒤 다시 계산.

**표 3-21. 화면 위계**

| 수준 | 호출 | 쓰는 곳 |
| --- | --- | --- |
| 페이지 제목 | `st.title` | '알트(ALT): 기업 매출 분석 종합 서비스' |
| 고지 | `st.caption` | `backend.DISCLAIMER` 한 줄 (긴 부제 없음) |
| 상단 요약 카드 제목 | `st.subheader` + help | 'SK하이닉스 2026년 4분기 분석 결과 한눈에 보기' |
| 탭 첫 소제목 | `st.markdown("#### ...", help=...)` | 탭 이름을 되풀이하지 않는다 (표 3-24) |
| 섹션 라벨 | `st.markdown("**...**")` | '매출 기준', '과거 분기별 예측 정확도 검증' 등 |
| 판정 근거, 안내 | `st.markdown` 글머리표 | 흐린 st.caption으로 쓰지 않는다 |
| 각주 | `st.caption` | 출처, 집계 범위, 차트 읽는 법 |
| 테마 | `.streamlit/config.toml` | 본문 `#111827`, 보조 배경 `#F1F5F9`, 포인트 `#2563EB`, 지표 숫자 `metricValueFontSize = "1.75rem"`, `metricValueFontWeight = 700`, 제목 굵기 `headingFontWeights = [700, 700, 650, 600]`. CSS와 `unsafe_allow_html`은 쓰지 않는다 |

**표 3-22. 사이드바 (데이터 로드 후 위에서 아래로)**

| 순서 | 요소와 문구 |
| --- | --- |
| 1 | selectbox '대상 분기 (매출을 예상할 분기)' (key `forecast_quarter`), 도움말 '- 예측 가능한 분기만 표시 (두 지역 수출, 환율, 과거 4개 분기 실적 필요)', '- 기본값: 예측 가능한 가장 최근 분기'<br>버튼 '최신 자료로 다시 예측' (secondary, key `forecast_refresh`), 도움말 '- 확정 매출, 환율 자료가 바뀐 경우 새로 계산', '- 같은 분기는 보관한 결과를 재사용하므로 다시 계산하려면 클릭' |
| 2 | expander '어려운 용어 쉽게 보기' (표 3-25) |
| 3 | '**분석 대상 및 활용 데이터**' 아래 '- 기업: SK하이닉스', '- 생산 거점: 이천시, 청주시 메모리 반도체(HS 854232)', '- 활용 데이터: 관세청 수출, 한국은행 환율, 증권가 예상 평균, 증권사 리포트', '- 현재 자료: exports_normal.csv (예시 데이터)' (현재 자료 줄은 데이터 로드 뒤에만. 사용자 파일은 파일 이름만 `_md_plain`으로) |
| 4 | '**자료 출처**' 아래 '- 증권가 예상 평균: 금융정보업체 FnGuide 집계', '- 증권사 리포트: 알트 팀이 AI로 요약 후 원문 대조 확인' |

시작 화면의 사이드바는 2~4만 그린다 (3의 현재 자료 줄 없음). '첫 사례', '다른 기업 확장 가능' 문구, 업로더, 예시 데이터 버튼은 사이드바에 두지 않는다.

**표 3-23. 상단 요약 카드 (구역 B)**

| 요소 | 문구와 규칙 |
| --- | --- |
| 열 | `st.columns([1.0, 1.35, 1.0, 0.9])` 4열 (2×2로 바꾸지 않음, 잘림은 지표 숫자 크기로 해결) |
| 지표 1 | '알트 예상 매출', 값 `'131.7조 원'`, 보조 `'+25.8% (지난 분기 대비)'` (화살표 자동). 직전 분기 실적이 없으면 보조 없음 |
| 지표 2 | '예상 범위', 값 `'109.3~154.0조 원'`, 보조 `'과거 오차 ±17.0% 적용'` (`band_method`가 ratio_range면 보조 없음), `delta_color="off"`, `delta_arrow="off"` |
| 지표 3 | '증권가 예상 대비', 값 `backend.VERDICT_LABELS` (`'예상보다 높음'`, `'예상 수준'`, `'예상보다 낮음'`, 자료 없으면 `'-'`), 보조 `'증권가 예상 평균 127.4조 원'` (자료 없으면 보조 없음), 화살표 없음 |
| 지표 4 | '반영된 수출', 값 `'2 / 3개월'`, 보조 `quarter_reflected_months_text()` 결과 `'10~11월 반영'`, 화살표 없음 |
| 분석 참고 배너 | 주의(반영 1개월 이하 또는 범위 폭이 `WIDE_BAND_PCTP` 초과)는 st.warning 첫 줄 `'**분석 참고 (주의):** 불확실성이 크므로 단독 판단보다 보조 참고용'`, 보통은 st.info 첫 줄 `'**분석 참고:**'`<br>아래 글머리표 3줄: `'분기 3개월 중 2개월 수출만 반영 (남은 1개월은 월평균 보정)'` 또는 `'분기 3개월 수출 모두 반영'` / `'예상 범위 폭: 예상 매출의 34.0% (30% 초과)'` (넘지 않으면 괄호 없음) / `'산출 근거: 과거 7개 분기 오차(±17.0%) 기반'` (ratio_range면 `'산출 근거: 과거 4개 분기 수출 대비 매출 배수 범위 기반'`) |
| 브리프 | 테두리 상자 안 `'**AI 핵심 요약 브리프 (2026년 4분기)**'` 아래 항목마다 글머리표. mock이면 캡션 `'- [MOCK] = 테스트용 고정 문장 예시 (실제 AI 연결 시 자동 생성 문장으로 표시)'`<br>LLM 실패는 st.warning `'- <llm_message>'`, `'- 상태: <llm_status>'`, 재시도할 수 있으면 버튼 'AI 브리프 다시 받기' (key `forecast_llm_retry`)<br>실제 호출 성공 캡션 `'실제 Claude 응답: 모델 <모델>, 입력 <n> 토큰, 출력 <n> 토큰'` |
| 아래 2줄 | `'- 최근 월 수출: **급등락 없음(정상)**'` (급증 `'평소보다 급증'`, 급감 `'평소보다 급감'`, 자료 부족 `'판단 불가 (자료 부족)'`)<br>`'- 회사 전망과 방향 비교: **판단 불가** (<사유>)'`. 사유는 `'직전 분기 실적발표 자료 없음'`, `'실적발표 자료에서 회사 전망 추출 실패'`, `'직전 분기 확정 매출 없어 변화 방향 비교 불가'`, `'알트 예상 매출 변화가 ±2% 이내로 뚜렷한 방향 없음'`, `'회사 가격 전망이 보합이라 방향 비교 불가'`, `'회사 발표에 뚜렷한 가격과 출하 방향 언급 없음'`, `'회사 발표의 가격 전망과 D램 출하 방향이 엇갈림'` 중 하나. 일치, 불일치는 `'**일치** (알트 예상 상승, 회사 전망 상승)'` 형식 |
| 예측 불가 | st.warning `'**YYYY년 N분기 매출 예상 불가**'` 아래 `'- <브리프 안내 문장>'`. no_data면 캡션 `'- 수출 CSV를 올렸는데도 이 안내가 보이면 환율 자료(data/fx.csv) 확인 필요'` |

**표 3-24. 시작 화면과 탭별 문구**

| 위치 | 첫 소제목 | 주요 문구 |
| --- | --- | --- |
| 시작 화면 | 테두리 카드 `st.subheader('분석 시작하기')` | 안내 `'- 별도 파일 준비 없이 **예시 데이터**로 바로 분석 결과를 확인하거나, 직접 준비한 수출 CSV를 업로드'`, `'- 대상: 생산 거점(이천시, 청주시) 메모리 반도체 월별 수출 자료'` / primary 버튼 '예시 데이터로 바로 분석하기' (key `upload_sample_main`) / 업로더 '또는 직접 준비한 시군구별 수출 CSV를 끌어다 놓으세요' (key `upload_file`) / expander '직접 준비한 CSV 파일 형식 보기' |
| 업로드 오류 상자 | (시작 화면, ⑤ 탭 공통) | st.error `'**<파일 이름> 처리 실패**'` + `'- 원인: <메시지 전체>'` 아래 `'- 고치는 방법: <앞머리별 안내>'`, `'- 이 파일 내용은 저장하지 않음 → 고친 파일을 다시 업로드'`. 필수 열 누락 안내는 `'첫 줄 열 이름에 월(priodTitle, 기간 또는 년월), 지역(sggNm, 시군구 또는 지역), 수출금액(expUsdAmt 또는 수출금액) 3개가 모두 있는지 확인'` |
| ① 시장 기대 비교 | '#### 증권가 예상 평균과 비교' (help: 출처 FnGuide 집계, 비교 대상은 주가가 아닌 분기 매출, 추이 기간은 직전 분기 실적 발표일부터 이번 분기 실적 발표 전날까지) | 지표 '알트 예상 매출', '증권가 예상 평균 (11/18 기준)', '알트와의 차이', '증권가 예상 대비'. 판정 근거 줄, `timepoint_note`가 있으면 `'- 주의: <timepoint_note>'`, 실적이 발표된 분기는 `'- 실적 발표됨: 실제 매출 ..., 알트 오차 ..., 실제 매출은 알트 예상 범위 안 (실적 발표 뒤 다시 계산한 값)'` |
| ① 범위 막대 | (그래프 위 한 줄) | `'**알트 예상 범위:** 109.3~154.0조 원'`, 점 위 수치 `'131.7조'`, `'127.4조'`, 점 아래 이름 '알트 예상 매출', '증권가 예상 평균', X축 제목 '매출 (조 원)' |
| ① 추이 그래프 | `'**2026년 4분기 증권가 예상의 변화 (2026-10-28~2026-11-18)**'` | 체크박스 '주요 증권사 이름 표시' (기본 해제, key `consensus_show_labels`), 도움말 '- 끄면(기본): 증권사 점에 마우스를 올려 이름과 매출 예상 확인', '- 켜면: 매출 예상이 가장 높은 곳과 낮은 곳 2곳의 이름을 그래프에 표시'<br>캡션 `'- 증권가 예상 자료는 2026-11-18까지 반영 (빈 오른쪽 구간 축소 표시)'`, `'- 알트 예상 매출: 2026-12-19 기준 예상 값을 기간 전체 가로 점선으로 표시'` (실적이 발표된 분기는 `'실적 발표 뒤 다시 계산한 값'`), `'- 개별 증권사 점: ② 탭의 최신 예상 11건 (마우스를 올리면 상세 확인)'` (기간 밖 발간이 있으면 `', 이전 발간 N건은 ② 표에서 확인'`) |
| ① 과거 검증 | '**과거 분기별 예측 정확도 검증**' | 적중률 배너(아래 행), 라디오 '조회 구간' ('최근 8개 분기' 기본, '전체 기간'), 도움말 '- 기본값: 최근 8개 분기', '- 전체 기간: 자료가 있는 모든 분기'<br>표 `적중` 열 툴팁 `"실제 매출이 증권가 예상 평균의 ±5.3% 안이면 '예상 수준'으로 보고 알트 판정과 같으면 O"`<br>캡션 `'- 선 구분: 실제 매출(짙은 실선), 알트 예상 매출(파란 파선과 음영 범위), 증권가 예상 평균(주황 사각형 실선)'`, `'- 채운 점과 선: 지난 분기, 3개월 수출이 모두 나온 시점(분기 끝난 다음 달 16일) 기준으로 실적 발표 뒤 다시 계산한 값'`, `'- 속이 빈 마름모와 점선 범위: 실적 발표 전 현재 분기의 예상 값 (기준 시점이 달라 선으로 잇지 않음)'` (서프라이즈, 깜짝 실적 설명과 확대 안내 없음)<br>일별 기록 expander `'증권가 예상 일별 기록 (2026-10-28~2026-12-19)'`, 기간이 없으면 `'(기간 정보 없음)'`, 직전 분기 발표 전이면 `'(아직 직전 분기 실적 발표 전)'` |
| ① 적중률 배너 | (과거 검증 소제목 아래) | 알트가 단순 기준보다 많이 맞힘: st.info `'**과거 판정 적중률: 4 / 6회 (66.7%)**'` 아래 `'- 단순 기준('예상 수준' 고정) 3회보다 1회 많음'`, `'- <집계 기준>, 참고용'`<br>같거나 적음: st.warning `'**과거 판정 적중률: 3 / 6회 (50.0%)**'` 아래 `'- 단순 기준('예상 수준' 고정)과 같은 3회 → 단독 판단이 아닌 보조 참고용'` (적으면 `'... 3회보다 1회 적음 → ...'`), `'- <집계 기준>'`<br>집계 기준: `'평가 기간 14개 분기 중 자료가 있는 6개 분기(2025년 1분기~2026년 2분기) 기준'` (모두 있으면 `'2023년 1분기~2026년 2분기 기준'`). 집계 분기가 없으면 st.info `'**과거 판정 적중률: 집계 가능 분기 없음** (<기간> 기준 자료 부족)'` |
| ② 증권사 리포트 종합 | '#### 증권사 최신 리포트와 알트 예상 비교' (help: 알트 팀이 원문을 AI로 요약하고 원문과 대조한 자료, 증권사별 최신 1건만 집계) | '**매출 기준**' 지표 '리포트', '리포트 평균 예상', '최저~최고', '알트 예상 매출' / '**수출 기준 (생산 거점 분기 수출로 환산)**' 지표 '알트 분기 수출 예상', '증권가 예상에 필요한 수출', '리포트 평균에 필요한 수출', '수출 1달러당 매출' / '**핵심 정리**' 상자 (표 3-14 `reports_highlights`) / 비교 차트 / 표 / 캡션 `'- 집계 범위: ...'`, `'- 핵심 포인트: 알트 팀이 리포트 원문을 AI로 요약한 한 줄 (원문은 링크로 연결, 투자의견과 목표주가 미표시)'`, `'- 확인 전: 알트 팀이 원문과 최종 대조 중인 리포트 포함'`, `'- 유의 사항: 다른 자료와 차이가 커서 참고 시 유의가 필요한 예상치 (평균 집계에는 포함)'` |
| ③ 생산 거점 수출 현황 | '#### 자료 반영 결과와 월별 수출 (이천시, 청주시)' | 지표 '올린 행', '분석에 쓴 행', '새로 추가된 행', '기존 행 갱신' / 캡션 `'- 같은 월, 지역 자료는 새 값으로 갱신, 없던 달은 추가 (아래 차트 필터는 그래프에만 적용)'` / 필터 '차트 기간 (최근 몇 개월)', '차트에 표시할 지역' / 캡션 `'표시 구간 2025-12 ~ 2026-11, 최근 12개월, 단위: 억 달러, 출처: 관세청 시군구별 수출'` / 안내 `'- 차트로 표시할 이천시, 청주시 수출 자료 없음'`, `'- 위 필터에서 지역을 1개 이상 선택 필요'` |
| ④ 상세 데이터 표 | 소제목 없음 (하위 탭 이름이 제목 역할) | 하위 탭 '분석에 쓴 수출 자료', '분기별 집계', '예측 기록', '올린 원본 CSV'. 캡션 `'- 이천시, 청주시 메모리 반도체 월별 수출 (저장 자료와 이번에 불러온 자료 전체)'`, `'- 두 지역 수출이 모두 있는 달만 더한 분기 합계와 분기 평균 환율'`, `'- 2026년 4분기 예측 실행 기록 (같은 날 다시 실행하면 그날 값으로 갱신)'`, `'- 불러온 CSV 원본 그대로 (다른 지역과 품목 행 포함)'`. 예측이 없으면 `'- 매출 예측 결과 없음 → 분기별 집계와 예측 기록은 표시 불가'` |
| ⑤ 데이터 업로드 | '#### 분석할 수출 자료 바꾸기' | 현재 자료 상태 `'- 현재 자료: exports_normal.csv (예시 데이터)'`, `'- 전체 981행 중 분석에 쓴 행 70행'` / 버튼 '예시 데이터로 바로 분석하기' (key `upload_sample_tab`) / 업로더 '직접 준비한 시군구별 수출 CSV 업로드 (최대 5MB)' (key `upload_file_tab`) / expander '직접 준비한 CSV 파일 형식 보기' (시작 화면과 같은 표) |

**표 3-25. 용어 사전 ('어려운 용어 쉽게 보기', 7개)**

| 용어 | 설명 |
| --- | --- |
| 증권가 예상 평균 (컨센서스) | 여러 증권사 애널리스트가 내놓은 이번 분기 매출 예상치의 평균 |
| 알트 예상 매출 | 이천, 청주 메모리 반도체 수출 통계와 환율로 계산한 분기 매출 예상치 |
| 예상 범위 | 과거 같은 방식으로 계산했을 때 실제 매출 오차의 60%가 들어온 구간 |
| 수출 대비 매출 배수 | 원화로 바꾼 수출액 1원어치가 기업 매출 몇 원으로 이어지는지 보여 주는 배수 |
| 필요한 수출액 | 증권가나 리포트가 예상한 매출이 나오려면 이천, 청주에서 나와야 할 분기 수출 규모 |
| 회사 전망 (가이던스) | 회사가 지난 분기 실적 발표회(컨퍼런스콜)에서 밝힌 다음 분기 출하와 가격 전망 |
| 단순 기준 | 매 분기 무조건 '예상 수준'이라고만 답했을 때 맞힌 횟수 (알트 성적 비교 기준) |

서프라이즈(깜짝 실적)와 평균 오차율(MAPE) 항목은 두지 않는다 (화면에 나오지 않는 용어).

**표 3-26. 차트 색과 화면 이름**

| 대상 | 색 | 화면 이름 (backend 상수) |
| --- | --- | --- |
| 알트 예상 매출 | `#2563EB`, 범위 구간 `#93C5FD` | '알트 예상 매출' (`KIND_ALT`) |
| 증권가 예상 평균 | `#D97706` | '증권가 예상 평균' (`KIND_CONSENSUS`) |
| 개별 증권사 | `#94A3B8` | 점 이름은 증권사명, 범례는 '개별 증권사' (`KIND_BROKER`) |
| 실제 매출 | `#1F2937` | '실제 매출' (`TRACK_SERIES_LABELS`) |
| 이천시, 청주시 (수출 차트) | `#0F766E`, `#7C3AED` | 지역 이름 |
| 범위 막대 레일, 가로 그리드 | `#E5E7EB` | 없음 |
| 축 글자 | `#374151` | 없음 |
