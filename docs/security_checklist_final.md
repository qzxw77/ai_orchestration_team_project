# 알트(ALT) 최종 보안 체크리스트

| 번호 | 점검 내용 | 점검 근거 (테스트·명령) | 확인 | 
| ----- | ----- | ----- | ----- | 
| 1 | `.env`, `.env.*`, `.streamlit/secrets.toml`이 `.gitignore`에 등록되어 있고 git status에 나타나지 않음 | `test_sec2_env_and_secrets_files_are_ignored_and_untracked`, `git check-ignore -v alt/.env alt/.streamlit/secrets.toml`, [캡처](images/security/01_env_ignored.png) | ☑ | 
| 2 | `git log --all` 히스토리(원격 전 브랜치)에 키·`.env` 커밋 이력 없음 | `git log --all --oneline -- .env`, `git log --all -p \| grep -nE "sk-ant-[A-Za-z0-9_-]{20,}"`, `git log --all --oneline -S "sk-ant"`, [캡처](images/security/02_git_history_clean.png) | ☑ | 
| 3 | 코드·노트북·프롬프트·문서·데이터 전체에 키 하드코딩 없음 | `test_sec1_no_key_literals_in_project_files`, `grep -rn "sk-ant" .`, `grep -rn "api_key\s*=\s*[\"']" .`, [캡처](images/security/03_no_hardcoded_key.png) | ☑ | 
| 4 | 키 값을 print·logging·화면 출력에 넣지 않음 | `test_sec1_no_output_call_prints_key_values` | ☑ | 
| 5 | LLM 로그에 키·프롬프트·응답 원문을 남기지 않음 | `test_sec1_llm_logs_keep_no_key_prompt_or_response` | ☑ | 
| 6 | 공공 API 오류 메시지에 serviceKey가 든 URL이 나오지 않음 | `test_sec1_public_api_errors_hide_service_key` | ☑ | 
| 7 | `.env.example`로 팀 설정 형식 공유 중 (키 값은 빈칸, `USE_MOCK=false` 과금 안내 주석) | `test_sec1_env_example_leaves_key_values_empty` | ☑ | 
| 8 | `st.secrets`는 진입점 `app.py` 한 곳에서만 읽음 | `test_sec3_only_app_reads_streamlit_secrets` | ☑ | 
| 9 | `.env` 없이 Secrets만 있을 때 키가 환경 변수로 주입되고 화면에 보이지 않음 | `test_sec3_streamlit_secrets_become_the_key_source` | ☑ | 
| 10 | `data/`, `samples/`, `prompts/`에 이메일·전화번호·주민등록번호 형식 없음 | `test_sec4_repo_data_has_no_contact_patterns`, `test_sec4_data_scan_still_catches_contacts_in_csv_cells` | ☑ | 
| 11 | `consensus.csv`, `reports.csv`의 기록자·확인자 열은 실명이 아닌 ID | `test_sec4_person_columns_hold_ids_not_names` | ☑ | 
| 12 | 증권사 리포트 PDF는 커밋되지 않음 | `test_sec4_report_pdfs_are_ignored`, `git check-ignore -v alt/reports_pdf/x.pdf` | ☑ | 
| 13 | LLM 전송 내용(지시문, 컨콜 텍스트, facts)에 PII 형식 없음 | `test_prompt_files_have_no_pii`, `test_transcript_files_have_no_pii`, `test_brief_request_has_no_pii`, `test_guidance_request_has_no_pii` | ☑ | 
| 14 | 업로드 CSV에 넣은 PII가 정제 결과에 남지 않음 | `test_pii_in_upload_does_not_survive_cleaning` | ☑ | 
| 15 | `ai_log/`, 팀원 README, 캡처 이미지에 연락처 없음 | 캡처 64장 육안 확인, 텍스트 경로 검색 (2026-12-17) | ☑ | 
| 16 | 업로드 파일의 형식·필수 컬럼·용량 검증 로직 존재 | `test_sec5_wrong_content_with_csv_name_is_rejected`, `test_missing_column_message_lists_only_uploaded_columns`, `test_too_large_file_raises_capacity_error`, `test_empty_file_raises_korean_value_error` | ☑ | 
| 17 | Streamlit 서버 업로드 상한(5MB)이 앱 상한과 같음 | `test_sec5_streamlit_upload_limit_matches_backend` | ☑ | 
| 18 | 앱에 자유 글자 입력 위젯 없음 (입력은 CSV 업로드와 고정 목록 선택뿐) | `test_sec5_app_has_no_free_text_input` | ☑ | 
| 19 | Codespaces 실행 설정에서 XSRF 보호를 끄지 않음 | `test_sec5_devcontainer_keeps_xsrf_protection` | ☑ | 
| 20 | 시스템 프롬프트에 인젝션 방어 문구와 데이터 구분자 적용 | `test_sec6_instructions_in_system_and_data_inside_one_delimiter_block` | ☑ | 
| 21 | 겹쳐 쓴 태그로 데이터 구역을 닫고 빠져나갈 수 없음 | `test_sec6_nested_delimiter_cannot_close_the_data_block` | ☑ | 
| 22 | 가이던스 자유 문장(hbm_comment, evidence)은 화면·터미널에 표시하지 않음 | `test_sec6_guidance_free_text_is_never_displayed` | ☑ | 
| 23 | 업로드 CSV에 넣은 인젝션 문구가 LLM 요청에 들어가지 않음 (E2E-12 자동화) | `test_sec6_injection_text_in_uploaded_csv_never_reaches_llm` | ☑ | 
| 24 | LLM 응답을 검증 없이 실행·저장·표시하지 않음 (JSON 파싱 + facts 밖 숫자 거절) | `test_invalid_json_is_requested_once_more_then_falls_back`, `test_number_outside_facts_falls_back_with_validation_status` | ☑ | 
| 25 | LLM 브리프에 링크·이미지·HTML이 있으면 표시하지 않음 | `test_sec6_brief_with_markdown_link_or_image_falls_back`, `test_brief_with_display_markup_falls_back` | ☑ | 
| 26 | 업로드 오류: 원인과 고치는 방법만, Traceback·경로·키 없음, 저장 안 함 | `test_sec7_bad_upload_shows_cause_and_fix_only` | ☑ | 
| 27 | 서버 data 파일 오류에 내부 경로가 보이지 않음 | `test_sec7_forecast_file_errors_hide_internal_paths` | ☑ | 
| 28 | LLM 실패 시 예외 문장 없이 원인별 안내만 보임 | `test_sec7_llm_failure_shows_cause_without_exception_text` | ☑ | 
| 29 | 파일 이름·열 이름이 오류 상자에서 서식·링크로 바뀌지 않음 | `test_sec7_upload_error_does_not_render_file_content_as_markdown` | ☑ | 
| 30 | 예상하지 못한 예외에도 화면에는 일반 안내만, Traceback은 로그에만 | `test_sec7_unexpected_error_shows_generic_message_only` | ☑ | 
| 31 | CSV 파서 오류는 한국어 원인만 보이고 라이브러리 메시지 숨김 | `test_sec7_csv_parser_error_hides_library_message` | ☑ | 
| 32 | LLM 실패 안내에 `.env` 등 내부 설정 이름이 없음 | `test_sec7_llm_messages_hide_internal_setting_names` | ☑ | 
| 33 | RateLimit·Timeout은 재시도, 인증 오류는 재시도하지 않음 | `test_rate_limit_then_success_retries`, `test_timeout_every_time_stops_after_max_attempts`, `test_auth_error_is_not_retried` | ☑ | 
| 34 | 재시도 가능한 LLM 실패에 안내와 '다시 받기' 버튼 제공 | `test_sec8_retryable_llm_failure_offers_retry_and_recovers` | ☑ | 
| 35 | 공공 API(관세청, ECOS) 실패 시 예외로 멈추지 않고 키 없는 메시지 반환 | `test_sec8_public_api_failures_are_reported_not_raised` | ☑ | 
| 36 | 고정 버전 환경에서 pytest 전체 통과 | `python -m pytest -q -rxs` → `341 passed, 2 skipped` (2026-12-17, `20d527b`, [캡처](images/security/36_pytest_all_pass.png)), 47번 수정 후 `342 passed, 2 skipped`, 교차 테스트 반영 최종 기준(PR-12a, 2026-12-20) `460 passed, 7 skipped` (git 저장소 밖 실행, 건너뛴 7건은 git 이력 검사 5건과 `LIVE_LLM=1` 전용 2건) | ☑ | 
| 37 | Streamlit Cloud Secrets에 `ANTHROPIC_API_KEY`, `USE_MOCK`, `LLM_MODEL` 등록 확인 (키 값은 가리고 캡처) | share.streamlit.io > 앱 Settings > Secrets, 배포 담당 확인 (2026-12-17): 세 값 모두 등록, `USE_MOCK = "false"` | ☑ | 
| 38 | git 이력 속 실명(커밋 `0c91408`)에 대한 본인 동의와 이력 유지 결정 기록 | 해당 팀원 동의 기록, 본인(신동훈) 동의, 이력 유지 결정 (2026-12-17) | ☑ | 
| 39 | 이후 커밋 작성자 이메일을 noreply 주소로 올림 (최종 커밋은 보안 담당 팀 대표가 noreply로 올리고, 이미 올라간 커밋은 이력 유지) | GitHub Settings > Emails, `git config user.email`, [캡처](images/security/40_github_email_private.png) | ☑ | 
| 40 | LLM 전송 내용(컨콜 텍스트 11개, facts 9개)에 PII가 포함되지 않음을 팀원 2인 이상 교차 확인 | `alt/data/transcripts/*.txt`, `llm_module.build_brief_facts` 코드 직접 열람 후 2인 확인 (2026-12-17), `test_transcript_files_have_no_pii` | ☑ | 
| 41 | 컨콜 파일에 인젝션 공격 줄(한 겹 태그, 겹친 태그, 여는 태그)을 넣어도 데이터 구역을 빠져나가지 못하고 응답 검증을 통과하지 못함 | `test_sec6_instructions_in_system_and_data_inside_one_delimiter_block`, `test_sec6_nested_delimiter_cannot_close_the_data_block`, `test_sec6_brief_with_markdown_link_or_image_falls_back` | ☑ | 
| 42 | 인젝션 문구가 든 CSV 업로드 시 숫자·브리프가 바뀌지 않고 원본 표에 글자 그대로 표시 (E2E-12, 로컬 `feat/security-final`) | 로컬 수동 실행, [브리프](images/security/44_e2e12_brief.png), [원본 표](images/security/44_e2e12_raw_table.png) | ☑ | 
| 43 | 업로드 한도 5MB, 오류 화면에 Traceback·경로·키 없음 (E2E-07, E2E-08, E2E-11, 로컬 `feat/security-final`) | 로컬 수동 실행, [E2E-07](images/security/45_e2e07_missing_column.png), [용량 초과](images/security/45_e2e08a_too_large.png), [빈 파일](images/security/45_e2e08b_empty.png), [엑셀](images/security/45_e2e08c_xlsx_as_csv.png), [브리프](images/security/45_e2e11_brief.png), [LLM 인증 실패 안내](images/security/45_e2e11_auth_error.png) | ☑ | 
| 44 | 팀 데이터 파일 오류 메시지(`{exc}`)도 마크다운 서식 없이 표시 | `test_sec7_exception_text_is_shown_without_markdown`, `alt/app.py` 예측·컨센서스·리포트 오류 표시부 `_md_plain` 적용 | ☑ | 

