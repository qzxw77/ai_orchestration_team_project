"""리포트 종합(기능 2) 테스트.

RP01~RP13: 문서 5의 5.2절 (reports.csv 계약, 증권사별 최신 1건, 요약, run_reports)
X01~X04: 수출 환산, 비교 표, 핵심 정리, 발간일 컨센서스 (리포트 브랜치 보강 테스트)
RP14~RP23: 수기 정리 방식 추가분 (분기 일반화, 실적 발표 분기의 발간일 상한, 확인 전 표시, 숫자 점검,
          커밋 전 검사 명령, 프롬프트와 열 계약 일치)
금액은 가상 값이다 (문서 3 7.1절 예시 + A증권 이전 리포트 1행). 저장소 data/는 고치지 않는다.
"""

import os

import pandas as pd
import pytest

import backend
from hynix_nowcast import data_loader, forecaster, preprocess

ALT_DIR = backend.Path(backend.__file__).resolve().parent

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
    assert list(table.columns) == ["증권사", "발간일", "매출 예상(조 원)", "핵심 포인트", "원문"]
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
    assert list(table.columns) == ["증권사", "발간일", "매출 예상(조 원)", "필요한 수출(억 달러)", "핵심 포인트", "원문"]
    assert table.loc[0, "필요한 수출(억 달러)"] == f"{120.3e12 / (120e12 / 18e9) / 1e8:,.1f}"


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
    assert table["kind"].value_counts().to_dict() == {
        backend.KIND_BROKER: 5, backend.KIND_CONSENSUS: 1, backend.KIND_ALT: 1
    }
    assert not ({"매출 컨센서스", "알트 추정"} & (set(table["kind"]) | set(table["name"])))
    assert table["revenue_trillion"].is_monotonic_increasing
    items = backend.reports_highlights(reports, consensus, result)
    assert len(items) == 5 and items[0].startswith("증권사 5곳 평균 119.0조 원")
    assert items[1].startswith("증권사 예상치 차이(최고-최저): 평균의 ") and items[1].endswith("%")
    assert "%p" not in items[1]
    assert items[2].startswith("발간일 증권가 예상 평균 대비: 2건 중 2건 상회")  # 11-20 이후 발간분(A, B)만 비교
    assert "증권가 예상 평균 기준일이 최신 리포트보다 이전" in items[3]  # 기준일(11-20) < 최신 리포트(11-27)
    assert items[4].startswith("알트 예상 매출 120.0조 원") and items[4].endswith("리포트 범위 안")
    low_items = backend.reports_highlights(reports, consensus, _forecast_result(estimate=100e12))
    assert low_items[4].endswith("가장 낮은 리포트(113.5조 원)보다 낮음")
    high_items = backend.reports_highlights(reports, consensus, _forecast_result(estimate=130e12))
    assert high_items[4].endswith("가장 높은 리포트(124.0조 원)보다 높음")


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
    assert "발간일 증권가 예상(조 원)" in table.columns
    by_broker = dict(zip(table["증권사"], table["증권가 예상 대비"]))
    assert by_broker["A증권"] == "+0.2%"   # 11-27 리포트 120.3 vs 11-25 컨센 120.0 (+0.25%)
    assert by_broker["C증권"] == "+24.0%"  # 11-19 리포트 124.0 vs 11-10 컨센 100.0
    assert by_broker["E증권"] == "-"       # 11-05 리포트: 그 전 컨센서스 없음
    timeline = backend.consensus_timeline_table(consensus, reports, None)
    # 예측 결과가 없으면 직전 분기 발표일을 몰라 분기 첫날(10-01)부터 as_of(12-03)까지. 마지막 값은 연장하지 않는다
    assert timeline["kind"].value_counts().to_dict() == {backend.KIND_BROKER: 5, backend.KIND_CONSENSUS: 2}
    assert timeline.loc[timeline["kind"] == backend.KIND_CONSENSUS, "date"].max() == "2026-11-25"
    assert timeline["date"].is_monotonic_increasing


def test_x05_export_conversion_rejects_zero_quarter_exports():
    result = backend.export_conversion(_forecast_result(export_usd=0))

    assert result == {
        "available": False,
        "alt_quarter_export_usd": None,
        "krw_per_export_usd": None,
        "months_available": 0,
        "mean_export_usd": None,
    }


