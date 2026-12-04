"""Must ③ 리포트 종합 테스트 RP01~RP13 (문서 5의 5.2절) + 수출 환산 보강 테스트.

금액은 가상 값이다 (문서 3 7.1절 예시 + A증권 이전 리포트 1행).
"""

import os

import pandas as pd
import pytest

import backend
from hynix_nowcast import data_loader, preprocess

HEADER = "quarter,broker,published_date,report_revenue_krw,key_point,source_url,recorded_by,checked_by\n"
ROWS = (
    '2026Q4,A증권,2026-11-27,120300000000000,"HBM 출하 확대, DRAM 가격 상승",https://example.com/a,user_c,user_d\n'
    "2026Q4,B증권,2026-11-24,117800000000000,서버 DRAM 수요 강세 지속,https://example.com/b,user_c,user_d\n"
    "2026Q4,C증권,2026-11-19,124000000000000,HBM4 공급 본격화,https://example.com/c,user_c,user_d\n"
    "2026Q4,D증권,2026-11-12,113500000000000,낸드 회복은 더딤,https://example.com/d,user_c,user_d\n"
    "2026Q4,E증권,2026-11-05,119200000000000,eSSD 판매 증가,https://example.com/e,user_c,user_d\n"
    "2026Q4,A증권,2026-11-02,110000000000000,이전 추정,https://example.com/a0,user_c,user_d\n"
)


def _write(path, text, encoding="utf-8"):
    path.write_text(text, encoding=encoding)
    return str(path)


@pytest.fixture
def ok_path(tmp_path):
    return _write(tmp_path / "reports.csv", HEADER + ROWS)


@pytest.fixture
def table(ok_path):
    return data_loader.load_reports(ok_path)


def test_rp01_load_ok(table):
    assert len(table) == 6 and list(table.columns) == list(data_loader.REPORTS_COLUMNS)
    assert table["report_revenue_krw"].dtype == "float64"
    keys = list(zip(table["quarter"], table["broker"], table["published_date"]))
    assert keys == sorted(keys)


def test_rp02_header_only_and_missing(tmp_path):
    empty = data_loader.load_reports(_write(tmp_path / "reports.csv", HEADER))
    assert len(empty) == 0 and empty["report_revenue_krw"].dtype == "float64"
    with pytest.raises(FileNotFoundError):
        data_loader.load_reports(str(tmp_path / "none.csv"))


@pytest.mark.parametrize("extra", ["목표주가", "투자의견", "analyst"])
def test_rp03_forbidden_columns(tmp_path, extra):
    text = HEADER.strip() + f",{extra}\n" + ROWS.splitlines()[1] + ",x\n"
    with pytest.raises(ValueError) as info:
        data_loader.load_reports(_write(tmp_path / "reports.csv", text))
    assert str(info.value) == (
        f"reports.csv 허용되지 않은 열: {extra} (원문, 투자의견, 목표주가, 애널리스트 이름은 저장하지 않습니다)"
    )


def test_rp04_missing_url_column(tmp_path):
    text = "quarter,broker,published_date,report_revenue_krw,key_point,recorded_by,checked_by\n"
    with pytest.raises(ValueError, match=r"^reports.csv 필수 열 누락: source_url$"):
        data_loader.load_reports(_write(tmp_path / "reports.csv", text))


def test_rp05_key_point_rules(tmp_path):
    text = (
        HEADER
        + f"2026Q4,A증권,2026-11-27,120300000000000,{'가' * 51},https://e.com/a,c,d\n"
        + '2026Q4,B증권,2026-11-27,120300000000000,"첫 줄\n둘째 줄",https://e.com/b,c,d\n'
        + "2026Q4,C증권,2026-11-27,120300000000000,,https://e.com/c,c,d\n"
    )
    with pytest.raises(ValueError) as info:
        data_loader.load_reports(_write(tmp_path / "reports.csv", text))
    message = str(info.value)
    assert message.startswith("reports.csv 형식 오류:")
    assert "2행 key_point 50자 초과" in message and "줄바꿈" in message and "key_point 빈칸" in message


def test_rp06_collects_errors(tmp_path):
    text = (
        HEADER
        + "2026Q4,A증권,2026-11-27,120300000000000,포인트,,c,d\n"
        + "2026Q4,B증권,2026-11-27,120300000000000,포인트,javascript:x,c,d\n"
        + "2026Q4,C증권,2026-11-27,120.3,포인트,https://e.com,c,d\n"
        + "2026Q4,D증권,2026/11/27,120300000000000,포인트,https://e.com,c,d\n"
        + "2026Q4,E증권,2026-11-27,120300000000000,포인트,https://e.com,c,c\n"
    )
    with pytest.raises(ValueError) as info:
        data_loader.load_reports(_write(tmp_path / "reports.csv", text))
    message = str(info.value)
    for part in ("2행 source_url", "3행 source_url", "4행 report_revenue_krw", "5행 published_date", "6행 checked_by"):
        assert part in message


