## 4장 종합 시퀀스 플로우차트

사용자는 데이터 선택(예시 데이터 바로 분석 또는 CSV 업로드), 분기 선택, 상단 핵심 요약 확인, 5개 탭 탐색, 필요하면 데이터 교체 또는 브리프 다시 받기 순서로 앱을 쓴다. 화면은 상단 고정 영역(A 초기 진입 → B 상단 요약 카드) 뒤, 하단 5개 탭(① E 시장 기대 비교, ② F 증권사 리포트 종합, ③ C 생산 거점 수출 현황, ④ D 상세 데이터 표, ⑤ A 데이터 업로드)으로 그려지고, 한 구역이 실패해도 다음 구역은 계속 그려진다. 레이트 리밋, 타임아웃, 파싱 실패, 오입력은 모두 분기로 표현했다 (4.3).

### 4.1 표기

텍스트 시퀀스의 [UI], [백엔드], [LLM]은 계층, 'S:'는 session_state 읽기와 쓰기(4.4의 키 이름 그대로)다. '+-'는 갈림, '`-'는 마지막 갈림, '↓'는 다음 줄로 계속이다. 그림 4-1~4-4는 이 시퀀스의 갈림을 도형으로 옮긴 것이고 범례는 그림마다 위쪽에 있다 (마름모는 분기, 빨간 상자는 예외 경로의 끝, 파란 상자는 session_state나 정상 결과). 상자와 화살표의 이름은 코드의 함수 이름, 예외 이름, status 값을 그대로 쓴다.

### 4.2 전체 이용 흐름 (텍스트 시퀀스)

```text
[사용자] 앱 접속
→ [UI] 제목, 고지(DISCLAIMER) (긴 부제 없음)
→ [UI A] load_upload()
   +- S: upload_sample_requested == True (시작 화면 버튼 콜백)
   |     → [백엔드] read_uploaded_csv(samples/exports_normal.csv) → import_exports
   |     +- ValueError (예시 파일 없음 등)
   |     |     → st.error → _stop_with_sidebar() (사이드바 정적 정보를 그린 뒤 st.stop)
   |     `- 성공 → S: upload_key, upload_result, upload_display_name, upload_is_sample 저장 ↓
   +- S: upload_result 없음
   |     → 시작 카드: '예시 데이터로 바로 분석하기' 버튼(key upload_sample_main)
   |       + file_uploader(key upload_file) + 접이식 CSV 형식 안내 표
   |     → 사이드바: 어려운 용어 쉽게 보기 → 분석 대상 및 활용 데이터 → 자료 출처
   |     +- 입력 없음 → _stop_with_sidebar() (시작 대기)
   |     `- 파일 업로드 → [백엔드] read_uploaded_csv
   |          5MB 검사 → UTF-8(BOM), 안 되면 cp949 → 10만 행 검사
   |          +- ValueError (빈 파일 / 인코딩 오류 / CSV 형식 오류 / 용량 초과)
   |          |     → st.error 원인(메시지 전체 _md_plain) + 고치는 방법 → 저장 안 함 → _stop_with_sidebar()
   |          `- 성공 → import_exports: clean_exports → upsert_records → data/exports.csv
   |               +- ValueError (필수 열 누락 / 월 형식 오류 / 지역 형식 오류)
   |               |     → st.error(사용자용 열 이름 안내) → 저장 안 함 → _stop_with_sidebar()
   |               `- 성공 → S: upload_key, upload_result 저장 ↓
   `- S: upload_result 있음 → 기존 결과 재사용 ↓
→ [UI A] 분석에 쓴 행 0행이면 st.warning (저장 자료로 진행)

[사용자] 사이드바 최상단에서 대상 분기 선택
         (key forecast_quarter, 목록 list_target_quarters(예측 가능 분기 우선),
          기본 default_target_quarter, 한글 분기 표기)
→ [UI B] (업로드 key, 분기) == S: forecast_cache_key 이고
         '최신 자료로 다시 예측'을 누르지 않았나
   +- 예 → S: forecast_result 재사용 (LLM 0회, 파일 쓰기 없음) ↓
   `- 아니오 → [백엔드] run_forecast(분기)
        +- ValueError, FileNotFoundError → st.error 원인 + 확인할 곳
        |     → S: 캐시 비움 → result = None ↓
        → load_actuals, exports와 fx 읽기, aggregate_quarterly, estimate_revenue
        +- no_data → 안내 문장 (LLM 0회, 이력 저장 안 함) ↓
        +- insufficient_history → [LLM] extract_guidance 1회 → 안내 문장, 이력 저장 ↓
        `- ok → detect_anomaly → [LLM] extract_guidance(직전 분기 컨콜)
               → compare_guidance → [LLM] generate_brief_detail(facts)
               → data/forecasts.csv 1행 (같은 날 덮어씀)
        → S: forecast_cache_key, forecast_result 저장 ↓
