# 증권사 리포트를 reports.csv 행으로 정리하는 AI 프롬프트

Must ③(증권사 리포트 종합)의 입력 data/reports.csv를 만드는 수기 정리용 프롬프트다.
앱은 이 프롬프트 파일을 읽지 않고 data/reports.csv만 읽으며, 리포트 수집과 AI 정리는 조원이 앱 밖에서 한다.

## 정리 순서

1. 리포트 PDF 내려받기: 네이버 금융 리서치(종목분석, SK하이닉스) 등에서 대상 분기 매출 추정이 든 리포트를 받는다.
   분기마다 증권사별로 실적 발표 전 마지막 리포트만 있으면 된다 (앱이 증권사별 최신 1건만 집계).
2. AI 정리: AI 채팅에 PDF를 첨부하고 아래 '프롬프트' 전체를 붙여 넣는다. [대상 분기], [내 ID], [원문 링크]를 채운다.
3. 붙이기: AI가 준 CSV 줄을 data/reports.csv 맨 아래에 붙인다 (열 이름 줄은 붙이지 않는다).
4. 원문 대조: AI가 준 근거 표를 보고 PDF의 숫자, 단위, 분기를 확인한다.
   대조한 조원이 checked_by를 자기 ID로 바꾼다 (recorded_by와 다른 사람, 2인 확인).
5. 검사: alt 폴더에서 `python backend.py --check-reports`. 형식 오류가 없고 '확인' 줄을 모두 살폈으면 커밋해 PR을 연다.

## 프롬프트 (여기부터 끝까지 복사)

너는 증권사 리포트에서 SK하이닉스의 분기 매출 추정치를 옮겨 적는 도우미다. 첨부한 PDF에 적힌 내용만 근거로 쓴다.

[대상 분기] 2026Q4
[내 ID] (내 ID)
[원문 링크] (증권사, 발간일, 주소를 한 줄씩. 예: 키움증권 2026-10-29 https://finance.naver.com/research/company_read.naver?nid=00000)

첨부한 리포트마다 아래 규칙으로 CSV 한 줄을 만든다.

- 열 순서: quarter,broker,published_date,report_revenue_krw,key_point,source_url,recorded_by,checked_by
- quarter: [대상 분기]를 YYYYQn 형식 그대로 쓴다. 리포트 표의 4Q26E, 2026.4QE, 26년 4분기(E) 같은 표기가 이 분기인지 확인한다.
- broker: 증권사 이름 (예: 키움증권). 같은 증권사는 매번 같은 표기로 쓴다. 이베스트투자증권은 2024-06-01부터 LS증권.
- published_date: 발간일 YYYY-MM-DD
- report_revenue_krw: 대상 분기 '매출액' 추정치를 원 단위 정수로 쓴다. 표의 단위를 확인해 환산하고 쉼표 없이 숫자만 쓴다.
  십억원은 x 1,000,000,000 / 억원은 x 100,000,000 / 백만원은 x 1,000,000 / 조원은 x 1,000,000,000,000.
  영업이익, 순이익, 연간 값, 이미 발표된 실적은 쓰지 않는다. 대상 분기 매출 추정치가 없으면 그 리포트는 줄을 만들지 않는다.
- key_point: 그 리포트의 매출 전망 근거를 50자 이내 한 줄로 쓴다. 쉼표 대신 " / "로 나눈다.
  투자의견, 목표주가, 애널리스트 이름, 숫자 근거 없는 감상은 쓰지 않는다.
- source_url: [원문 링크]에서 그 리포트 주소를 찾아 쓴다. 없으면 빈칸으로 두고 '확인 필요'에 적는다.
- recorded_by: [내 ID]
- checked_by: 확인필요 (원문과 대조한 조원이 나중에 자기 ID로 바꾼다)

숫자를 지어내거나 계산해서 만들지 않는다. 연간 추정에서 1~3분기 실적을 빼서 분기 값을 만드는 것도 하지 않는다.

출력은 아래 세 부분만 쓴다.

1. CSV: csv 코드 블록 안에 데이터 줄만 쓴다 (열 이름 줄 없이).
2. 근거 표: 리포트마다 | 증권사 | 쪽 | 표 이름 | 행과 열 (예: 매출액 / 4Q26E) | 원문 숫자와 단위 | 원 단위 값 |
3. 못 찾음, 확인 필요: 매출 추정을 못 찾은 리포트와 이유, 단위나 분기 표기가 애매한 곳, 빈칸으로 둔 source_url.

## 열 계약 (data_loader.load_reports와 같음)

- 열 이름 줄: `quarter,broker,published_date,report_revenue_krw,key_point,source_url,recorded_by,checked_by`
- 그 밖의 열(원문, 투자의견, 목표주가, 애널리스트 이름 등)은 넣지 않는다. 넣으면 앱이 파일을 읽지 않는다.
- report_revenue_krw는 10억 원 이상 숫자, key_point는 50자 이내 한 줄, source_url은 http 또는 https 주소.
- 같은 (quarter, broker, published_date)는 한 줄만. checked_by는 recorded_by와 달라야 한다.
- 실적이 이미 발표된 분기는 발표일 전날까지 발간된 리포트만 앱이 집계한다.
