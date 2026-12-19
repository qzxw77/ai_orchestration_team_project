## 2장 최종 모듈 분해도

알트는 UI, 백엔드, LLM 3계층으로 나뉜다. UI는 app.py와 `.streamlit/config.toml`, 백엔드는 backend.py와 hynix_nowcast 패키지의 data_loader.py, preprocess.py, forecaster.py, LLM은 llm_module.py와 prompts/ 지시문이 맡는다. 앱은 data/의 파일과 정적 예시 파일(`samples/exports_normal.csv`)을 읽고, 직접 쓰는 파일은 exports.csv와 forecasts.csv 두 개뿐이다. 증권가 예상 변환, 리포트 정리, 수출과 환율 수집은 앱 밖에서 알트 팀이 명령과 프롬프트로 한다.

LLM은 Must ① 매출 예측에서만 쓴다. 구역 B가 예측을 실행할 때 회사 전망(가이던스) 추출과 브리프 작성을 부르고, 결과는 session_state에 보관해 Rerun 때 다시 부르지 않으며 브리프는 상단 고정 요약 카드(구역 B)에 보여 준다. Must ② 시장 기대 비교(① 탭)와 Must ③ 증권사 리포트 종합(② 탭)은 네트워크와 LLM 없이 CSV만 읽는다.

![그림 2-1. 3계층 모듈 분해도와 앱 밖 도구](./images/ch2_fig2-1_architecture.png)

**그림 2-1. 3계층 모듈 분해도와 앱 밖 도구**

화살표는 호출 방향이다. 구역 함수는 backend.py의 공개 함수만 부르고, backend.py가 백엔드 세 모듈과 llm_module.py를 잇는다. data/ 파일 중 actuals.csv, consensus.csv, reports.csv는 data_loader.py가 열 계약을 검증하며 읽고, 나머지 파일은 backend.py가 직접 읽고 쓴다. 맨 아래 점선 상자는 앱이 부르지 않는 앱 밖 도구다.

폴더 대신 파일 단위로 계층을 표시한 이유. 알트의 llm_module.py는 백엔드 모듈과 같은 hynix_nowcast 패키지 안에 있다. 폴더를 옮기면 import 경로와 테스트를 함께 고쳐야 해 통합 리스크만 커지므로, 구조는 그대로 두고 표 2-1에서 파일마다 계층을 표시한다. 계층 경계는 폴더 대신 호출 규칙과 테스트로 지킨다.

### 2.1 저장소 구조

```text
저장소 루트/
|-- .gitignore	.env, *.xlsx, reports_pdf/, 실행 중 생성 파일 제외
|-- .streamlit/
|   `-- config.toml	[UI 설정] 업로드 상한 5MB, 라이트 테마, 지표 숫자 크기와 제목 굵기, 최소 툴바, 오류 상세 숨김
|-- docs/	schema.md, 설계 문서 등
|-- alt/
|   |-- app.py	[UI] 구역 A, B, E, F, C, D, 상단 요약 카드 + 5개 탭, session_state
|   |-- backend.py	[백엔드 통합] 단계 함수, 표시용 표와 문구, 분기 목록, CLI
|   |-- convert_fnguide.py	[앱 밖] FnGuide 엑셀 -> consensus.csv
|   |-- backtest_ratio_rule.py	[검증 도구] 비율 규칙 백테스트
|   |-- hynix_nowcast/
|   |   |-- data_loader.py	[백엔드] 수집, CSV 검증, 엑셀 읽기
|   |   |-- preprocess.py	[백엔드] 정제, 집계, 분기 매핑, 선택
|   |   |-- forecaster.py	[백엔드] 추정, 이상치, 판정, 숫자 점검
|   |   `-- llm_module.py	[LLM] 호출 단일 지점, 재시도, 검증
|   |-- prompts/	[LLM] 가이던스, 브리프 지시문
|   |	[앱 밖] report_manual_summary.md
|   |-- data/	actuals, consensus, reports, fx, transcripts/
|   |-- samples/	예시 바로 분석, 업로드 점검용 CSV 4개 + 관세청 원자료 보관본 1개
|   |-- tests/	pytest 테스트 모음 (5.1, test_regression.py 포함)
|   |-- reports_pdf/	리포트 PDF (각자 PC, git 제외)
|   `-- README.md, requirements.txt, pytest.ini, .env.example
`-- ai_log/ 등	이전 작업 기록
```

