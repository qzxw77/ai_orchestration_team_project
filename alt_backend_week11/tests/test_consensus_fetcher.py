import json
from decimal import Decimal
from pathlib import Path

import pytest

from hynix_nowcast import consensus_fetcher


TABLE_ROWS = [
    ["재무연월", "매출액 (억원)", "영업이익 (억원)", "주재무제표"],
    ["2030.12(E)", "123,456.78", "50,000", "IFRS연결"],
    ["2030.09(E)", "110,000.2", "40,000", "IFRS연결"],
    ["2030.06(A)", "90,000", "30,000", "IFRS연결"],
]


def _parsed(rows=TABLE_ROWS):
    headers, parsed_rows, unit = consensus_fetcher._parse_table_rows(rows)
    return headers, parsed_rows, unit


class FakePlaywrightError(Exception):
    pass


class TimeoutError(FakePlaywrightError):
    pass


class TargetClosedError(FakePlaywrightError):
    pass


def _mock_playwright(monkeypatch, tmp_path, *, close_error_resources=()):
    state = {"closed": [], "close_error_resources": set(close_error_resources)}

    class Resource:
        def __init__(self, name, event_name=None):
            self.name = name
            self.event_name = event_name
            self.handlers = {}
            self.url = "https://navercomp.wisereport.co.kr/data?secret=should-not-log"

        def on(self, event_name, callback):
            self.handlers.setdefault(event_name, []).append(callback)

        def emit(self, event_name):
            for callback in self.handlers.get(event_name, []):
                callback()

        def close(self):
            state["closed"].append(self.name)
            if self.name in state["close_error_resources"]:
                raise FakePlaywrightError("synthetic close error")
            if self.event_name:
                self.emit(self.event_name)

    class Page(Resource):
        def __init__(self):
            super().__init__("page", "close")

        def set_default_timeout(self, _timeout):
            pass

        def screenshot(self, **_kwargs):
            raise OSError("screenshot is unavailable")

    class Context(Resource):
        def __init__(self):
            super().__init__("context", "close")

        def new_page(self):
            state["page"] = Page()
            return state["page"]

    class Browser(Resource):
        def __init__(self):
            super().__init__("browser", "disconnected")

        def new_context(self):
            state["context"] = Context()
            return state["context"]

    class Chromium:
        def launch(self, **kwargs):
            assert kwargs == {"channel": "chrome", "headless": False}
            state["browser"] = Browser()
            return state["browser"]

    class Manager:
        def __enter__(self):
            return type("Playwright", (), {"chromium": Chromium()})()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(
        consensus_fetcher,
        "_load_playwright_api",
        lambda: (FakePlaywrightError, TimeoutError, lambda: Manager()),
    )
    monkeypatch.setattr(consensus_fetcher, "DIAGNOSTICS_DIR", tmp_path)
    return state


def test_extracts_exact_estimate_row_and_preserves_decimal_string():
    _, rows, unit = _parsed()

    result = consensus_fetcher._extract_target_row(
        "2030Q4",
        rows,
        source_unit=unit,
        collected_at="2026-12-04T07:09:29+00:00",
    )

    assert result["status"] == "ok"
    assert result["stock_code"] == "000660"
    assert result["target_quarter"] == "2030Q4"
    assert result["period_label"] == "2030.12(E)"
    assert result["revenue_value"] == "123,456.78"
    assert Decimal(result["revenue_decimal"]) == Decimal("123456.78")
    assert result["source_unit"] == "억원"
    assert result["revenue_unit"] == "KRW_100M"
    assert result["estimate_marker"] == "E"
    assert result["accounting_basis_source_text"] == "IFRS연결"
    assert result["source_as_of"] is None
    assert result["collected_at"] == "2026-12-04T07:09:29+00:00"


