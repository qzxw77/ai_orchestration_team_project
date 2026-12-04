"""증권사 리포트 자동 수집 실행 파일.

실행 (alt 폴더에서):
    python collect_reports.py                 # SK하이닉스, 목록 1쪽
    python collect_reports.py --pages 3       # 목록 3쪽까지
    python collect_reports.py --since 2026-10-01

.env에 USE_MOCK=false, ANTHROPIC_API_KEY가 있으면 LLM으로 매출 추정과 핵심 포인트를 뽑고,
없으면 실적 표 규칙만 쓴다 (핵심 포인트는 '요약 필요'로 남는다).
GitHub Actions(.github/workflows/collect_reports.yml)가 매일 이 파일을 실행한다.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from hynix_nowcast import report_collector  # noqa: E402  (.env를 먼저 읽어야 USE_MOCK이 반영된다)

DEFAULT_DATA_DIR = Path(os.getenv("ALT_DATA_DIR") or Path(__file__).resolve().parent / "data")


def main() -> int:
    parser = argparse.ArgumentParser(description="증권사 리포트 자동 수집 (네이버 금융 리서치)")
    parser.add_argument("--item-code", default="000660", help="종목 코드 (기본: SK하이닉스 000660)")
    parser.add_argument("--pages", type=int, default=1, help="목록 몇 쪽까지 볼지")
    parser.add_argument("--since", default=None, help="이 날짜(YYYY-MM-DD) 이전 발간분은 건너뜀")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    result = report_collector.collect(Path(args.data_dir), item_code=args.item_code, pages=args.pages, since=args.since)
    print(f"추가 {result['added']}건 · 건너뜀 {result['skipped']}건 · 실패 {result['failed']}건")
    for row in result["log"].itertuples():
        print(f"- [{row.status}] {row.published_date} {row.broker} {row.quarter}: {row.reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