def test_rp07_duplicate_and_encoding(tmp_path):
    row = ROWS.splitlines()[1] + "\n"
    with pytest.raises(ValueError, match=r"^reports.csv 중복:"):
        data_loader.load_reports(_write(tmp_path / "reports.csv", HEADER + row + row))
    with pytest.raises(ValueError, match=r"^reports.csv 인코딩 오류:"):
        data_loader.load_reports(_write(tmp_path / "reports.csv", HEADER + row, "cp949"))


def test_rp08_select_latest_per_broker(table):
    selected = preprocess.select_reports(table, "2026Q4", "2026-12-03")
    assert selected["broker"].tolist() == ["A증권", "B증권", "C증권", "D증권", "E증권"]
    assert selected.loc[0, "published_date"] == "2026-11-27"
    assert preprocess.select_reports(table, "2026Q4", "2026-11-27").loc[0, "published_date"] == "2026-11-27"
    earlier = preprocess.select_reports(table, "2026Q4", "2026-11-26")
    assert earlier.loc[earlier["broker"] == "A증권", "published_date"].tolist() == ["2026-11-02"]


def test_rp09_empty_cases(table):
    before = table.copy()
    for quarter, as_of in (("2026Q3", "2026-12-03"), ("2026-Q4", "2026-12-03"), ("2026Q4", "20261203")):
        selected = preprocess.select_reports(table, quarter, as_of)
        assert len(selected) == 0 and list(selected.columns) == list(table.columns)
        assert selected["report_revenue_krw"].dtype == "float64"
    pd.testing.assert_frame_equal(table, before)


def test_rp10_summary(table):
    summary = preprocess.summarize_reports(preprocess.select_reports(table, "2026Q4", "2026-12-03"))
    assert summary["status"] == "ok" and summary["count"] == 5
    assert summary["mean_krw"] == pytest.approx(1.1896e14, rel=1e-6)
    assert summary["min_krw"] == 1.135e14 and summary["max_krw"] == 1.24e14
    assert summary["latest_date"] == "2026-11-27"
    assert type(summary["count"]) is int and type(summary["mean_krw"]) is float


def test_rp11_summary_edges(table):
    empty = preprocess.summarize_reports(table.iloc[0:0])
    assert empty == {"status": "no_reports", "count": 0, "mean_krw": None, "min_krw": None,
                     "max_krw": None, "latest_date": None}
    one = preprocess.summarize_reports(table.iloc[0:1])
    assert one["mean_krw"] == one["min_krw"] == one["max_krw"]


def test_rp12_run_reports(ok_path, tmp_path):
    view = backend.run_reports("2026Q4", "2026-12-03", tmp_path)
    assert view["facts"] == {"quarter": "2026Q4", "count": "5건", "mean": "119.0조 원",
                             "range": "113.5~124.0조 원", "latest_date": "2026-11-27"}
    assert len(view["table"]) == 5
    none = backend.run_reports("2026Q3", "2026-12-03", tmp_path)
    assert none["facts"]["count"] == "0건" and none["facts"]["mean"] == "-" and none["facts"]["range"] == "-"
    assert view["export"]["available"] is False  # 예측 결과를 주지 않으면 수출 환산 없음


def test_rp13_errors_and_display(tmp_path):
    with pytest.raises(FileNotFoundError):
        backend.run_reports("2026Q4", "2026-12-03", tmp_path)
    path = tmp_path / "reports.csv"
    _write(path, HEADER.strip() + ",목표주가\n")
    with pytest.raises(ValueError, match=r"^reports.csv 허용되지 않은 열: 목표주가"):
        backend.run_reports("2026Q4", "2026-12-03", tmp_path)
    _write(path, HEADER + ROWS)
    mtime = os.stat(path).st_mtime_ns
    view = backend.run_reports("2026Q4", "2026-12-03", tmp_path)
    assert os.stat(path).st_mtime_ns == mtime
    table = backend.reports_display_table(view["table"])
    assert list(table.columns) == ["증권사", "발간일", "매출 추정(조 원)", "핵심 포인트", "원문"]
    assert table.loc[0, "원문"] == "https://example.com/a"


