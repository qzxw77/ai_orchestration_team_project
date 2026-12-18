# 알트(ALT): SK하이닉스 분기 매출 나우캐스팅

## 앱 소개

알트는 공시 전에 SK하이닉스의 이번 분기 매출을 추정하는 Streamlit 앱입니다. 이천시, 청주시의 메모리 반도체(HS 854232) 월간 수출과 원/달러 환율로 매출을 계산하고, 시장 컨센서스와 증권사 리포트 추정치와 비교합니다.

- **매출 예측 (Must ①):** 관세청 시군구별 수출 CSV를 올리면 이번 분기 예상 매출과 예상 범위, 직전 분기 대비 증감을 보여 줍니다.
- **컨센서스 비교 (Must ②):** FnGuide 분기 컨센서스와 알트 예상 범위를 비교해 시장과 같게 보는지 다르게 보는지 판정합니다.
- **증권사 리포트 종합 (Must ③):** 팀이 정리한 증권사 리포트의 매출 추정치와 핵심 포인트를 모아 알트 추정과 비교합니다.
- **AI 브리프:** Claude가 컨콜 가이던스를 추출하고, 코드가 계산한 숫자로 요약 문장을 씁니다. 숫자는 모두 코드가 계산하고 LLM은 숫자를 만들지 않습니다.

이 결과는 공개 통계로 계산한 참고용 추정치이며 투자 권유가 아닙니다.

## 배포 URL

https://ai-orchestraion-alt.streamlit.app/

앱이 잠들어 있으면 깨우기 버튼을 누르고 잠시 기다립니다. 업로드용 예시 파일은 `alt/samples/exports_normal.csv`입니다.

## 실행 방법

Python 3.11 이상이 필요합니다. 명령은 `alt` 폴더에서 실행합니다.

1. 패키지 설치 (버전 고정)

   ```bash
   cd alt
   pip install -r requirements.txt
   ```

2. 설정 파일 만들기

   ```bash
   copy .env.example .env
   ```

   `.env`에 각자의 `ANTHROPIC_API_KEY`를 넣습니다. `.env`는 git에 올라가지 않습니다. `USE_MOCK=true`이면 Claude를 부르지 않는 mock 모드(비용 0원)로 동작합니다.

3. 앱 실행

   ```bash
   streamlit run app.py
   ```

   브라우저에서 http://localhost:8501 이 열리면 `samples/exports_normal.csv`를 업로드합니다.

4. 테스트

   ```bash
   python -m pytest -q
   ```

터미널 명령(API 수집, 컨센서스 변환, 리포트 검사, 백테스트)은 [alt/README.md](alt/README.md)에 정리했습니다.

## 폴더 구조

```text
ai_orchestration_team_project/
├── alt/                  최종 앱 (app.py, backend.py, hynix_nowcast/, prompts/, data/, samples/, tests/)
├── docs/                 설계 문서 1~5장, 보안·무결성 체크리스트, 데이터 형식(schema.md), 캡처
├── ai_log/               AI 활용 기록과 화면 캡처
├── alt_backend_week11/   11주차 백엔드 뼈대 (이력 보존용)
├── week12/, week13/      주차별 피드백 반영과 보안 점검 기록
└── 강민규/, 신동훈/, 신해성/, 이다현/, 조현모/   팀원별 개인 작업 폴더
```

## 문서

| 문서 | 내용 |
|---|---|
| [1장 문제 정의서](docs/알트ALT_1장_문제정의서.md) | 해결할 문제와 사용자 |
| [2장 모듈 분해도](docs/알트ALT_2장_모듈분해도.md) | 모듈 구성과 데이터 흐름 |
| [3장 함수 명세서](docs/알트ALT_3장_함수명세서.md) | 함수별 입력, 출력, 예외 |
| [4장 종합 시퀀스 플로우차트](docs/알트ALT_4장_종합시퀀스플로우차트.md) | 화면 구역별 처리 순서 |
| [5장 통합 테스트 시나리오](docs/알트ALT_5장_통합테스트시나리오.md) | 함수-테스트 매핑과 E2E-01~12 |
| [보안·무결성 체크리스트](docs/security_checklist_final.md) | 최종 보안 점검 44항목, 무결성 검증 I-1~I-9 |
| [데이터 형식](docs/schema.md) | CSV와 dict 형식 기준 |

## 팀원 역할

| 이름 | GitHub | 맡은 역할 |
|---|---|---|
| 강민규 | `qzxw77` | 팀장, 저장소 관리와 PR 병합, 백엔드 모듈(`hynix_nowcast/`) 통합과 리팩터링, 데이터 파일 정리, 설계 문서 |
| 신동훈 | `donghoon-ai` | 보안 최종 점검과 보안 코드 보강, 보안·무결성 테스트 작성, 컨센서스 데이터 검수 (Must ②) |
| 신해성 | `haesung-creator` | 수출 현황 화면(차트, 필터, 지표) 구현, 사용자 피드백 반영 |
| 이다현 | `Jadelee99` | 컨콜 가이던스 추출, AI 브리프와 상세 데이터 표 화면, 보안 점검 보완 항목 |
| 조현모 | `hyeonmocho` | 업로드 처리 개선(추가·갱신 행 구분), 증권사 리포트 원문 대조 (Must ③), 화면 테스트 |

## 보안

API 키는 코드에 넣지 않고 로컬은 `.env`, 배포는 Streamlit Secrets로만 주입합니다. 업로드 파일은 형식과 크기(5MB)를 검증한 뒤에만 처리하고, 오류 화면에는 Traceback이나 내부 경로를 보이지 않습니다. 점검 결과는 [보안·무결성 체크리스트](docs/security_checklist_final.md)에 있습니다.