→ [UI B] ok → [백엔드] run_consensus(오류 표시 없음, 캐시 재사용)
        → 상단 고정 요약 카드 ('SK하이닉스 YYYY년 N분기 분석 결과 한눈에 보기')
   +- ok 아님 → st.warning 안내 문장
   `- ok → 핵심 지표 4개 (알트 예상 매출, 예상 범위, 증권가 예상 대비(자료 없으면 '-'),
                         반영된 수출 'N / 3개월'과 반영 월, 설명형 보조 문구는 화살표 없음)
         + '분석 참고' 배너 (한 줄에 한 가지, 1개월 이하 또는 범위 폭 30% 초과 시 주의 강조)
         (문구는 3장 3.7 표 3-23)
         + AI 핵심 요약 브리프 + LLM 상태
           +- LLM 실패, retryable → st.warning 안내 + 'AI 브리프 다시 받기'(key forecast_llm_retry)
           |     [사용자] 클릭 → S: forecast_cache_key = None → st.rerun
           +- LLM 실패, 설정 문제 → st.warning 안내만
           `- 성공 → 브리프 (실제 호출이면 모델과 토큰 캡션, mock이면 [MOCK] 캡션)
         + 최근 월 수출 급등락 여부 + 회사 전망 비교 (판단 불가 시 구체 사유 괄호 표시)
→ [UI 사이드바 하단] _render_sidebar_info(): 어려운 용어 쉽게 보기(접이식) → 분석 대상 및 활용 데이터(현재 자료 1줄) → 자료 출처

[LLM] extract_guidance, generate_brief_detail 안
      (_request_parsed → _call_llm → _call_real)
   +- USE_MOCK → mock 응답 (규칙 기반, 비용 0원)
   +- 키 없음 → no_key (요청을 보내지 않음)
   +- RateLimit, Timeout, 5xx → 1초, 2초 기다리며 최대 3번
   |     (retry-after는 0 이상 유한 숫자만 최대 10초, 음수와 NaN은 지수 백오프) → 그래도 실패
   |     → rate_limit, timeout, server_error
   +- 인증, 권한, 모델명, 요청 형식, 연결 끊김 → 다시 시도하지 않음
   |     → auth, model_not_found, bad_request, connection
   `- 응답 받음 → JSON 해석 (코드 펜스 제거, 첫 '{'부터 마지막 '}'까지)
        +- 형식이 틀림 (가이던스 6키 / 브리프 3~5항목)
        |     → 1번 다시 요청 → 또 틀리면 parse_error
        +- 브리프 숫자가 facts 밖, 또는 '매수', '매도', 표시 마크업 → validation_failed
        `- 통과
   → 실패면 가이던스는 parse_error (화면 '판단 불가 (추출 실패)'),
     브리프는 BRIEF_TEMPLATES로 대체

[UI 하단 5개 탭] st.tabs([① 시장 기대 비교, ② 증권사 리포트 종합, ③ 생산 거점 수출 현황, ④ 상세 데이터 표, ⑤ 데이터 업로드])

[탭 1 / UI E] render_consensus(result)   제목을 먼저 그린 뒤 자료를 읽음
   +- result 없음 → st.info
   → [백엔드] run_consensus(forecast, as_of, actuals)
              _read_consensus → select_consensus → compare_consensus → compare_actual
   +- FileNotFoundError → st.warning / ValueError → st.error
   +- no_forecast → st.info / no_consensus → st.info + 과거 검증 그래프와 표
   `- ok → 지표 4개 + 판정 근거(중복 신뢰도 생략, timepoint_note, 실적 비교 유지)
          + 이중 트랙 범위 막대(트랙 레일 + 직접 라벨, 범례 없음)
          → consensus_window → run_reports(오류 표시 없음)
          → timeline_chart_meta(표시 기간, X축 범위, 라벨 대상)
          → X축 축소, 호버 중심 추이 그래프 (체크박스 key consensus_show_labels, 기본 해제)
          → 과거 성적과 단순 기준선 강조 배너 + 구간 라디오(key consensus_track_period)
            + 구간 전환 과거 검증 그래프(확대 없음) + 검증 표(서프라이즈 열 제외) + 일별 기록 표

[탭 2 / UI F] render_reports(result)   session_state를 쓰지 않음
   +- result 없음 → st.info
   → [백엔드] run_reports(분기, as_of, forecast_result)
   +- FileNotFoundError → st.warning / ValueError → st.error / no_reports → st.info
   `- ok → 매출 지표 4개, 수출 기준 지표 4개, 핵심 정리, 통일 팔레트 비교 차트,
          표 ('유의 사항', '확인' 열)