def test_rp24_repo_reports_file_is_valid():
    """저장소 data/reports.csv가 계약을 지키는지 (원문 PDF 기준 행만, 원문 대조는 팀 확인)."""
    table = data_loader.load_reports(str(ALT_DIR / "data" / "reports.csv"))
    assert len(table) >= 1
    q4 = preprocess.select_reports(table, "2026Q4", "2026-12-31")
    assert len(q4) >= 1 and q4["report_revenue_krw"].between(1e14, 2e14).all()
    assert not table["source_url"].str.contains("hankyung.com/article|fnnews.com/news").any()  # 뉴스 기사 출처 없음


# --- 수기 정리 방식 추가분 (RP14~RP23) ------------------------------------------------------
ACTUALS = pd.DataFrame({
    "quarter": ["2026Q2", "2026Q3"],
    "revenue_krw": [79.3187e12, 104.6155e12],
    "announced_date": ["2026-07-29", "2026-10-28"],
})
MULTI = (
    HEADER
    + "2026Q3,A증권,2026-09-20,101000000000000,HBM 출하 증가,https://example.com/a1,user_a,user_b\n"
    + "2026Q3,B증권,2026-10-10,99000000000000,서버 DRAM 강세,https://example.com/b1,user_a,user_b\n"
    + "2026Q3,C증권,2026-10-20,250000000000000,단위 착오 예시,https://example.com/c1,user_a,확인필요\n"
    + "2026Q3,A증권,2026-10-30,104600000000000,실적 발표 뒤 해설,https://example.com/a2,user_a,user_b\n"
    + "2025Q4,A증권,2026-01-10,31000000000000,HBM3E 판매 확대,https://example.com/a3,user_a,user_b\n"
    + "2025Q4,B증권,2026-01-20,33000000000000,DRAM 가격 상승,https://example.com/b3,user_a,user_b\n"
)


@pytest.fixture
def multi_dir(tmp_path):
    _write(tmp_path / "reports.csv", MULTI + ROWS)
    return tmp_path


def test_rp14_any_quarter_with_rows_is_processed(multi_dir):
    """분기를 고정하지 않는다: 그 분기 행이 있으면 같은 흐름, 없으면 0건."""
    for quarter, count in (("2025Q4", 2), ("2026Q3", 3), ("2026Q4", 5), ("2027Q1", 0)):  # A증권 2건 중 최신 1건
        view = backend.run_reports(quarter, "2026-12-31", multi_dir)
        assert view["summary"]["count"] == count, quarter
        assert set(view["table"]["quarter"]) <= {quarter}
    assert backend.run_reports("2025Q4", "2026-12-31", multi_dir)["facts"]["mean"] == "32.0조 원"


def test_rp15_announced_quarter_uses_reports_before_announcement(multi_dir):
    """실적이 발표된 분기는 발표 전날까지 발간된 리포트만 쓴다 (발표 뒤 리포트는 실적 해설)."""
    view = backend.run_reports("2026Q3", "2026-12-06", multi_dir, forecast_result={"actuals": ACTUALS})
    assert (view["cutoff"], view["announced_date"], view["excluded_after_announcement"]) == ("2026-10-27", "2026-10-28", 1)
    assert view["table"].loc[view["table"]["broker"] == "A증권", "published_date"].tolist() == ["2026-09-20"]
    plain = backend.run_reports("2026Q3", "2026-12-06", multi_dir)  # 발표일을 모르면 as_of까지
    assert plain["cutoff"] == "2026-12-06" and plain["announced_date"] is None
    assert plain["table"].loc[plain["table"]["broker"] == "A증권", "published_date"].tolist() == ["2026-10-30"]
    q4 = backend.run_reports("2026Q4", "2026-12-06", multi_dir, forecast_result={"actuals": ACTUALS})
    assert q4["cutoff"] == "2026-12-06" and q4["excluded_after_announcement"] == 0  # 발표 전 분기는 그대로