def test_actual_row_is_returned_as_actual_not_consensus():
    _, rows, unit = _parsed(
        [
            ["재무연월", "매출액 (억원)", "주재무제표"],
            ["2030.12(A)", "100,000", "IFRS연결"],
        ]
    )

    result = consensus_fetcher._extract_target_row(
        "2030Q4",
        rows,
        source_unit=unit,
        collected_at="2026-12-04T07:09:29+00:00",
    )

    assert result["status"] == "ok"
    assert result["data_type"] == "actual"
    assert result["estimate_marker"] == "A"
    assert result["is_estimate"] is False
    assert result["revenue_value"] == "100,000"


def test_missing_quarter_is_not_substituted_with_another_row():
    _, rows, unit = _parsed()

    result = consensus_fetcher._extract_target_row(
        "2027Q1",
        rows,
        source_unit=unit,
        collected_at="2026-12-04T07:09:29+00:00",
    )

    assert result["status"] == "not_found"
    assert result["target_quarter"] == "2027Q1"
    assert "revenue_value" not in result


def test_annual_rows_alone_do_not_prove_quarterly_view():
    _, annual_rows, _ = _parsed(
        [
            ["재무연월", "매출액 (억원)", "주재무제표"],
            ["2026.12(E)", "1,200,000", "IFRS연결"],
            ["2025.12(A)", "900,000", "IFRS연결"],
        ]
    )

    assert not consensus_fetcher._is_quarterly_view(annual_rows)


def test_quarterly_rows_prove_view_has_non_december_periods():
    _, rows, _ = _parsed()

    assert consensus_fetcher._is_quarterly_view(rows)


def test_selects_quarter_control_associated_with_consensus_table():
    dom_info = {
        "tables": [
            {"dom_index": 4, "section_heading": "주가 & 컨센서스"},
        ],
        "controls": [
            {
                "section_heading": "컨센서스 추이",
                "ancestors": [{"depth": 2, "matching_tables": [8]}],
            },
            {
                "section_heading": "주가 & 컨센서스",
                "ancestors": [
                    {"depth": 2, "matching_tables": [4]},
                    {"depth": 3, "matching_tables": []},
                ],
            },
            {
                "section_heading": "어닝서프라이즈",
                "ancestors": [{"depth": 2, "matching_tables": [9]}],
            },
        ],
    }

    assert consensus_fetcher._select_control(dom_info) == (1, 4)


@pytest.mark.parametrize(
    "headers",
    [
        ["재무연월", "매출액", "주재무제표"],
        ["재무연월", "매출액 (달러)", "주재무제표"],
        ["재무연월", "매출액 (억원)", "회계 기준"],
    ],
)
def test_parser_rejects_unverified_header_fields(headers):
    with pytest.raises(consensus_fetcher._FetchFailure) as error:
        consensus_fetcher._parse_table_rows([headers, ["2030.12(E)", "100", "IFRS연결"]])

    assert error.value.status == "validation_error"


def test_extraction_rejects_unrecognized_accounting_basis():
    _, rows, unit = _parsed(
        [
            ["재무연월", "매출액 (억원)", "주재무제표"],
            ["2030.12(E)", "100", "미확인"],
        ]
    )

    with pytest.raises(consensus_fetcher._FetchFailure, match="회계 기준"):
        consensus_fetcher._extract_target_row(
            "2030Q4",
            rows,
            source_unit=unit,
            collected_at="2030-12-04T07:09:29+00:00",
        )


def test_extraction_rejects_invalid_amount_instead_of_returning_zero():
    _, rows, unit = _parsed(
        [
            ["재무연월", "매출액 (억원)", "주재무제표"],
            ["2030.12(E)", "미공개", "IFRS연결"],
        ]
    )

    with pytest.raises(consensus_fetcher._FetchFailure, match="매출액"):
        consensus_fetcher._extract_target_row(
            "2030Q4",
            rows,
            source_unit=unit,
            collected_at="2030-12-04T07:09:29+00:00",
        )


