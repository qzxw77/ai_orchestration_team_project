"""증권사 리포트 자동 수집 테스트 (네트워크 없이: 목록 HTML과 PDF 텍스트는 가짜)."""

import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

import backend
from hynix_nowcast import data_loader, report_collector as rc

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

LIST_HTML = """
<table class="type_1"><tr><th>종목명</th><th>제목</th><th>증권사</th><th>첨부</th><th>작성일</th><th>조회수</th></tr>
<tr>
<td><a href="/item/main.naver?code=000660" class="stock_item">SK하이닉스</a></td>
<td><a href="company_read.naver?nid=90001&amp;page=1&amp;searchType=itemCode&amp;itemCode=000660">메모리 호황 지속</a></td>
<td>가나증권</td>
<td class="file"><a href="https://stock.pstatic.net/stock-research/company/1/20261202_company_1.pdf"><img src="x"></a></td>
<td class="date">26.12.02</td><td class="date">321</td>
</tr>
<tr>
<td><a href="/item/main.naver?code=000660">SK하이닉스</a></td>
<td><a href="company_read.naver?nid=90002&amp;page=1">첨부 없음</a></td>
<td>다라증권</td><td class="file"></td><td class="date">26.12.01</td><td class="date">10</td>
</tr>
<tr>
<td><a href="/item/main.naver?code=000660">SK하이닉스</a></td>
<td><a href="company_read.naver?nid=90003&amp;page=1">이미 있는 리포트</a></td>
<td>LS증권</td>
<td class="file"><a href="https://stock.pstatic.net/stock-research/company/1/20261116_company_3.pdf"></a></td>
<td class="date">26.11.16</td><td class="date">10</td>
</tr>
</table>
"""

PDF_TEXT = """SK하이닉스 (000660)
메모리 업황 개선 지속
표1. 실적 전망 (단위: 십억원)
1Q26 2Q26 3Q26 4Q26E 1Q27E 2025 2026E 2027E
매출액 52,576 79,319 104,616 131,200 140,100 96,718 367,711 560,000
영업이익 30,000 50,000 70,000 95,000 100,000 40,000 245,000 400,000
"""


class FakeResponse:
    def __init__(self, content: bytes):
        self.content = content

    def raise_for_status(self):
        return None


class FakeSession:
    def __init__(self, html_text: str):
        self.html = html_text

    def get(self, url, **kwargs):
        if "company_list" in url:
            return FakeResponse(self.html.encode("cp949"))
        raise AssertionError("PDF는 _download_pdf_text 대역으로만 받는다")


@pytest.fixture
def data_dir(tmp_path):
    for name in ("reports.csv", "actuals.csv", "consensus.csv"):
        shutil.copy(DATA_DIR / name, tmp_path / name)
    return tmp_path


def test_parse_report_list():
    items = rc.parse_report_list(LIST_HTML)
    assert [item.broker for item in items] == ["가나증권", "다라증권", "LS증권"]
    first = items[0]
    assert first.published_date == "2026-12-02"
    assert first.read_url == (
        "https://finance.naver.com/research/company_read.naver?nid=90001&page=1&searchType=itemCode&itemCode=000660"
    )
    assert first.pdf_url.endswith("20261202_company_1.pdf")
    assert items[1].pdf_url is None


def test_target_quarter_for():
    actuals = data_loader.load_actuals(str(DATA_DIR / "actuals.csv"))
    assert rc.target_quarter_for("2026-10-29", actuals) == "2026Q4"
    assert rc.target_quarter_for("2026-10-27", actuals) == "2026Q3"  # 3분기 실적 발표(10-28) 전


@pytest.mark.parametrize("label", ["4Q26E", "4Q26F", "4Q.26", "2026Q4", "26.4Q"])
def test_quarter_label_patterns(label):
    assert any(pattern.fullmatch(label) for pattern in rc.quarter_label_patterns("2026Q4"))
    assert not any(pattern.fullmatch("3Q26") for pattern in rc.quarter_label_patterns("2026Q4"))


def test_extract_by_table():
    estimate = rc.extract_by_table(PDF_TEXT, "2026Q4")
    assert estimate["raw"] == "131,200" and estimate["unit"] == "십억원"
    assert estimate["revenue_krw"] == pytest.approx(131.2e12)
    assert rc.extract_by_table(PDF_TEXT, "2027Q2") is None  # 열에 없는 분기
    broken = PDF_TEXT.replace("매출액 52,576 79,319", "매출액 52,576")  # 숫자 개수가 열과 다르면 포기
    assert rc.extract_by_table(broken, "2026Q4") is None