def test_rp16_unchecked_rows_are_marked(multi_dir):
    """checked_by '확인필요' 행은 읽되 '확인 전'으로 표시하고 개수를 센다."""
    view = backend.run_reports("2026Q3", "2026-10-27", multi_dir)
    assert view["unchecked"] == 1
    table = backend.reports_display_table(view["table"])
    assert list(table.columns)[-1] == backend.REPORTS_CHECKED_COLUMN
    assert dict(zip(table["증권사"], table[backend.REPORTS_CHECKED_COLUMN])) == {"C증권": "확인 전", "B증권": "팀 확인", "A증권": "팀 확인"}
    checked = backend.run_reports("2025Q4", "2026-12-31", multi_dir)
    assert checked["unchecked"] == 0 and backend.REPORTS_CHECKED_COLUMN not in backend.reports_display_table(checked["table"]).columns


@pytest.mark.parametrize(
    "estimates, previous, consensus, expected",
    [
        ([100e12], 50e12, None, [[]]),                               # 정확히 2배는 통과
        ([100e12], 49.9e12, None, [["직전 분기 실적의 2.00배"]]),
        ([100e12], 200e12, None, [[]]),                              # 정확히 0.5배는 통과
        ([100e12], None, [80e12], [["발간일 컨센서스 대비 +25.0%"]]),
        ([120e12], None, [100e12], [[]]),                            # 정확히 +20%는 통과
        ([100e12, 101e12], None, None, [[], []]),                    # 2건이면 중앙값 비교 안 함
        ([100e12, 101e12, 250e12], None, None, [[], [], ["증권사 중앙값 대비 +147.5%"]]),
        ([0, 100e12], None, None, [["매출 추정 값 없음"], []]),
    ],
)
def test_rp17_check_report_estimates(estimates, previous, consensus, expected):
    assert forecaster.check_report_estimates(estimates, previous, consensus) == expected


def test_rp18_checks_in_display(multi_dir, tmp_path):
    """직전 분기 실적과 발간일 컨센서스로 점검하고, 확인할 점이 있을 때만 유의 사항(REPORTS_NOTE_COLUMN) 열을 더한다."""
    _write(
        multi_dir / "consensus.csv",
        "quarter,consensus_date,consensus_revenue_krw,source,source_url,recorded_by,checked_by\n"
        "2026Q3,2026-09-01,98000000000000,FnGuide,,a,b\n",
    )
    result = {"actuals": ACTUALS}
    view = backend.run_reports("2026Q3", "2026-12-06", multi_dir, forecast_result=result)
    consensus = backend.run_consensus({"quarter": "2026Q3", "status": "ok", "estimate_krw": 100e12,
                                       "lower_krw": 90e12, "upper_krw": 110e12}, "2026-12-06", multi_dir)
    checks = backend.reports_checks(view, consensus, result)
    by_broker = dict(zip(view["table"]["broker"], checks))
    assert by_broker["C증권"] == ["직전 분기 실적의 3.15배", "발간일 컨센서스 대비 +155.1%", "증권사 중앙값 대비 +147.5%"]
    assert by_broker["A증권"] == [] and by_broker["B증권"] == []
    table = backend.reports_display_table(view["table"], consensus_history=consensus["history"], checks=checks)
    assert table.columns.get_loc(backend.REPORTS_NOTE_COLUMN) == table.columns.get_loc("핵심 포인트") - 1
    assert dict(zip(table["증권사"], table[backend.REPORTS_NOTE_COLUMN]))["A증권"] == "-"
    clean = backend.run_reports("2025Q4", "2026-12-31", multi_dir)
    assert backend.REPORTS_NOTE_COLUMN not in backend.reports_display_table(clean["table"], checks=backend.reports_checks(clean, None, None)).columns


def test_rp19_highlights_for_announced_quarter(multi_dir):
    """실적이 나온 분기는 리포트 평균 오차, 숫자 점검, 원문 대조 전 건수를 핵심 정리에 더한다."""
    result = {"actuals": ACTUALS}
    view = backend.run_reports("2026Q3", "2026-12-06", multi_dir, forecast_result=result)
    items = backend.reports_highlights(view, None, result)
    assert items[0] == "증권사 3곳 평균 150.0조 원, 최고 C증권 250.0조 원, 최저 B증권 99.0조 원"
    assert any(item.startswith("실적 104.6조 원 대비 리포트 평균 오차 +43.4%") and "2026-10-27" in item for item in items)
    assert any(item.startswith("다른 증권사와 차이가 큰 예상 1건: C증권") and f"'{backend.REPORTS_NOTE_COLUMN}'" in item for item in items)
    assert items[-1] == "추가 확인 예정 리포트 1건 포함 (원문 최종 확인 진행 중)"
    assert all("·" not in item for item in items)