# --- 보강: 수출 환산 (X01~X03) -----------------------------------------------------
def _forecast_result(estimate=120e12, export_usd=6e9, months=1, status="ok"):
    quarterly = pd.DataFrame(
        {"quarter": ["2026Q4"], "export_usd": [export_usd], "months_available": [months], "fx_avg": [1400.0]}
    )
    return {
        "status": status,
        "as_of": "2026-12-03",
        "forecast": {"quarter": "2026Q4", "status": status, "estimate_krw": estimate, "months_available": months},
        "quarterly": quarterly,
    }


def test_x01_export_conversion():
    export = backend.export_conversion(_forecast_result())
    assert export["available"] is True
    assert export["alt_quarter_export_usd"] == pytest.approx(18e9)  # 6e9 x 3 / 1
    assert export["krw_per_export_usd"] == pytest.approx(120e12 / 18e9)
    assert backend.export_conversion(_forecast_result(status="no_data"))["available"] is False
    assert backend.export_conversion(None)["available"] is False


def test_x02_reports_with_export(ok_path, tmp_path):
    view = backend.run_reports("2026Q4", "2026-12-03", tmp_path, forecast_result=_forecast_result())
    assert view["export"]["mean_export_usd"] == pytest.approx(1.1896e14 / (120e12 / 18e9), rel=1e-6)
    table = backend.reports_display_table(view["table"], view["export"]["krw_per_export_usd"])
    assert list(table.columns) == ["증권사", "발간일", "매출 추정(조 원)", "수출 환산(억 달러)", "핵심 포인트", "원문"]
    assert table.loc[0, "수출 환산(억 달러)"] == f"{120.3e12 / (120e12 / 18e9) / 1e8:,.1f}"


def test_x03_comparison_table_and_highlights(ok_path, tmp_path):
    _write(
        tmp_path / "consensus.csv",
        "quarter,consensus_date,consensus_revenue_krw,source,source_url,recorded_by,checked_by\n"
        "2026Q4,2026-11-20,113000000000000,FnGuide,,a,b\n",
    )
    result = _forecast_result()
    reports = backend.run_reports("2026Q4", "2026-12-03", tmp_path, forecast_result=result)
    consensus = backend.run_consensus({**result["forecast"], "lower_krw": 100e12, "upper_krw": 140e12}, "2026-12-03", tmp_path)
    table = backend.revenue_comparison_table(reports, consensus, result)
    assert table["kind"].value_counts().to_dict() == {"증권사": 5, "컨센서스": 1, "알트 추정": 1}
    assert table["revenue_trillion"].is_monotonic_increasing
    items = backend.reports_highlights(reports, consensus, result)
    assert len(items) == 5 and items[0].startswith("증권사 5곳 평균 119.0조 원")
    assert items[2].startswith("발간일 컨센서스 대비: 2건 중 2건 상회")  # 11-20 이후 발간분(A, B)만 비교
    assert "갱신 확인 필요" in items[3]  # 컨센서스 기준일(11-20) < 최신 리포트(11-27)


def test_x04_reports_vs_consensus_as_of(ok_path, tmp_path):
    _write(
        tmp_path / "consensus.csv",
        "quarter,consensus_date,consensus_revenue_krw,source,source_url,recorded_by,checked_by\n"
        "2026Q4,2026-11-10,100000000000000,FnGuide,,a,b\n"
        "2026Q4,2026-11-25,120000000000000,FnGuide,,a,b\n",
    )
    reports = backend.run_reports("2026Q4", "2026-12-03", tmp_path)
    consensus = backend.run_consensus(
        {"quarter": "2026Q4", "status": "ok", "estimate_krw": 120e12, "lower_krw": 100e12, "upper_krw": 140e12},
        "2026-12-03", tmp_path,
    )
    table = backend.reports_display_table(reports["table"], consensus_history=consensus["history"])
    by_broker = dict(zip(table["증권사"], table["컨센 대비"]))
    assert by_broker["A증권"] == "+0.2%"   # 11-27 리포트 120.3 vs 11-25 컨센 120.0 (+0.25%)
    assert by_broker["C증권"] == "+24.0%"  # 11-19 리포트 124.0 vs 11-10 컨센 100.0
    assert by_broker["E증권"] == "-"       # 11-05 리포트: 그 전 컨센서스 없음
    timeline = backend.consensus_timeline_table(consensus, reports, None)
    assert timeline["kind"].value_counts().to_dict() == {"증권사": 5, "컨센서스": 3}  # 마지막 값을 as_of까지 연장
    assert timeline["date"].is_monotonic_increasing


def test_repo_reports_file_is_valid():
    """저장소 data/reports.csv가 계약을 지키는지 (값은 팀 확인 필요)."""
    assert len(data_loader.load_reports(str(backend.DEFAULT_DATA_DIR / "reports.csv"))) >= 1