**표 2-1. 저장소 구조와 파일별 계층**

| 경로 | 계층 | 내용 |
| --- | --- | --- |
| **저장소 루트** |  |  |
| .gitignore | 설정 | .env, *.xlsx, reports_pdf/, 실행 중 생성 파일(exports.csv, forecasts.csv, raw_exports_last.csv)을 git에서 제외. data/fx.csv는 커밋 대상이라 제외 규칙(`**/data/fx.csv`)을 두지 않는다 |
| .streamlit/config.toml | UI 설정 | 업로드 상한 5MB(`maxUploadSize = 5`), 라이트 테마(고대비 `#111827` 본문, `#2563EB` 포인트, `#F1F5F9` 보조 배경), 지표 숫자 크기와 굵기(`metricValueFontSize = "1.75rem"`, `metricValueFontWeight = 700`), 제목 굵기(`headingFontWeights`), 최소 툴바, 오류 상세 숨김. 글자 크기와 위계는 Streamlit 1.66 테마 옵션으로만 정하고 CSS(`unsafe_allow_html`)는 쓰지 않는다 |
| docs/ | 문서 | schema.md (표와 dict 형식 기준), 이 설계 문서 (제출 위치) |
| ai_log/ | 기록 | 이전 작업 기록 |
| **alt/ (앱 폴더)** |  |  |
| app.py | UI | Streamlit 진입점. 구역 A(초기 시작과 ⑤ 데이터 업로드 탭), B(상단 고정 요약 카드와 AI 브리프), E(① 시장 기대 비교), F(② 리포트 종합), C(③ 수출 현황), D(④ 상세 데이터 표)와 session_state |
| backend.py | 백엔드 통합 | 단계 함수, 예측 가능 분기 필터링, 화면 용어로 쓴 화면용 표와 핵심 정리 문자열, 화면 라벨 상수, CLI (수집, --check-reports) |
| hynix_nowcast/__init__.py | 백엔드 | 패키지 표시 (설명 한 줄) |
| hynix_nowcast/data_loader.py | 백엔드 | API 수집, 팀 CSV 검증, FnGuide 엑셀 읽기 |
| hynix_nowcast/preprocess.py | 백엔드 | 정제(사용자용 열 이름 누락 안내 포함), 집계, 분기 매핑, 선택 |
| hynix_nowcast/forecaster.py | 백엔드 | 추정, 이상치, 판정, 숫자 점검 (내부 로직 상수와 상태 코드 유지) |
| hynix_nowcast/llm_module.py | LLM | LLM 호출 단일 지점, 재시도, 응답 검증, 기본 문장 틀 |
| prompts/guidance_extraction.txt, prompts/brief_generation.txt | LLM | 회사 전망 추출, 브리프 작성 지시문 |
| prompts/report_manual_summary.md | 앱 밖 | 리포트 PDF를 reports.csv 행으로 옮기는 AI 지시문 (앱은 읽지 않음) |
| convert_fnguide.py | 앱 밖 | FnGuide 엑셀을 data/consensus.csv로 변환 |
| backtest_ratio_rule.py | 검증 도구 | 비율 규칙과 예상 범위 백테스트 |
| data/ | 데이터 | actuals, consensus, reports, fx CSV와 transcripts/ |
| samples/ | 검증, 예시 | 업로드 예시 CSV 4개(정상: 앱 내 예시 바로 분석 연결, cp949, 필수 열 누락, 용량 초과)와 관세청 원자료 보관본 `raw_exports_last(21'~).csv` 1개(앱과 테스트는 읽지 않음). 수출 자료 기간은 2024-01부터 2026-11까지 |
| tests/ | 검증 | pytest 단위, 회귀, 화면, 보안 테스트 모음 (5.1절) |
| reports_pdf/ | 앱 밖 | 리포트 PDF 보관 (각자 PC, git에는 업로드하지 않음) |
| README.md, requirements.txt, pytest.ini, .env.example | 설정 | 실행 방법, 패키지 버전 고정, 테스트 경로, 키 이름 견본 |