def test_rp20_check_reports_summary(multi_dir):
    """커밋 전 검사: 분기별 요약과 확인할 점(발표 뒤 발간, 숫자 점검, 미래 발간일, 이름 표기)."""
    _write(multi_dir / "reports.csv", MULTI + ROWS + "2026Q4,B 증권,2027-01-05,118000000000000,미래 날짜,https://e.com/f,u,v\n")
    _write(multi_dir / "actuals.csv", "quarter,revenue_krw,announced_date\n2026Q2,79318700000000,2026-07-29\n"
                                     "2026Q3,104615500000000,2026-10-28\n")
    checked = backend.check_reports(multi_dir, today=backend.date(2026, 12, 6))
    assert checked["ok"] is True and checked["error"] is None and checked["rows"] == 13 and checked["unchecked"] == 1
    by_quarter = {item["quarter"]: item for item in checked["quarters"]}
    assert set(by_quarter) == {"2025Q4", "2026Q3", "2026Q4"}
    q3 = by_quarter["2026Q3"]
    assert q3["cutoff"] == "2026-10-27" and q3["reports"] == 3
    assert any("발표(2026-10-28) 뒤 발간 1건" in warning for warning in q3["warnings"])
    assert any(warning.startswith("C증권 2026-10-20: 직전 분기 실적의 3.15배") for warning in q3["warnings"])
    assert any("2027-01-05" in warning and "오늘 뒤" in warning for warning in checked["warnings"])
    assert any("B 증권, B증권" in warning for warning in checked["warnings"])
    assert any("consensus.csv" in warning for warning in checked["warnings"])  # 없는 참고 파일은 그 비교만 건너뜀


def test_rp21_check_reports_errors(tmp_path):
    missing = backend.check_reports(tmp_path, today=backend.date(2026, 12, 6))
    assert missing["ok"] is False and "reports.csv 없음" in missing["error"]
    _write(tmp_path / "reports.csv", HEADER + "2026Q4,A증권,2026-11-27,128.8조,요약,https://e.com/a,u,u\n")
    broken = backend.check_reports(tmp_path, today=backend.date(2026, 12, 6))
    assert broken["ok"] is False and broken["quarters"] == []
    assert "report_revenue_krw '128.8조'" in broken["error"] and "checked_by가 recorded_by와 같음" in broken["error"]


def test_rp22_check_reports_cli_exit_code(tmp_path, monkeypatch, capsys):
    """python backend.py --check-reports: 형식 오류면 종료 코드 1, 통과면 0 (CI와 커밋 전 확인용)."""
    _write(tmp_path / "reports.csv", HEADER + ROWS)
    monkeypatch.setattr("sys.argv", ["backend.py", "--check-reports", "--data-dir", str(tmp_path)])
    with pytest.raises(SystemExit) as ok:
        backend.main()
    assert ok.value.code == 0 and "형식 통과: 6행" in capsys.readouterr().out
    _write(tmp_path / "reports.csv", HEADER.strip() + ",목표주가\n")
    with pytest.raises(SystemExit) as bad:
        backend.main()
    assert bad.value.code == 1 and "허용되지 않은 열: 목표주가" in capsys.readouterr().out


def test_rp23_prompt_matches_csv_contract():
    """AI 정리 프롬프트가 load_reports 계약(열 순서, 요약 길이, 확인 전 표시)과 어긋나지 않는다."""
    prompt = (ALT_DIR / "prompts" / "report_manual_summary.md").read_text(encoding="utf-8")
    header = ",".join(data_loader.REPORTS_COLUMNS)
    assert prompt.count(header) >= 2  # 프롬프트 본문과 열 계약 두 곳
    assert f"{data_loader.KEY_POINT_MAX_LEN}자 이내" in prompt and data_loader.CHECK_PENDING in prompt
    repo_header = (ALT_DIR / "data" / "reports.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    assert repo_header == header


def test_rp25_reports_highlights_is_empty_when_no_reports(multi_dir):
    view = backend.run_reports("2027Q1", "2026-12-06", multi_dir)

    assert view["summary"]["status"] == "no_reports"
    assert backend.reports_highlights(view, None, None) == []