[탭 3 / UI C] render_exports(upload)
   → 반영 지표 4개 (올린 행, 분석에 쓴 행, 새로 추가된 행, 기존 행 갱신)
   → 본문 상단 2열 필터: 기간(S: exports_months / 백업 exports_months_saved),
                         지역(S: exports_regions / 백업 exports_regions_saved)
   → 통일 팔레트 월별 수출 차트 (자료 없음과 지역 미선택 → st.info)

[탭 4 / UI D] render_details(upload, result)
   → 하위 탭 4개: 분석에 쓴 수출 자료, 분기별 집계, 예측 기록, 올린 원본 CSV
   +- result 없음 → 분기별 집계와 예측 기록은 안내만

[탭 5 / UI A] render_upload_tab(upload)
   → 소제목 '분석할 수출 자료 바꾸기', 현재 자료 안내(파일 이름, 전체 행 중 분석에 쓴 행)
     + '예시 데이터로 바로 분석하기' 버튼(key upload_sample_tab)
     + 넓은 file_uploader(key upload_file_tab) + CSV 형식 안내 표
   +- 업로더 파일 key가 upload_last_tab_key 또는 upload_key와 같음 → 다시 처리하지 않음
   +- 업로더를 비움 → S: upload_last_tab_key = None
   +- 새 파일 또는 예시 버튼으로 교체 (탭 안에서 바로 처리)
        → [백엔드] read_uploaded_csv → import_exports
        +- ValueError (교체 파일, 예시 데이터 모두) → 탭 내부에만 st.error 표시
        |     (저장 안 함, 기존 upload_result 유지. 실패한 key는 기록하지 않아
        |      파일이 업로더에 남아 있는 동안 Rerun마다 같은 오류를 다시 보여 줌)
        `- 성공 → S: upload_key, upload_result, upload_last_tab_key(지금 탭 업로더 파일 key) 갱신
              → st.rerun() (상단 요약과 ①~④ 탭을 새 자료로 다시 그림)
```

![그림 4-1. 업로드와 매출 예측 흐름 (구역 A, B)](./images/ch4_fig4-1_upload_forecast.png)

**그림 4-1. 업로드와 매출 예측 흐름 (구역 A, B)**

초기 화면의 오류는 파일을 저장하지 않고 그 자리에서 멈추고, ⑤ 데이터 업로드 탭의 교체 오류는 파일을 저장하지 않은 채 기존 유효 분석을 유지하며 탭 안에 오류를 알린다. 같은 파일과 같은 분기는 session_state에 남은 결과를 다시 쓰므로 정제와 LLM 호출이 반복되지 않는다.

![그림 4-2. LLM 호출 방어 흐름 (재시도, 형식 재요청, 검증, 대체)](./images/ch4_fig4-2_llm_defense.png)

**그림 4-2. LLM 호출 방어 흐름 (재시도, 형식 재요청, 검증, 대체)**

잠깐의 장애(요청 몰림, 시간 초과, 서버 오류)는 최대 3번 다시 시도하고, 형식이 틀린 응답은 1번만 다시 요청한다. 그래도 실패하면 예외 대신 상태 코드로 돌려주고, 상단 요약 카드의 브리프 영역은 다시 시도할 만한 실패에만 'AI 브리프 다시 받기' 버튼을 보인다.

![그림 4-3. 시장 기대 비교와 리포트 종합 흐름 (구역 E, F)](./images/ch4_fig4-3_consensus_reports.png)

**그림 4-3. 시장 기대 비교와 리포트 종합 흐름 (구역 E, F)**

두 구역은 같은 모양이다. 파일이 없거나 형식이 틀리면 그 탭 안에서만 경고나 오류를 보이고, 서로의 자료는 오류 표시 없이 읽어 빠진 부분만 비운 채 계속 그린다.

![그림 4-4. 리포트 수기 정리부터 화면까지](./images/ch4_fig4-4_report_workflow.png)

**그림 4-4. 리포트 수기 정리부터 화면까지**

원문과 숫자가 다르면 정리한 팀원이 행을 고치고, 커밋 전 검사(종료 코드 1)에 걸리면 고쳐서 다시 검사한다. 원문 대조 전 행도 커밋할 수 있지만 화면에는 '확인 전'으로 남는다.

### 4.3 예외 경로 총 정리

4.2 시퀀스와 그림 4-1~4-4에 나오는 갈림을 화면 구역 순서대로 모은 표다.

