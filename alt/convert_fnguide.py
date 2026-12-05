"""FnGuide DataGuide 분기 매출 컨센서스 엑셀 -> data/consensus.csv 변환 (컨센서스 비교 기능의 데이터 준비).

원자료 엑셀은 저장소에 올리지 않는다. 엑셀을 새로 받으면 이 스크립트로 정제본 CSV를 통째로 다시 만든다.
분기 매핑에 data/actuals.csv의 실적 발표일을 쓰므로, 새 분기 실적이 나왔으면 actuals.csv를 먼저 갱신한다.

    python convert_fnguide.py <엑셀 경로>
    python convert_fnguide.py <엑셀 경로> --start 2022-01-01 --out data/consensus.csv
    python convert_fnguide.py <엑셀 경로> --checked-by SDH   원본 엑셀과 대조한 팀원의 이니셜이나 GitHub ID를 확인자로 기록 (실명 금지)

필요 패키지: openpyxl (엑셀 읽기, 이 스크립트에서만 사용).
"""

import argparse
from pathlib import Path

from hynix_nowcast import data_loader, preprocess

ALT_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = ALT_DIR / "data" / "consensus.csv"
DEFAULT_ACTUALS = ALT_DIR / "data" / "actuals.csv"
# 개발 기간(2022)과 평가 기간(2023Q1~2026Q2)을 모두 덮는 시작일 (팀 검증 기준 문서)
DEFAULT_START = "2022-01-01"
RECORDED_BY = "convert_fnguide.py"
DEFAULT_CHECKED_BY = "확인필요"  # 팀원이 원본 엑셀과 대조하기 전 표시


def convert(
    excel_path: str,
    out_path: Path,
    actuals_path: Path,
    start: str | None,
    end: str | None,
    checked_by: str = DEFAULT_CHECKED_BY,
) -> dict:
    """엑셀을 읽어 분기 매핑한 뒤 consensus.csv로 저장하고, 저장한 파일을 load_consensus로 다시 검증한다.

    Args:
        checked_by: 원본 엑셀과 값, 분기 매핑을 대조한 팀원의 이니셜이나 GitHub ID (모든 행의 checked_by, 실명 금지).
            기본 "확인필요".

    Raises:
        ValueError: checked_by가 비었거나 쉼표, 따옴표, 줄바꿈이 있을 때. 그 밖에는 load_fnguide_excel, load_actuals,
            map_consensus_quarters, load_consensus의 메시지 그대로.

    Returns:
        dict: rows(int), first_date, last_date(str), quarters(int), out(str).
    """
    checked_by = str(checked_by).strip()
    if not checked_by or any(mark in checked_by for mark in (",", "\n", "\r", '"')):
        raise ValueError(f"확인자 형식 오류: {checked_by!r} (빈칸, 쉼표, 따옴표, 줄바꿈 불가)")
    raw = data_loader.load_fnguide_excel(excel_path)
    actuals = data_loader.load_actuals(str(actuals_path))
    table = preprocess.map_consensus_quarters(
        raw, actuals, start=start, end=end, recorded_by=RECORDED_BY, checked_by=checked_by
    )
    if len(table) == 0:
        raise ValueError("변환 결과가 0행입니다 (날짜 범위를 확인)")
    output = table.copy()
    output["consensus_revenue_krw"] = output["consensus_revenue_krw"].round().astype("int64")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(out_path, index=False, encoding="utf-8", lineterminator="\n")
    checked = data_loader.load_consensus(str(out_path))
    return {
        "rows": int(len(checked)),
        "first_date": str(checked["consensus_date"].min()),
        "last_date": str(checked["consensus_date"].max()),
        "quarters": int(checked["quarter"].nunique()),
        "out": str(out_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="FnGuide 분기 매출 컨센서스 엑셀을 data/consensus.csv로 변환한다.")
    parser.add_argument("excel", help="FnGuide DataGuide 엑셀 경로 (Sheet1, FQ1~FQ4 매출액(억원))")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"저장 경로 (기본 {DEFAULT_OUT})")
    parser.add_argument("--actuals", type=Path, default=DEFAULT_ACTUALS, help="분기 매핑에 쓸 actuals.csv")
    parser.add_argument("--start", default=DEFAULT_START, help=f"시작일 YYYY-MM-DD (기본 {DEFAULT_START})")
    parser.add_argument("--end", default=None, help="종료일 YYYY-MM-DD (기본: 엑셀 마지막 날)")
    parser.add_argument(
        "--checked-by", default=DEFAULT_CHECKED_BY,
        help=f"원본 엑셀과 대조한 팀원의 이니셜이나 GitHub ID, 실명 금지 (기본 {DEFAULT_CHECKED_BY})",
    )
    args = parser.parse_args()
    summary = convert(args.excel, args.out, args.actuals, args.start, args.end, checked_by=args.checked_by)
    print(
        f"저장: {summary['out']} ({summary['rows']}행, {summary['quarters']}개 분기, "
        f"{summary['first_date']} ~ {summary['last_date']})"
    )


if __name__ == "__main__":
    main()