### 2.2 모듈별 책임과 아는 것, 모르는 것

'아는 것'은 그 파일이 import하거나 직접 다루는 대상이고, '모르는 것'은 코드에서 실제로 import하지 않거나 다루지 않는 대상이다. 모르는 것이 분명할수록 그 파일을 다른 파일 없이 단위 테스트할 수 있다.

**표 2-2. 모듈별 책임과 아는 것, 모르는 것**

| 파일 (계층) | 책임과 주요 공개 함수 | 아는 것 | 모르는 것 |
| --- | --- | --- | --- |
| app.py<br>(UI) | 화면 흐름(상단 요약 카드 + 5개 탭), 사이드바(분기, 용어 사전, 활용 데이터, 출처), Altair 차트(통일 팔레트, 직접 라벨, 호버, 공통 스타일 `_style_chart`), session_state와 상태 백업 키, 오류 안내<br>함수: load_upload, render_upload_tab, render_forecast, render_consensus, render_reports, render_exports, render_details | backend 공개 함수와 반환 dict 모양, 정적 예시 CSV 경로(`samples/exports_normal.csv`), Streamlit, Altair, backend 표시 상수(판정 라벨 `VERDICT_LABELS`, 차트 구분 이름, 표 열 이름, `WIDE_BAND_PCTP`)와 이상치, 회사 전망 상태의 화면용 짧은 매핑, 위젯 key 접두어(upload_, forecast_ 등), Secrets 키 이름 | pandas, CSV 파싱과 저장 경로(`data/`), 계산식, 판정과 점검 기준, LLM 호출 방법 |
| backend.py<br>(백엔드 통합) | 모듈을 순서대로 부르고 data/를 읽고 씀, 예측 가능 분기 목록, 표시용 표와 문자열(순화된 열 이름과 값, `%` 단위, 'YYYY년 N분기'), 화면 라벨 상수, CLI<br>함수: read_uploaded_csv, import_exports, run_forecast, run_consensus, run_reports, list_target_quarters, default_target_quarter, quarter_reflected_months_text, quarter_text, consensus_window, timeline_chart_meta, check_reports, 화면용 표 함수, refresh_data, check_api | 4개 모듈 공개 함수, data 경로(_paths), 단위 변환(억 달러, 조 원), 날짜 규칙(t3, 평가 기간, FQ1 기간, 발간일 상한), 업로드 상한(5MB, 10만 행), consensus 내용 해시 | Streamlit, 위젯, session_state, Anthropic SDK 세부, FnGuide 엑셀 형식, 리포트 PDF와 AI 정리 과정 |
| data_loader.py<br>(백엔드) | 외부 API 수집, 팀 CSV 검증, FnGuide 엑셀 읽기<br>함수: fetch_regional_exports, fetch_fx_rates, load_actuals, load_consensus, load_reports, load_fnguide_excel | API 주소와 요청 변수, .env 키 이름, CSV 열 계약(2인 확인, 금지 열, key_point 50자, http/https 링크), DataGuide 엑셀 헤더 | 다른 모듈, 화면, LLM, 계산식, 분기 매핑, 리포트 집계 규칙 |
| preprocess.py<br>(백엔드) | 정제, 병합, 분기 집계, 컨센서스 분기 매핑과 선택, 리포트 선택과 요약<br>함수: clean_exports, upsert_records, aggregate_quarterly, map_consensus_quarters, select_consensus, select_reports, summarize_reports | 표 스키마, 대상 지역, HS 코드, 원자료 열 이름 후보와 사용자용 열 이름 안내, FQk와 실적 발표일 매핑, as_of 이전 선택, 증권사별 최신 1건 규칙 | 파일 입출력, API, LLM, 화면, 판정 규칙, 발간일 상한을 정하는 방법 (상한 날짜는 backend가 계산해 as_of 인자로 넘김) |
| forecaster.py<br>(백엔드) | 숫자 계산, 판정, 숫자 점검<br>함수: estimate_revenue, detect_anomaly, compare_guidance, compare_consensus, compare_actual, classify_surprise, timepoint_label, check_report_estimates | 표와 dict, 내부 판정과 상태 상수(범위 폭 30%, 서프라이즈 ±5.3% 사후 검증 기준), 점검 상수(0.5~2배, ±20%, ±15%, 3건 이상) | 파일, API, LLM, 화면, 표시 문자열, 컨센서스와 리포트의 출처 |
| llm_module.py,<br>prompts/*.txt<br>(LLM) | LLM 호출 단일 지점, mock, 재시도, 응답 해석과 검증, 기본 문장 틀<br>함수: extract_guidance, generate_brief_detail, generate_brief, build_brief_facts | prompts 지시문, Anthropic SDK, USE_MOCK, LLM_MODEL, ANTHROPIC_API_KEY, JSON 계약 | DataFrame, data 경로, 화면, 매출 계산 방법, 컨센서스, 리포트 |
| convert_fnguide.py,<br>report_manual_summary.md<br>(앱 밖) | FnGuide 엑셀을 consensus.csv로 변환하고 load_consensus로 재검증<br>리포트 PDF를 reports.csv 행으로 옮기는 AI 지시문 | data_loader, preprocess 공개 함수, 기본 시작일 2022-01-01<br>reports.csv 열 이름 줄, 50자, 확인필요 규칙 | 화면, LLM, 판정 (앱은 두 파일을 실행하거나 읽지 않음) |
| backtest_ratio_rule.py<br>(검증 도구) | 비율 규칙(avg, last, drift, auto)과 예상 범위를 시점 기준으로 백테스트<br>함수: run_backtest, summarize, summarize_band, is_oos_split | forecaster, preprocess 공개 함수와 규칙 상수, 수출 공개일 가정(다음 달 15일), data/fx.csv와 actuals.csv | backend, 화면, LLM, 컨센서스와 리포트 |
| tests/<br>(검증) | 단위 테스트, 회귀 테스트, 보안 테스트, 화면 테스트(AppTest) | 공개 함수 계약, 가짜 클라이언트, tmp_path | 실제 API, 저장소 data/ 쓰기 (저장소 파일은 읽기만) |

### 2.3 실제 저장소와의 일치 확인

GitHub main 브랜치 화면(그림 2-2)과 코드를 표 2-1, 2-2와 대조했다. 결과는 표 2-3에 정리한다. 그림 2-2 (가)는 원본 캡처에서 오른쪽 파일 목록 창을 잘라 낸 것으로, 잘라 낸 창은 왼쪽 트리의 alt/ 목록과 내용이 같다.

**표 2-3. 설계와 저장소 대조 결과**

| 확인 항목 | 확인 방법 | 결과 |
| --- | --- | --- |
| 폴더와 파일 목록 | 표 2-1과 그림 2-2 대조 | 일치 (저장소 루트에 `.streamlit/config.toml` 포함, `tests/`에 회귀, 보안, 화면 테스트 포함) |
| 저장소 루트 | 그림 2-2 (가) | `.devcontainer/`, `.streamlit/`, `ai_log/`, `alt/`, `docs/`와 `.gitignore` 확인 |
| git 제외 파일 | 그림 2-2 (가)의 alt/ 목록, (나)의 data/ 목록 | 일치. data/에는 커밋 대상 CSV 4개(actuals, consensus, reports, fx)와 transcripts/만 있고, exports.csv, forecasts.csv, raw_exports_last.csv, .env, *.xlsx, reports_pdf/는 없음<br>fx.csv는 커밋 대상이라 `.gitignore`에 제외 규칙이 없다 (`git check-ignore -v alt/data/fx.csv` 출력 없음) |

| (가) 저장소 루트와 alt/ | (나) data/, hynix_nowcast/, prompts/ | (다) samples/, tests/ | (라) 저장소 루트 목록 |
| :---: | :---: | :---: | :---: |
| ![(가) 저장소 루트와 alt/](./images/ch2_fig2-2_a_repo_root.png) | ![(나) data/, hynix_nowcast/, prompts/](./images/ch2_fig2-2_b_data_hynix_prompts.png) | ![(다) samples/, tests/](./images/ch2_fig2-2_c_samples_tests.png) | ![(라) 저장소 루트 목록](./images/ch2_fig2-2_d_root_list.png) |

**그림 2-2. GitHub main 브랜치의 실제 저장소 구조**