def test_parser_rejects_ambiguous_revenue_columns():
    rows = [
        ["재무연월", "매출액 (억원)", "매출액 (억원)", "주재무제표"],
        ["2026.12(E)", "100", "100", "IFRS연결"],
    ]

    try:
        consensus_fetcher._parse_table_rows(rows)
    except consensus_fetcher._FetchFailure as exc:
        assert exc.status == "validation_error"
    else:
        raise AssertionError("ambiguous revenue columns must fail validation")


def test_fetch_closes_all_resources_after_success(monkeypatch, tmp_path):
    state = _mock_playwright(monkeypatch, tmp_path)

    def succeed_collection(_page, _quarter, _playwright_error, _timeout_error, trace):
        consensus_fetcher._mark_stage(trace, "extract_target_row")
        trace["document_status"] = 200
        return {"status": "ok", "target_quarter": "2030Q4"}

    monkeypatch.setattr(consensus_fetcher, "_collect_from_page", succeed_collection)

    result = consensus_fetcher.fetch_naver_consensus("2030Q4")

    assert result["status"] == "ok"
    assert state["closed"] == ["page", "context", "browser"]
    events = result["diagnostics"]["lifecycle_events"]
    assert {event["event"] for event in events} >= {
        "page_close",
        "context_close",
        "browser_disconnected",
        "cleanup_started",
    }
    assert all(event["execution_id"] == result["diagnostics"]["execution_id"] for event in events)
    assert all(event["timestamp"] and event["stage"] for event in events)


def test_failure_cleanup_preserves_original_error_and_logs_cleanup_errors(
    monkeypatch, tmp_path
):
    state = _mock_playwright(monkeypatch, tmp_path, close_error_resources={"page"})

    def fail_collection(_page, _quarter, _playwright_error, _timeout_error, trace):
        consensus_fetcher._mark_stage(trace, "wait_for_table")
        trace["document_status"] = 200
        trace["exception_type"] = "TimeoutError"
        raise consensus_fetcher._FetchFailure("timeout", "안전한 시간 초과 안내")

    monkeypatch.setattr(consensus_fetcher, "_collect_from_page", fail_collection)

    result = consensus_fetcher.fetch_naver_consensus("2030Q4")

    assert result["status"] == "timeout"
    assert result["message"] == "안전한 시간 초과 안내"
    assert state["closed"] == ["page", "context", "browser"]
    diagnostics = result["diagnostics"]
    assert diagnostics["failure_stage"] == "wait_for_table"
    assert diagnostics["document_status"] == 200
    assert diagnostics["exception_type"] == "TimeoutError"
    assert diagnostics["screenshot_error_type"] == "OSError"
    assert "should-not-log" not in diagnostics["final_url"]
    assert diagnostics["cleanup_errors"] == [
        {"resource": "page", "exception_type": "FakePlaywrightError"}
    ]
    saved_log = json.loads(Path(diagnostics["log_path"]).read_text(encoding="utf-8"))
    assert saved_log["failure_stage"] == "wait_for_table"


def test_target_closed_is_not_reported_as_timeout(monkeypatch, tmp_path):
    _mock_playwright(monkeypatch, tmp_path)

    def close_target(_page, _quarter, _playwright_error, _timeout_error, trace):
        consensus_fetcher._mark_stage(trace, "wait_for_quarter_table")
        trace["document_status"] = 200
        raise TargetClosedError("synthetic target closed")

    monkeypatch.setattr(consensus_fetcher, "_collect_from_page", close_target)

    result = consensus_fetcher.fetch_naver_consensus("2030Q4")

    assert result["status"] == "browser_disconnected"
    assert "브라우저 연결이 종료" in result["message"]
    assert result["diagnostics"]["exception_type"] == "TargetClosedError"
    assert result["diagnostics"]["failure_stage"] == "wait_for_quarter_table"


def test_invalid_quarter_does_not_start_browser(monkeypatch):
    monkeypatch.setattr(
        consensus_fetcher,
        "_load_playwright_api",
        lambda: (_ for _ in ()).throw(AssertionError("browser should not start")),
    )

    result = consensus_fetcher.fetch_naver_consensus("2026")

    assert result["status"] == "validation_error"
