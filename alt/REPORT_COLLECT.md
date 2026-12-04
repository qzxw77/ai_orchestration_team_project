# 증권사 리포트 자동 수집 · 팀원 설정

## 1. 내 Claude 키 연결 (각자 1번)
1. `alt/.env.example`을 복사해 `alt/.env`로 저장
2. `ANTHROPIC_API_KEY=` 뒤에 본인 키 붙여 넣기 (`USE_MOCK=false`, `LLM_MODEL=claude-haiku-5-5` 그대로)
3. `pip install -r requirements.txt`
- `.env`는 .gitignore에 있어 커밋되지 않음 → 키가 저장소에 올라가지 않음
- 앱 사이드바 '증권사 리포트 자동 수집 · Claude 연결'에 `연결됨 (claude-haiku-5-5)`이 보이면 성공

## 2. 수집 실행 (셋 중 아무거나)
- 앱: `streamlit run app.py` → 사이드바 **지금 수집** 버튼
- 명령: `python collect_reports.py --pages 2`
- 자동(팀 공통): GitHub Actions `collect-broker-reports`가 평일 07:40 실행 → 새 리포트를 main의 `data/reports.csv`에 커밋 → 사이트 자동 갱신

## 3. 결과 확인
- 리포트 표 '입력' 열: `자동 수집`(자동 검증만 통과) / `팀 확인`(사람이 대조)
- 확인 필요 목록: 리포트 구역 아래 캡션, `data/reports_collect_log.csv`
- 자동 행을 원문과 대조했으면 `recorded_by`, `checked_by`를 본인 ID로 바꿔 PR

## 4. 팀장 설정 (1번만)
- 저장소 Settings > Secrets and variables > Actions > `ANTHROPIC_API_KEY`
- Settings > Actions > General > Workflow permissions > Read and write
- Streamlit Cloud 앱 Settings > Secrets: `ANTHROPIC_API_KEY = "..."`, `USE_MOCK = "false"`, `LLM_MODEL = "claude-haiku-5-5"`

## 주의
- 각자 PC에서 수집한 `reports.csv` 변경은 PR로 올리기 전 main을 먼저 pull (Actions와 충돌 방지)
- 저장 항목: 분기 매출 추정 숫자, 40자 요약, 원문 링크만 (PDF 원문, 투자의견, 목표주가 저장 안 함)