def test_extract_by_table_unit_eok():
    text = PDF_TEXT.replace("단위: 십억원", "단위: 억원").replace("131,200", "1,312,000")
    assert rc.extract_by_table(text, "2026Q4")["revenue_krw"] == pytest.approx(131.2e12)


def test_validate_estimate():
    ok = {"raw": "131,200", "unit": "십억원", "revenue_krw": 131.2e12}
    assert rc.validate_estimate(ok, PDF_TEXT, 126.5e12) is None
    assert "PDF 본문에 없음" in rc.validate_estimate({**ok, "raw": "999,999"}, PDF_TEXT, None)
    assert "컨센서스 대비" in rc.validate_estimate({**ok, "revenue_krw": 13.12e12, "raw": "131,200"}, PDF_TEXT, 126.5e12)
    assert "범위 밖" in rc.validate_estimate({**ok, "revenue_krw": 131.2e9}, PDF_TEXT, None)


def test_clean_key_point():
    text = rc.clean_key_point("HBM 출하 확대\n목표주가 상향, DRAM 가격 강세 " + "가" * 60)
    assert "\n" not in text and "목표" not in text
    assert len(text) <= data_loader.KEY_POINT_MAX_LEN


def test_collect_adds_new_rows_only(data_dir, monkeypatch):
    monkeypatch.setattr(rc, "_download_pdf_text", lambda url, session: PDF_TEXT)
    before = data_loader.load_reports(str(data_dir / "reports.csv"))
    result = rc.collect(data_dir, session=FakeSession(LIST_HTML), now=datetime(2026, 12, 4, 7, 40))
    assert (result["added"], result["skipped"], result["failed"]) == (1, 1, 0)

    after = data_loader.load_reports(str(data_dir / "reports.csv"))
    assert len(after) == len(before) + 1
    row = after.loc[after["broker"] == "가나증권"].iloc[0]
    assert row["quarter"] == "2026Q4" and row["report_revenue_krw"] == pytest.approx(131.2e12)
    assert row["recorded_by"] == "auto:naver" and row["checked_by"] == "auto:verify"
    assert "nid=90001" in row["source_url"]

    log = pd.read_csv(data_dir / "reports_collect_log.csv", dtype=str, keep_default_na=False)
    assert set(log["status"]) == {"added", "skipped"}

    again = rc.collect(data_dir, session=FakeSession(LIST_HTML), now=datetime(2026, 12, 5, 7, 40))
    assert again["added"] == 0  # 두 번 돌려도 같은 리포트를 다시 넣지 않는다
    assert len(data_loader.load_reports(str(data_dir / "reports.csv"))) == len(before) + 1

    status = backend.collect_status(data_dir)
    assert status["last_run"] == "2026-12-05 07:40"
    view = backend.run_reports("2026Q4", "2026-12-04", data_dir)
    table = backend.reports_display_table(view["table"])
    assert table.loc[table["증권사"] == "가나증권", "입력"].tolist() == ["자동 수집"]


def test_collect_records_failures(data_dir, monkeypatch):
    monkeypatch.setattr(rc, "_download_pdf_text", lambda url, session: "표 없음")
    before = (data_dir / "reports.csv").read_bytes()
    result = rc.collect(data_dir, session=FakeSession(LIST_HTML), now=datetime(2026, 12, 4, 7, 40))
    assert result["added"] == 0 and result["failed"] == 1
    assert (data_dir / "reports.csv").read_bytes() == before  # 실패하면 reports.csv는 그대로
    assert "팀 수기 입력 필요" in result["log"].loc[result["log"]["status"] == "failed", "reason"].iloc[0]


def test_collect_network_error(data_dir):
    class Broken:
        def get(self, *args, **kwargs):
            raise OSError("blocked")

    result = rc.collect(data_dir, session=Broken(), now=datetime(2026, 12, 4, 7, 40))
    assert result["failed"] == 1 and "목록 읽기 실패" in result["log"]["reason"].iloc[0]


def test_llm_connection_status(monkeypatch):
    from hynix_nowcast import llm_module

    monkeypatch.setattr(llm_module, "USE_MOCK", False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    status = backend.llm_connection_status()
    assert status["connected"] is True and "sk-test" not in status["label"]
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert backend.llm_connection_status()["connected"] is False