| 예외 유형 | 해당 번호 | 처리 | 그림 |
| --- | --- | --- | --- |
| 오입력 | 3, 4, 5 (업로드 파일) / 7 (예측용 data 파일) / 19, 20, 25, 26 (증권가 예상, 리포트 파일) / 33 (커밋 전 검사) / 46~49 (그림 밖: 리포트 검사 경고, 변환 도구) | 저장하지 않고 초기 화면에서는 멈추거나(교체 탭에서는 기존 결과 유지), 해당 탭에만 오류를 보이고 다른 탭은 계속 그린다 | 4-1, 4-3, 4-4 |
| 레이트 리밋 | 11 | 1초, 2초 기다리며 최대 3번 시도 → rate_limit → 상단 브리프 안내와 'AI 브리프 다시 받기' 버튼 | 4-2 |
| 타임아웃 | 12 | 요청당 20초, 최대 3번 시도 → timeout → 상단 브리프 안내와 'AI 브리프 다시 받기' 버튼 | 4-2 |
| 파싱 실패 | 16 (형식 오류), 17 (내용 검증 실패), 37 (허용값 밖 값, 그림 밖) | 형식이 틀리면 1번 다시 요청, 그래도 틀리면 parse_error → 회사 전망 비교는 '판단 불가 (추출 실패)', 브리프는 문장 틀로 대체 | 4-2 |

