# 13주차 과제 제출 안내 (1조 알트 ALT)

13주차 과제(LLM 결합 통합 앱의 중간 구동 증빙)의 제출물이 어디 있는지 정리한 문서입니다.

- 과정 기록은 `ai_log/` 폴더에 있습니다.
- 나머지 제출물은 모두 `week13/` 폴더에 있습니다.

## 제출 체크리스트와 위치 (강의 4장 제출 체크리스트 기준)

| 번호 | 제출 항목 | 위치 |
|---|---|---|
| 1 | `USE_MOCK=false` 실제 API 구동 라이브 링크 | https://ai-orchestraion-alt.streamlit.app/ |
| 2 | 실패 방어 시연 1건 이상 | https://ai-orchestraion-alt.streamlit.app/ |
| 3 | 보안 감사 체크리스트 9항목 + 히스토리 검사 캡처 | `week13/` |
| 4 | 과정 기록 (프롬프트 이력, 오류 해결, 커밋 로그) | `ai_log/` |
| 5 | 토큰 사용 리포트 (한 단락) | `week13/` |
| 6 | 팀 GitHub 저장소 링크 (커밋 히스토리 포함) | https://github.com/qzxw77/ai_orchestration_team_project |

## week13 폴더

| 파일 | 내용 |
|---|---|
| `security_checklist_week13.md` | 13주차 보안 감사 체크리스트 9항목. 항목마다 확인 방법, 결과, 근거 캡처를 적었습니다 |
| `git status check env.png` | 1번 항목 근거: `.env`가 `.gitignore`에 등록되어 있고 `git status`에 나타나지 않음 |
| `git log check env.png` | 2번 항목 근거: 모든 브랜치에서 `.env` 계열 파일이 커밋된 적 없음 |
| `git log 추가 검증.png` | 2번 항목 근거: 팀 저장소 확인(`git remote -v`), 최상위 `.env` 이력, 키 문자열(`sk-ant`) 이력 검사 |
| `check hardcoding.png` | 3번 항목 근거: 코드 전체에서 실제 API 키 모양의 문자열 0건 |
| `env example.png` | 4번 항목 근거: 팀 저장소에 값이 빈 `.env.example` 공유 |
| `token_usage_report_week13.md` | 토큰 사용 리포트. 예측 1회 실행 비용, 한도 10달러 가정 시 모델별 실행 가능 횟수, 남은 한도에 대한 팀의 판단 |
| 라이브 링크 | 업로드부터 인사이트 표시까지 실제 API로 구동하는 장면과 실패 방어 시연 |

## ai_log 폴더 (과정 기록)

- 팀원별 과정 기록: mock에서 실제 API로 바꾸는 과정의 프롬프트 이력, 발생한 오류와 해결 내역, 관련 커밋 로그 (예: `shindonghoon_week13_llm_swap.md`)

## 로컬에서 다시 확인하는 방법

`alt_backend_week11/` 폴더에서 가상환경을 켠 뒤 실행합니다. 자세한 방법은 보안 체크리스트 9번에 있습니다.
- Streamlit 앱을 실제 API로 실행: `.env`에서 `USE_MOCK=false`로 바꾸고 `streamlit run app.py`를 다시 시작합니다. 가이던스까지 확인하려면 예측 대상 분기로 2026Q4를 고릅니다 (`data/transcripts/2026Q3.txt`를 읽음).