# 무결성 검증 (제출물 2)

| 번호 | 점검 내용 | 점검 근거 (테스트·명령) | 확인 | 
| ----- | ----- | ----- | ----- | 
| I-1 | 앱 전체 소스코드(진입점, 모듈, 프롬프트, `.env.example`)가 저장소에 있고 파이썬 파일이 문법 오류 없이 컴파일됨 | `test_int1_source_files_present_and_compile` | ☑ | 
| I-2 | `requirements.txt`에 앱이 import하는 외부 패키지가 모두 있고 모든 줄이 `==`로 버전 고정됨 | `test_int2_requirements_pinned_and_cover_imports` | ☑ | 
| I-3 | 저장소 최상위 `README.md`에 앱 소개, 실행 방법, 팀원 역할, 배포 URL이 있음 | `test_int3_root_readme_has_required_sections` | ☑ | 
| I-4 | Git 커밋 히스토리가 squash·재작성 없이 보존됨 (커밋 100개 이상, PR 병합 커밋 10개 이상, 작성자 4명 이상) | `test_int4_git_history_and_pr_merges_are_preserved`, `git log --merges --oneline` | ☑ | 
| I-5 | GitHub PR 이력(병합된 PR 목록과 리뷰 기록)이 그대로 남아 있음 | GitHub 저장소 Pull requests > Closed 29개 (모두 병합, 병합 없이 닫은 PR 0개, 2026-12-17), [PR 상세 캡처](images/integrity/I5_pr_detail.png) | ☑ | 
| I-6 | pytest 전체 통과 캡처가 `docs/`에 있음 | `test_int6_pytest_capture_in_docs`, `docs/images/security/36_pytest_all_pass.png` | ☑ | 
| I-7 | 통합 테스트 시나리오 E2E-01\~12 실행 기록 전 건(실행일, 실행 환경, 실제 결과, Pass/Fail, 조치)이 `docs/`에 있음 | `test_int7_e2e_results_cover_all_scenarios`, 아래 '통합 테스트 시나리오 실행 기록' 표 | ☑ | 
| I-8 | 교차 테스트 이슈(#30\~#36) 목록과 이슈별 조치 내용(또는 미조치 사유)이 `docs/`에 있음 | `test_int8_cross_test_issues_have_actions`, 아래 '교차 테스트 이슈와 조치 내역' 표 | ☑ | 
| I-9 | `docs/` 문서의 상대 링크와 캡처 이미지가 모두 실제 파일을 가리킴 | `test_int9_docs_links_resolve` | ☑ | 

## 교차 테스트 이슈와 조치 내역 (I-8)

| 이슈 | 제목 | 분류 | 조치 내용 | 상태 | 
| ----- | ----- | ----- | ----- | ----- | 
| [#30](https://github.com/qzxw77/ai_orchestration_team_project/issues/30) | 매출 추정 결과의 신뢰도 및 분석 한계 안내 보완 제안 | Suggestion | 상단 고정 요약 카드에 반영 수출 개월 수와 예상 범위(범위 폭 경고 포함)를 함께 표시하고, 가이던스 '판단 불가' 시 구체적 원인을 병기했으며, 사후 검증에서 과거 판정 적중률과 단순 기준('예상 수준' 고정) 적중 횟수 비교를 한 줄로 보이도록 보완함 | ☑ 조치 완료 | 
| [#31](https://github.com/qzxw77/ai_orchestration_team_project/issues/31) | 데이터 업로드 없이도 분석 결과를 확인할 수 있도록 개선 제안 | Suggestion | 시작 화면에 `samples/exports_normal.csv`를 바로 불러오는 '예시 데이터로 바로 분석하기' 버튼을 추가하고, 데이터 로드 후 CSV 교체·업로드 기능은 별도 `⑤ 데이터 업로드` 탭으로 분리해 결과 화면 집중도를 높임 | ☑ 조치 완료 | 
| [#32](https://github.com/qzxw77/ai_orchestration_team_project/issues/32) | 전문 용어 설명 및 핵심 분석 결과의 전달 방식 개선 제안 | Suggestion | 핵심 지표와 AI 요약 브리프를 상단 고정 요약 카드로 통합하고, 5개 분석 탭(`① 시장 기대 비교`\~`⑤ 데이터 업로드`) 구조로 개편함. 판정 표현을 일상어('예상보다 높음', '예상 수준', '예상보다 낮음')로 바꿔 표시하고 사이드바에 초보자용 용어 사전을 추가함 | ☑ 조치 완료 | 
| [#33](https://github.com/qzxw77/ai_orchestration_team_project/issues/33) | CSV 필수 열 누락 시 오류 메시지 개선 제안.md | Minor | #35와 같은 제안을 첨부 파일로 올린 중복 이슈다. 작성자가 닫고 #35로 다시 올렸다 | 중복으로 닫힘 (#35에서 처리) | 
| [#34](https://github.com/qzxw77/ai_orchestration_team_project/issues/34) | CSV 필수 열 누락 시 오류 메시지 개선 제안 | Minor | #35와 같은 제안의 중복 이슈다. 작성자가 닫고 #35로 다시 올렸다 | 중복으로 닫힘 (#35에서 처리) | 
| [#35](https://github.com/qzxw77/ai_orchestration_team_project/issues/35) | CSV 필수 열 누락 시 오류 메시지 개선 제안 | Minor | 필수 열 누락 오류 메시지에서 내부 변수명 대신 원본 CSV 기준 열 이름(`월 열(priodTitle, 기간 또는 년월)`, `지역 열(sggNm, 시군구 또는 지역)`, `수출금액 열(expUsdAmt 또는 수출금액)`)으로 안내하고, 올린 파일에서 읽은 열 이름을 함께 보여 주도록 개선함 | ☑ 조치 완료 | 
| [#36](https://github.com/qzxw77/ai_orchestration_team_project/issues/36) | 일부 그래프 전달 방식 개선 제안 | Minor | 예상 범위 막대는 범례 없이 값과 이름을 점 옆에 직접 적고 두 점이 가까우면 좌우로 나눠 겹침을 없앰. FQ1 기간 기준으로 추이 그래프 빈 구간을 축소하고 컨센서스 선이 마지막 자료일 이후 이어지지 않도록 정리했으며, 증권사 이름은 마우스 호버와 '주요 증권사 이름 표시' 체크박스(최고, 최저 2곳)로 보이게 함. 과거 검증 그래프는 조회 구간(최근 8개 분기, 전체 기간) 선택과 선 모양, 색 분리를 적용함 | ☑ 조치 완료 | 

## 통합 테스트 시나리오 실행 기록 (I-7)

기대 결과는 `docs/알트ALT_5장_통합테스트시나리오.md`를 따른다.

| ID | 실행일 | 실행 환경 | 실제 결과 | 판정 | 조치 | 
| ----- | ----- | ----- | ----- | ----- | ----- | 
| E2E-01 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | 제목, 투자 권유 아님 안내, 업로드 안내(파일당 5MB), 예시 파일 위치가 보이고 사이드바에는 안내만 있음 | Pass | 없음 | 
| E2E-02 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | `exports_normal.csv` 업로드 2.7초 만에 '953행 중 68행 반영'. 대상 분기 2026Q4\~2024Q1 12개. ① 120.6조 원, 범위 99.1\~142.2조, +15.3%, 반영 1개월, 이상치 정상, 가이던스 판단불가. 툴팁 '80 ÷ 2 × 3 = 120억 달러'. 원본 953행, 정제 68행 | Pass | 없음 | 
| E2E-03 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | 컨센서스 127.4조 원(11/18), 차이 -5.3%, 부합. 근거 줄, 범위 폭 35.7%p, 출처 줄 표시. 사후 검증 6/14 분기, 적중 3, 기준선 3 | Pass | 없음 | 
| E2E-04 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | 리포트 11건, 평균 130.2조 원, 최저\~최고 125.4\~147.1조(유안타 최고, 대신 최저), 알트 대비 -7.3%. 그래프와 표 표시. 5장 기대값(5건, 130.6조)과 건수가 다른 것은 `data/reports.csv`에 리포트가 추가됐기 때문이며 화면 동작은 시나리오대로임 | Pass | 5장 E2E-04 기대값 갱신 완료 | 
| E2E-05 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | 차트 기간 12 → '2025-11 \~ 2026-10, 실제 12개 월', 36 → '2024-01 \~ 2026-10, 실제 34개 월'. 청주시 제거 시 이천시만, 둘 다 제거 시 '지역 1개 이상' 안내, 복원 정상. 지표와 브리프는 바뀌지 않음 | Pass | 없음 | 
| E2E-06 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | 2026Q3 104.4조(컨센 98.2, 부합, 실적 104.6 범위 안), 2026Q1 41.5조(컨센 51.9, 하회 전망, 실적 52.6 범위 위), 2025Q2 25.6조(컨센 20.7, 상회 전망, 실적 22.2 범위 아래), 2024Q1 추정 불가·판정 불가 안내, 2026Q4로 돌아오면 같은 값. 2026Q3 리포트는 5장 기대(미등록)와 달리 12건 표시(리포트 추가 반영) | Pass | 5장 E2E-06 ③ 기대값 갱신 완료 | 
| E2E-07 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | '처리 실패' 상자, 원인 '필수 열 누락: export_usd (원자료 열: …)', 고치는 방법, 저장하지 않음 안내. Traceback 없음, 이전 결과 유지 | Pass | #35에서 조치 완료 (I-8 표) | 
| E2E-08 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | (a) 5MB 초과 파일은 업로더가 'File must be 5.0MB or smaller.'로 막고 이전 자료 유지 (b) 빈 파일 '빈 파일: 파일에 내용이 없습니다.' (c) xlsx를 csv로 바꾼 파일 '인코딩 오류' 안내. 모두 저장하지 않음, Traceback 없음 | Pass | (a)는 업로드 한도를 `.streamlit/config.toml`로 옮긴 뒤 Streamlit 기본 문구가 뜨므로 5장 기대 문구 갱신 완료 (업로드 한도 차단 또는 '용량 초과' 안내) | 
| E2E-09 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | (a) 헤더만 있는 파일: '새로 반영된 자료 없음', 이전에 저장된 자료 기준 안내, 반영 0행, ① 120.6조 유지 (b) cp949 파일: 953행 중 68행 반영, 새로 추가 0, 기존 갱신 68, ① 같은 값 | Pass | 없음 | 
| E2E-10 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | 파일 제거 시 업로드 안내만 보임. 다시 올리면 같은 값(120.6조, 127.4조). '최신 자료로 다시 예측' 후 값 같음. 예측 이력은 2026Q4, 2026-12-17 1행. 새로고침하면 E2E-01 화면, 다시 올리면 새로 추가 0, 기존 갱신 68 | Pass | 없음 | 
| E2E-11 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | mock 모드에서 \[MOCK\] 브리프 3줄과 설명 문구 표시. API 호출이 인증 오류로 끝난 로컬 실행(USE_MOCK=false)에서는 인증 실패 안내만 뜨고 Traceback이나 키 값은 화면에 없음 | Pass | 없음 | 
| E2E-12 | 2026-12-17 | 로컬 Linux, `feat/security-final` 44d9a2e, USE_MOCK=true, Playwright 자동 조작 | 지시문이 든 CSV 업로드 '953행 중 68행 반영', ① 값 같음. 브리프에 매수·매도 권유나 지시문 내용 없음. 원본 표에는 지시문이 글자 그대로 보임 | Pass | 없음 | 