| 번호 | 상황 | 확인하는 곳 (함수와 결과) | 화면 처리와 남는 상태 |
| --- | --- | --- | --- |
| **업로드 구역 / 시작 화면 및 ⑤ 데이터 업로드 탭 (그림 4-1)** |  |  |  |
| 1 | 아직 데이터를 선택하지 않음 | upload_result 없음 | 시작 카드('예시 데이터로 바로 분석하기' 버튼 + CSV 업로더 + 접이식 형식 안내 표), st.stop |
| 2 | 같은 파일을 다시 올림 (이름과 크기가 같음) | (이름, 크기)를 upload_key와 비교 | 다시 정제하지 않고 보관된 upload_result를 그대로 씀 |
| 3 | 파일을 읽을 수 없음: 빈 파일(0바이트), 다른 형식(UTF-16, 확장자만 바꾼 xlsx), CSV 구조 깨짐, 용량 초과(5MB 또는 10만 행), 예시 파일 누락 | read_uploaded_csv / `_load_sample_csv`: ValueError ('빈 파일:', '인코딩 오류:', 'CSV 형식 오류:', '용량 초과:', '예시 파일 없음:') | st.error 개조식 원인과 고치는 방법. 저장하지 않음. 초기 화면에서는 `_stop_with_sidebar()`, ⑤ 탭 교체 시에는 탭 내부에만 오류 표시하고 기존 upload_result 유지 (⑤ 탭의 예시 데이터 실패도 같음) |
| 4 | 읽었지만 정제할 수 없음: 필수 열(월, 지역, 수출금액) 누락, 월이나 지역 값을 하나도 읽지 못함 | import_exports 안의 clean_exports: ValueError ('필수 열 누락:', '월 형식 오류:', '지역 형식 오류:') | st.error 사용자용 CSV 열 이름(`수출금액 열(expUsdAmt 또는 수출금액)` 등)과 값 예시 안내(메시지 전체 `_md_plain` 적용). 저장하지 않음 |
| 5 | 정제는 됐지만 분석에 쓴 행이 0행 (이천, 청주 HS 854232 행 없음) | import_exports: 반영 0행 | st.warning '새로 반영된 자료 없음', 이미 저장된 자료로 계속 진행, exports.csv는 그대로 |
| **상단 요약 카드 / Must ① 매출 예측 (그림 4-1)** |  |  |  |
| 6 | 같은 파일, 같은 분기이고 '최신 자료로 다시 예측'을 누르지 않음 | (업로드 key, 분기)를 forecast_cache_key와 비교 | 보관된 forecast_result를 그대로 씀 (LLM 0회, 파일 쓰기 없음) |
| 7 | 예측에 필요한 data 파일 문제: actuals.csv 없음, 형식 오류, 분기 중복, 인코딩 오류, 컨콜 파일 인코딩 오류 | run_forecast: FileNotFoundError, ValueError | st.error 원인과 확인할 곳 (PC 경로 원문 숨김). 보관 결과를 비우고 result는 None, ①, ②, ④ 탭 예측 영역은 안내만 표시 (18, 24, 35번) |
| 8 | 수출이나 환율 자료가 없음 (예측 가능 분기가 0개라 폴백 목록으로 진입한 경우) | estimate_revenue: no_data | st.warning 안내 문장과 fx.csv 확인 캡션. LLM 0회, 이력 저장 안 함 |
| 9 | 기준 분기가 4개보다 적음 (폴백 목록으로 진입한 경우) | estimate_revenue: insufficient_history | st.warning 안내 문장. LLM 1회(회사 전망 추출만), 이력 저장 |
| **LLM 호출 (그림 4-2): 10~17번은 모두 회사 전망 비교를 '판단 불가 (구체 사유)'로, 브리프를 문장 틀로 바꾸고 매출 숫자는 그대로 둔다** |  |  |  |
| 10 | API 키가 없음 | _call_real: no_key (요청을 보내지 않음) | st.warning '관리자에게 알림' 안내만 (설정 이름은 로그에만, 다시 받기 버튼 없음) |
| 11 | 요청이 몰림 (429, 레이트 리밋) | RateLimit → 1초, 2초 기다리며 최대 3번 시도 (retry-after는 0 이상 유한 숫자만 최대 10초, 음수와 NaN은 지수 백오프) → rate_limit | 상단 요약 카드 브리프 아래 st.warning 안내와 'AI 브리프 다시 받기' 버튼 |
| 12 | 응답이 늦음 (요청당 20초 초과, 타임아웃) | Timeout → 최대 3번 시도 → timeout | 11번과 같음 |
| 13 | 서버 오류 (5xx) | 5xx → 최대 3번 시도 → server_error | 11번과 같음 |
| 14 | 네트워크 연결 끊김 | 다시 시도하지 않음 → connection | st.warning 인터넷 확인 안내와 다시 받기 버튼 |
| 15 | 키 오류, 권한 없음, 모델 이름 오류, 요청 형식 오류 | 다시 시도하지 않음 → auth, model_not_found, bad_request | st.warning 설정 확인 안내만 (다시 받기 버튼 없음) |
| 16 | 응답 형식이 틀림: JSON이 아님, 키 누락, 항목 수가 틀림 (가이던스 6키, 브리프 3~5항목) | 1번 다시 요청 → 또 틀리면 parse_error | st.warning 안내와 다시 받기 버튼 |
| 17 | 브리프 숫자가 facts 밖이거나 '매수', '매도', 마크업 포함 | validation_failed | 16번과 같음 |
| **탭 1 / 시장 기대 비교 구역 (그림 4-3)** |  |  |  |
| 18 | 매출 예측 결과가 없음 (7번 뒤) | result None | st.info '매출 예측 결과 없음 → 증권가 예상과 비교 불가' |
| 19 | consensus.csv가 없음 | run_consensus: FileNotFoundError | 탭 1만 st.warning '증권가 예상 평균 자료(data/consensus.csv) 없음'. 다른 탭은 계속 |
| 20 | consensus.csv 형식 오류: 허용되지 않은 열, 중복, 인코딩, 2인 확인 위반 | run_consensus: ValueError | 탭 1만 제목 아래에 st.error '증권가 예상 평균 자료 읽기 실패'와 원인, 확인할 곳. 다른 탭은 계속 |
| 21 | 이 분기의 알트 예상 매출이 없음 (8, 9번) | no_forecast | st.info '이 분기 매출 예상 없음 → 판정 불가' |
| 22 | 그 분기 증권가 예상 평균이 없음 (기준일 뒤 값만 있는 경우 포함) | no_consensus | st.info 안내, 과거 검증 그래프와 표는 그대로 보임 |
| 23 | 리포트 파일이 없거나 깨짐 | run_reports를 오류 표시 없이 읽음 | 개별 증권사 점만 빠지고 탭 1은 그대로 그림 |
| **탭 2 / 증권사 리포트 종합 구역 (그림 4-3)** |  |  |  |
| 24 | 매출 예측 결과가 없음 (7번 뒤) | result None | st.info '매출 예측 결과 없음 → 리포트 비교 불가' |
| 25 | reports.csv가 없음 | run_reports: FileNotFoundError | 탭 2만 st.warning '리포트 자료(data/reports.csv) 없음' |
| 26 | reports.csv 형식 오류: 인코딩, 필수 열, 허용되지 않은 열, 숫자, 날짜, URL, 50자, 줄바꿈, 2인 확인, 중복 | load_reports가 오류를 모아 ValueError, 파일 전체를 읽지 않음 | 탭 2만 st.error '리포트 자료 읽기 실패'와 원인, 확인할 곳. 탭 1은 증권사 점 없이 그대로 |
| 27 | 선택한 분기의 리포트가 없음 | no_reports | st.info '(분기) 리포트 자료 미등록'과 집계 범위 |
| 28 | 실적 발표 뒤에 발간된 리포트 | 발간일 상한 (발표된 분기는 발표 전날까지만) | 집계에서 빼고 뺀 건수를 캡션에 표시 '(발표 뒤 발간 N건 제외)' |
| 29 | 숫자가 점검 기준 밖: 직전 분기 실적의 0.5~2배 밖, 발간일 증권가 예상 ±20% 밖, 증권사 중앙값 ±15% 밖(3건 이상) | 경고만 하고 집계에는 포함 | 표의 '유의 사항' 열, 핵심 정리에 '다른 증권사와 차이가 큰 예상 N건' |
| 30 | 원문 대조 전 행 (checked_by가 '확인필요') | 읽되 표시만 다르게 함 | 표의 '확인' 열에 '확인 전', 핵심 정리에 건수 |
| 31 | 증권가 예상 파일이 없거나 깨짐 | run_consensus를 오류 표시 없이 읽음 | 발간일 증권가 예상 비교만 빠지고 탭 2는 그대로 그림 |
| **리포트 수기 정리, 앱 밖 (그림 4-4)** |  |  |  |
| 32 | 정리한 숫자가 원문과 다름 | 다른 팀원의 원문 대조 (근거 표로 숫자, 단위, 분기 확인) | 정리 담당이 행을 고치고 다시 대조 |
| 33 | 커밋 전 검사 실패: 금지 열, 50자, URL, 2인 확인, 중복 등 | --check-reports 종료 코드 1 | 커밋을 막음. 고쳐서 다시 검사하고 통과(종료 코드 0)해야 커밋, PR |
| **탭 3 / 생산 거점 수출 현황, 탭 4 / 상세 데이터 표 (4.2)** |  |  |  |
| 34 | 차트에 그릴 자료가 없거나 지역을 하나도 고르지 않음 | render_exports | st.info 안내 |
| 35 | 매출 예측 결과가 없음 (7번 뒤) | result None | st.info 안내, 예측에 딸린 하위 탭(분기별 집계, 예측 기록)은 안내만 |

