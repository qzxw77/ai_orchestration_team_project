# 15주차 AI 통제 기록: 최종 설계문서 기반 백엔드 버그 수정 및 리팩토링

## [2026-12-09] 설계문서(1~5장) 대조 분석, 버그 수정 및 리팩토링 (담당: 강민규)

- 사용 도구: Claude, Gemini (코드 분석, 수정, 회귀 테스트 작성)
- 대상 파일: `app.py`, `backend.py`, `hynix_nowcast/` 전체, `prompts/`, `README.md`, `tests/test_regression.py`, `docs/`(2·3·5장)
- 관련 커밋: Commit 1 ~ Commit 7 (`7f54a98`, `a286133`, `7c2fc9e`, `ecd3403`, `21cd6c2`, `2fb80d8`, `2fcf9cf`)

### AI 프롬프트(요지)

- 최종 설계문서 1~5장을 기준으로 `alt` 코드 전체를 분석해 버그와 설계 불일치를 찾고, 설계 근거를 포함한 수정 계획서를 작성해 달라.
- 수정 사항을 커밋 단위(기능별)로 나누고, 지시한 순서대로 커밋 1개씩 코드·설계문서·회귀 테스트(`tests/test_regression.py`)를 함께 수정해 달라.
- 기존 정적 규칙(`except Exception` 금지, `hynix_nowcast` 모듈 간 상호 import 금지, `app.py`의 `pandas` 미사용)을 유지하고 `pytest`로 검증해 달라.

### 생성·분석 결과(요지)

- 전체 코드와 설계문서 1~5장을 대조해 **치명적 버그 4건**, **기능·경계 버그 12건**, **설계문서 불일치 4건**, **내부 리팩토링 1건**을 식별하고 7개 커밋 단위로 정리했다.
- 커밋 3부터 신규 회귀 테스트 파일 `alt/tests/test_regression.py`를 추가해 커밋마다 테스트를 누적 확장(총 96개 케이스)하고, 설계문서(2·3·5장)도 코드와 동기화했다.

### 본인이 발견·검토한 문제 (코드 리딩 및 검증)

- **런타임 크래시 위험(4건):**
  - `forecaster.py`: 앞 반영 개월 수출 합이 `0`일 때 `ZeroDivisionError` 발생 가능.
  - `backend.py`: `export_conversion()`에서 `estimate == 0` 방어 누락으로 `run_reports()` 나눗셈 오류 가능.
  - `llm_module.py`: 음수/`NaN` `retry-after` 헤더 및 `block.text=None` 응답 시 `try` 블록 밖 예외 누출 가능.
- **계약·경계 위반(12건):**
  - `data_loader.py`: 팀 CSV 읽기 시 빈 줄 건너뛰기(`skip_blank_lines=True`)로 오류 행 번호 어긋남, 손상된 엑셀의 오류 앞머리 미변환.
  - `preprocess.py` / `forecaster.py`: `numpy.bool_`·`inf`·`NaN` 미방어, `select_consensus` 실패 시 잔여 필드 및 `"nan"` URL 남음, `select_reports`의 `broker` 열 누락 시 `KeyError` 미발생, `compare_actual`의 `lower > upper` 미검사.
  - `backend.py` / `app.py`: `-0.0%` 미정규화, `mean_gap == 0` 오표기, 0바이트 CSV 읽기 오류, `window`가 `None`일 때 expander 제목 깨짐.
- **설계문서 불일치(4건):** 서비스 제목(`수출 기업` → `기업`), 지원 종료 모델(`claude-sonnet-4-6` → `claude-sonnet-5-5`), Must ①~③ 번호, LLM 최대 호출 횟수 주석(4회 → 6회) 불일치.

### 수정 내역 (기능 단위 7커밋)

| 순서 | 커밋 유형 및 요약 | 주요 수정 파일 | 커밋 해시 |
|---|---|---|---|
| Commit 1 | `docs`: 서비스 제목 및 Must ①~③ 번호를 최종 설계문서 기준으로 통일 | `app.py`, `backend.py`, `README.md`, `__init__.py`, `prompts/` | `7f54a98` |
| Commit 2 | `chore`: 지원 종료 모델 `claude-sonnet-4-6` → `claude-sonnet-5-5` 갱신 및 호출 상한 주석 정정 | `hynix_nowcast/llm_module.py` | `a286133` |
| Commit 3 | `fix`: `retry-after` 음수·`NaN` 및 `text=None` 블록 예외 누출 방어 | `llm_module.py`, `tests/test_regression.py`, `docs/` | `7c2fc9e` |
| Commit 4 | `fix`: 팀 CSV 오류 행 번호 일치 및 컨센서스·리포트 전처리 경계 버그 수정 | `data_loader.py`, `preprocess.py`, `tests/test_regression.py`, `docs/` | `ecd3403` |
| Commit 5 | `fix`: 0 수출 분기 `ZeroDivisionError` 및 `forecaster` 경계값 판정 수정 | `forecaster.py`, `tests/test_regression.py`, `docs/` | `21cd6c2` |
| Commit 6 | `fix`: 수치 경계 방어, `-0.0%` 정규화, 업로드·빈 파일·expander 제목 안정화 | `backend.py`, `app.py`, `tests/test_regression.py`, `docs/` | `2fb80d8` |
| Commit 7 | `refactor`: `backend.py` 내부 `_finite_float()` 헬퍼 도입으로 중복 검증 9곳 통합 | `backend.py` | `2fcf9cf` |

### 검증 결과 (`pytest` 및 정적 점검)

| 구분 | 확인 항목 | 결과 |
|---|---|---|
| 단위·회귀 테스트 | 기존 6개 파일(183개) + 신규 `test_regression.py`(96개) | **279 passed** |
| 화면·정적 규칙 | `test_app_screens.py` (AppTest 4개 + `test_ap04` 정적 규칙 5개) | **8 passed** (총 **287 passed**) |
| 보안·아키텍처 | API 키 하드코딩 없음, `except Exception` 0건, `hynix_nowcast` 모듈 간 import 0건, `app.py` `pandas` 미사용 | 통과 |
| 코드 외 병행 작업 | Streamlit Cloud Secrets 및 로컬 `.env`의 `LLM_MODEL` → `claude-sonnet-5-5` 변경 | 별도 반영 |

### 판단 메모

- **설계 기준 선행:** 구현 수정 전에 설계문서 1~5장 근거를 먼저 대조하고 7개 커밋으로 쪼개어, 문제 발생 시 기능 단위로 안전하게 되돌릴 수 있는 상태를 유지했다.
- **테스트 누적 확장:** 커밋마다 `test_regression.py`에 경계·예외 테스트를 먼저 추가해 검증했고, 이 과정에서 `pandas`의 `numpy.bool_`이 `isinstance(v, bool)`을 통과하는 숨은 결함까지 잡아냈다.
- **구조 경계 유지:** 리팩토링(Commit 7) 시 모듈 간 결합을 늘리지 않기 위해 공통 유틸 모듈을 새로 만들지 않고 `backend.py` 내부 헬퍼(`_finite_float`)로만 응집도를 높였다.