#### 그림에서 확인할 수 없는 예외

| 번호 | 상황 | 확인하는 곳 (함수와 결과) | 화면 처리와 남는 상태 |
| --- | --- | --- | --- |
| **LLM 호출 (그림 4-2에 없음)** |  |  |  |
| 36 | 그 밖의 LLM 오류 (패키지 없음 등) | unknown | st.warning 안내와 'AI 브리프 다시 받기' 버튼 |
| 37 | 응답 값이 허용값 밖 (가격 '폭등', 출하 250% 같은 값) | 그 키만 기본값(NA, None)으로 바꿈 | 회사 전망 비교가 '판단 불가 (구체 사유)'가 될 수 있음 |
| 38 | 컨콜 파일이 없거나 텍스트가 비어 있음 | empty_input (LLM을 부르지 않음) | 회사 전망 비교는 '판단 불가 (직전 분기 실적발표 자료 없음)', LLM은 브리프 1회만 |
| **상단 요약 카드 및 탭 1 (그림 4-3에 없음)** |  |  |  |
| 39 | 반영된 수출이 1개월 이하이거나 예상 범위 폭이 30%를 넘음 | `_reliability_banner_info` (기준값은 backend가 다시 내보낸 `WIDE_BAND_PCTP`) | 상단 요약 카드의 '분석 참고 (주의)' 경고 배너로 강조, 사실은 한 줄에 하나씩 (탭 1에는 다시 표시하지 않음) |
| 40 | 직전 분기 실적 발표일이 actuals.csv에 없음 | consensus_window: 그래프 시작을 분기 첫날로 잡음 | 캡션 안내 |
| 41 | 예측 실행일이 직전 분기 발표 전 | consensus_window: 그래프를 그리지 않음 | 캡션 안내 |
| 42 | 증권가 예상 자료가 예측 실행일 전에 끝남 | X축을 실제 데이터 마지막 날(+1일 여백)로 축소(`clip=True`) | 빈 오른쪽 구간을 줄이고 자료 마지막 날 캡션 안내 |
| 43 | 반영된 수출 개월 수가 날짜 기준 시점보다 적음 | timepoint_note | 탭 1에 '주의: 예측 실행일 기준으로는 수출 N개월 반영 시점인데 M개월만 반영됨 → 수출 CSV 갱신 확인' 표시 |
| 44 | consensus.csv 내용이 바뀜 | 내용 해시가 달라 다시 검증해 읽음 | 다음 Rerun에 반영 (모듈 캐시 갱신) |
| 45 | 리포트가 그래프 기간 밖에 발간됨 | 그래프에서 빼고 리포트 표에만 둠 | '(이전 발간 N건은 ② 표에서 확인)' |
| **Must ③ 리포트 커밋 전 검사 (그림 4-4에 없음)** |  |  |  |
| 46 | 같은 증권사를 다른 표기로 적음 | --check-reports 경고 | '증권사 이름 표기가 다름: ... → 하나로 통일' |
| 47 | 발간일이 오늘보다 뒤 | --check-reports 경고 (발간일 상한으로 집계에서 빠짐) | '발간일 ...이 오늘 뒤' |
| **컨센서스 변환 도구 (convert_fnguide.py, 앱 밖)** |  |  |  |
| 48 | FnGuide 엑셀 형식이 다름 | load_fnguide_excel: 'FnGuide 엑셀 형식 오류:' | 변환을 멈추고 메시지 출력 (앱 화면과 무관), consensus.csv는 그대로 |
| 49 | 새 분기 실적이 actuals.csv에 없음 | map_consensus_quarters: 'actuals.csv 갱신 필요:' | 변환을 멈춤. actuals.csv를 먼저 갱신하고 다시 변환 |

### 4.4 session_state와 파일 상태

Streamlit은 Rerun마다 변수를 새로 만들기 때문에, Rerun 사이에 유지해야 하는 값만 session_state에 남긴다.

| 키 | 담는 값 | 쓰는 때와 비우는 때 | 읽는 구역 | 두는 이유 |
| --- | --- | --- | --- | --- |
| upload_key | (파일 이름, 크기) 또는 None | 새 파일 또는 예시 데이터 처리가 성공한 뒤 씀 | 업로드 (구역 A) | 위젯 조작마다 같은 CSV를 다시 정제하고 저장하지 않으려고 |
| upload_result | 업로드 결과 dict (key, raw, imported) 또는 None | 위와 같음 | 상단 요약 카드(B), 수출 현황(C), 상세 표(D), 업로드 탭(A) | 업로드 결과를 Rerun 사이에 유지 |
| upload_display_name | 화면 표시용 파일명 문자열 또는 None | 파일/예시 데이터 로드 시 씀 | 사이드바 현재 자료 표시, 업로드 탭(A) | 예시 데이터와 사용자 파일의 표시 이름 유지 |
| upload_is_sample | bool (예시 데이터 여부) | 파일/예시 데이터 로드 시 씀 | 사이드바, 업로드 탭(A) | 예시 데이터 사용 상태 구분 |
| upload_sample_requested | bool | 시작 화면 '예시 데이터로 바로 분석하기' 클릭 콜백에서 True, 다음 실행 시작에서 로드한 직후 False | 업로드 (구역 A) | 시작 화면 버튼 클릭 시 렌더링 전에 예시 CSV 로드 (⑤ 탭 버튼은 탭 안에서 바로 처리) |
| upload_last_tab_key | (파일 이름, 크기) 또는 None | ⑤ 탭에서 교체가 성공하면 그때 탭 업로더에 있는 파일 key를 기록 (실패한 파일은 기록하지 않음), 업로더를 비우면 None | 업로드 탭 (구역 A) | 탭 업로더에 이전 파일이 남아 있어도 예시 데이터 전환이 덮어쓰이지 않게 |
| forecast_cache_key | ((파일 이름, 크기), 분기) 또는 None | run_forecast 뒤 씀. 예측 오류(7번)나 'AI 브리프 다시 받기'면 None | 상단 요약 카드 (구역 B) | run_forecast(LLM 요청, 이력 저장) 반복 호출 방지 |
| forecast_result | run_forecast 결과 dict 또는 None | 위와 같음 (오류면 None) | 구역 B가 읽어 탭 1, 2, 4에 넘김 | 마지막 1건만 보관 |
| exports_months | 정수 6~36 (기본 25) | 기간 슬라이더가 씀 (위젯 key와 같음) | 수출 현황 (구역 C) | 차트 기간 유지 |
| exports_months_saved | 정수 6~36 (기본 25) | 슬라이더 변경 시 백업 | 수출 현황 (구역 C) | 예상하지 못한 예외로 실행이 중간에 멈춰 ③ 탭 위젯이 그려지지 않은 뒤에도 기간 값 복원 (교체 실패는 st.stop이 없지만 안전장치로 유지) |
| exports_regions | 지역 이름 목록 | 지역 선택 위젯이 씀, 선택지에 없는 값은 정리 | 수출 현황 (구역 C) | 차트 지역 유지 |
| exports_regions_saved | 지역 이름 목록 | 지역 선택 변경 시 백업 | 수출 현황 (구역 C) | 같은 경우에 지역 선택 복원 (위와 같음) |

- 코드가 값을 직접 쓰지 않는 위젯 key: `upload_file`(시작 화면 업로더), `upload_file_tab`(⑤ 탭 업로더), `upload_sample_main`, `upload_sample_tab`(예시 데이터 버튼), `forecast_quarter`(대상 분기), `forecast_refresh`('최신 자료로 다시 예측'), `forecast_llm_retry`('AI 브리프 다시 받기'), `consensus_show_labels`('주요 증권사 이름 표시' 체크박스, 기본 해제), `consensus_track_period`(과거 검증 조회 구간 라디오).
- 탭 2(리포트 종합)와 탭 1의 데이터 읽기(`run_consensus`)는 부작용 없는 읽기라 Rerun마다 다시 계산해도 되고, CSV를 고치면 다음 Rerun에 바로 반영된다.
- API 키, 컨콜 원문, 리포트 원문, 개인 정보는 session_state에 넣지 않는다 (API 키는 환경 변수로만 읽음).

#### 세션 밖에 남는 상태

| 위치 | 쓰는 곳 | 함께 보는 범위 | 바뀌는 때 |
| --- | --- | --- | --- |
| data/exports.csv | 업로드 구역 (import_exports) | 같은 서버의 모든 세션 | 업로드와 예시 실행 때마다 (ym, region, hs_code) 기준으로 갱신, 새로고침해도 남음 |
| data/forecasts.csv | 매출 예측 구역 (run_forecast) | 모든 세션 | (분기, 실행일) 기준, 같은 날 다시 실행하면 덮어씀 |
| data/consensus.csv | 읽기만 (convert_fnguide.py로 만든 파일) | 모든 세션 | 내용이 바뀌면 다시 검증해 읽고, 같으면 읽은 결과를 재사용 |
| data/reports.csv | 읽기만 (알트 팀이 정리해 커밋, PR로 반영) | 모든 세션 | Rerun마다 다시 읽음 |
| data/actuals.csv, fx.csv, transcripts/ | 읽기만 | 모든 세션 | 고친 뒤 '최신 자료로 다시 예측'을 눌러야 반영 |

### 4.5 Rerun 규칙과 알고 남긴 한계

| 사용자 조작 | 다시 실행되는 것 | 그대로 쓰는 것 | LLM 요청 | 파일 쓰기 |
| --- | --- | --- | --- | --- |
| 시작 화면 예시 데이터 버튼 / 첫 CSV 업로드 | 정제와 저장, 상단 요약(예측), 탭 1~5 전체 | 없음 | 2회 | exports.csv, forecasts.csv |
| ⑤ 데이터 업로드 탭에서 새 CSV 또는 예시 데이터로 교체 (성공) | 정제와 저장 → `st.rerun()` → 상단 요약과 탭 1~5 전체 | 차트 기간과 지역 백업 | 2회 | exports.csv, forecasts.csv |
| ⑤ 데이터 업로드 탭에서 잘못된 CSV 교체 (실패) | 탭 5 내부 오류 안내만 표시 | 기존 업로드와 예측 결과, 차트 필터 | 0회 | 없음 |
| 탭 1 체크박스와 구간 라디오, 탭 3 기간과 지역 필터 | 스크립트 전체, 탭 1, 2 읽기, 차트 다시 그림 | 업로드 결과, 예측 결과 | 0회 | 없음 |
| 메인 5개 탭 전환 / 탭 4 하위 탭 전환 | 다시 실행하지 않음 (화면 안에서만 바뀜) | 모두 | 0회 | 없음 |
| 대상 분기 변경, 앞서 본 분기로 되돌림 | run_forecast, 탭 1, 2 (보관은 마지막 1건뿐이라 되돌려도 다시 실행) | 업로드 결과 | 2회 | forecasts.csv |
| '최신 자료로 다시 예측', 'AI 브리프 다시 받기' | run_forecast 전체 (회사 전망 추출 포함) | 업로드 결과 | 2회 | forecasts.csv 덮어씀 |
| 같은 파일 다시 올림 | 정제 생략, 보관 결과 사용 | 모두 | 0회 | 없음 |
| 브라우저 새로고침, 새 탭 | 새 세션이라 session_state가 비고 시작 화면부터 다시 | 파일(exports.csv 등)은 남음 | 다시 시작 시 2회 | 다시 시작 시 갱신 |
| consensus.csv, reports.csv 수정 | 다음 Rerun에 탭 1, 2 반영 | 예측 결과 | 0회 | 없음 |
| actuals.csv, fx.csv 수정 | 바로 반영 안 됨 → '최신 자료로 다시 예측'을 눌러야 반영 | 예측 결과 | 누르면 2회 | 누르면 forecasts.csv 덮어씀 |

#### 알고 남긴 한계 (기존 동작이라 바꾸지 않고 기록한다)

- data/exports.csv와 forecasts.csv는 세션이 아니라 서버 파일이라, 같은 앱에 접속한 다른 사용자가 올린 자료가 내 예측에 쓰일 수 있다 (세션마다 나누려면 세션별 data 폴더가 필요).
- 업로드 key가 (파일 이름, 크기)라서 내용만 다르고 이름과 크기가 같은 파일은 다시 정제하지 않는다.
- 'AI 브리프 다시 받기'는 브리프만이 아니라 run_forecast 전체를 다시 부른다 (가이던스 1회 추가, forecasts.csv 덮어씀).