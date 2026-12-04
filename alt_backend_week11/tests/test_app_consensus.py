from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import backend


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
FORECAST = {
    "status": "ok",
    "quarter": "2026Q4",
    "estimate_krw": 120_000_000_000_000,
    "lower_krw": 100_000_000_000_000,
    "upper_krw": 140_000_000_000_000,
    "qoq_change_pct": 5,
    "months_available": 3,
    "ratio_used": 0.5,
}


@pytest.fixture
def app_context(monkeypatch, tmp_path):
    exports = pd.DataFrame(
        columns=["ym", "region", "hs_code", "export_usd", "collected_at"]
    )
    run_state = SimpleNamespace(calls=[], fetch_calls=[], fetch_result=None, llm=None)

    monkeypatch.setattr(backend, "DEFAULT_DATA_DIR", tmp_path)
    monkeypatch.setattr(backend, "list_target_quarters", lambda: ["2026Q3", "2026Q4"])
    monkeypatch.setattr(backend, "default_target_quarter", lambda: "2026Q4")
    monkeypatch.setattr(backend, "read_uploaded_csv", Mock(return_value=pd.DataFrame({"x": ["y"]})))
    monkeypatch.setattr(
        backend,
        "import_exports",
        Mock(return_value={
            "exports": exports,
            "raw_rows": 1,
            "clean_rows": 1,
            "added": 1,
            "updated": 0,
        }),
    )
    monkeypatch.setattr(
        backend,
        "exports_chart_table",
        Mock(return_value=pd.DataFrame(
            {"이천시": [1.0], "청주시": [2.0]},
            index=pd.Index(["2026-10"], name="ym"),
        )),
    )
    monkeypatch.setattr(
        backend,
        "exports_chart_long",
        Mock(return_value=pd.DataFrame(
            [
                {"ym": "2026-10", "region": "이천시", "export_100m_usd": 1.0},
                {"ym": "2026-10", "region": "청주시", "export_100m_usd": 2.0},
            ]
        )),
    )
    monkeypatch.setattr(backend, "exports_display_table", Mock(return_value=exports))
    monkeypatch.setattr(backend, "quarterly_display_table", Mock(return_value=pd.DataFrame()))
    monkeypatch.setattr(backend, "history_display_table", Mock(return_value=pd.DataFrame()))

    def fake_run_forecast(quarter, *, consensus=None):
        run_state.calls.append((quarter, consensus))
        forecast = {**FORECAST, "quarter": quarter}
        comparison = backend.consensus_module.compare_consensus(
            forecast,
            consensus,
            forecast_stock_code=backend.MODEL_STOCK_CODE,
            forecast_accounting_basis=backend.MODEL_ACCOUNTING_BASIS,
        )
        facts = backend.llm_module.build_brief_facts(
            forecast, {}, {}, consensus_comparison=comparison
        )
        return {
            "target_quarter": quarter,
            "status": "ok",
            "forecast": forecast,
            "consensus": consensus,
            "consensus_comparison": comparison,
            "brief": "수출 자료를 바탕으로 매출을 추정했습니다.",
            "facts": facts,
            "llm": run_state.llm
            or {
                "llm_status": "mock",
                "llm_message": "규칙 기반 mock 응답을 사용했습니다.",
                "retryable": False,
                "used_fallback": False,
                "usage": None,
            },
            "quarterly": pd.DataFrame(),
            "history": pd.DataFrame(),
        }

    monkeypatch.setattr(backend, "run_forecast", fake_run_forecast)

    def fake_fetch_consensus(quarter):
        run_state.fetch_calls.append(quarter)
        return run_state.fetch_result

    monkeypatch.setattr(backend, "fetch_naver_consensus", fake_fetch_consensus)
    app = AppTest.from_file(str(APP_PATH)).run(timeout=15)
    app.file_uploader[0].upload("exports.csv", b"sample,csv\n", "text/csv").run(timeout=15)
    assert not app.exception
    return SimpleNamespace(app=app, run_state=run_state, data_dir=tmp_path)


def _submit_consensus(
    app,
    *,
    revenue="100",
    basis="연결",
    quarter="2026Q4",
    source_url="https://example.com/consensus",
):
    quarter_selector = app.selectbox(key="forecast_consensus_manage_quarter")
    if quarter_selector.value != quarter:
        quarter_selector.select(quarter).run(timeout=15)
    app.text_input(key="forecast_consensus_revenue_value").set_value(revenue)
    app.selectbox(key="forecast_consensus_accounting_basis").select(basis)
    app.text_input(key="forecast_consensus_source_url").set_value(source_url)
    app.button(key="forecast_consensus_apply").click()
    app.run(timeout=15)
    assert not app.exception


def test_missing_consensus_runs_existing_forecast_without_consensus(app_context):
    app = app_context.app

    assert len(app_context.run_state.calls) == 1
    assert app_context.run_state.calls[0] == ("2026Q4", None)
    assert backend.get_consensus_record("2026Q4") is None
    assert any("해당 분기의 컨센서스 자료가 등록되지 않았습니다" in info.value for info in app.info)


def test_valid_form_submission_passes_normalized_consensus_to_backend(app_context):
    app = app_context.app

    _submit_consensus(app)

    assert len(app_context.run_state.calls) == 2
    quarter, consensus = app_context.run_state.calls[-1]
    assert quarter == "2026Q4"
    assert consensus["stock_code"] == "000660"
    assert consensus["target_quarter"] == "2026Q4"
    assert consensus["accounting_basis"] == "consolidated"
    assert consensus["source_url"] == "https://example.com/consensus"
    assert consensus["source_as_of"] is None
    assert consensus["is_estimate"] is True
    assert any("예상 매출 간 차이" in metric.label for metric in app.metric)
    assert any(link.label == "출처 열기" for link in app.link_button)


@pytest.mark.parametrize(
    ("basis", "quarter", "reason"),
    [
        ("확인 불가", "2026Q4", "회계 기준 확인 불가"),
        ("연결", "2026Q3", "대상 분기 불일치"),
    ],
)
def test_uncomparable_consensus_shows_reason_and_no_numeric_gap(
    app_context, basis, quarter, reason, monkeypatch
):
    app = app_context.app
    if quarter != "2026Q4":
        get_record = backend.get_consensus_record
        monkeypatch.setattr(
            backend,
            "get_consensus_record",
            lambda _target_quarter: get_record(quarter),
        )

    _submit_consensus(app, basis=basis, quarter=quarter)

    assert any(reason in warning.value for warning in app.warning)
    gap_metrics = [metric for metric in app.metric if metric.label == "괴리율"]
    assert gap_metrics and all(metric.value == "확인 불가" for metric in gap_metrics)


def test_invalid_submission_keeps_applied_consensus_and_does_not_rerun(app_context):
    app = app_context.app
    _submit_consensus(app)
    applied = backend.get_consensus_record("2026Q4")
    calls_before = len(app_context.run_state.calls)

    app.text_input(key="forecast_consensus_revenue_value").set_value("")
    app.button(key="forecast_consensus_apply").click()
    app.run(timeout=15)

    assert backend.get_consensus_record("2026Q4") == applied
    assert len(app_context.run_state.calls) == calls_before
    assert any("revenue_value" in error.value for error in app.error)


def test_changed_applied_value_recalculates_but_same_value_and_chart_filter_do_not(app_context):
    app = app_context.app
    _submit_consensus(app)
    assert len(app_context.run_state.calls) == 2

    _submit_consensus(app)
    assert len(app_context.run_state.calls) == 2

    app.slider(key="exports_months").set_value(12).run(timeout=15)
    assert len(app_context.run_state.calls) == 2

    _submit_consensus(app, revenue="101")
    assert len(app_context.run_state.calls) == 3
    assert app_context.run_state.calls[-1][1]["revenue_krw"] != (
        app_context.run_state.calls[-2][1]["revenue_krw"]
    )

    app.button(key="forecast_consensus_delete").click().run(timeout=15)
    assert len(app_context.run_state.calls) == 4
    assert backend.get_consensus_record("2026Q4") is None
    assert app_context.run_state.calls[-1] == ("2026Q4", None)


def test_quarter_change_new_upload_and_refresh_invalidate_forecast_cache(app_context):
    app = app_context.app
    assert len(app_context.run_state.calls) == 1

    app.selectbox(key="forecast_quarter").select("2026Q3").run(timeout=15)
    assert len(app_context.run_state.calls) == 2
    assert app_context.run_state.calls[-1][0] == "2026Q3"

    app.file_uploader[0].upload("exports_new.csv", b"new,sample\n", "text/csv").run(timeout=15)
    assert len(app_context.run_state.calls) == 3

    app.button(key="forecast_refresh").click().run(timeout=15)
    assert len(app_context.run_state.calls) == 4
    assert not app.exception


def test_saved_consensus_loads_in_a_new_session(app_context):
    _submit_consensus(app_context.app, revenue="123.4")
    calls_before = len(app_context.run_state.calls)

    new_app = AppTest.from_file(str(APP_PATH)).run(timeout=15)
    new_app.file_uploader[0].upload("exports-new-session.csv", b"sample,csv\n", "text/csv").run(
        timeout=15
    )

    assert not new_app.exception
    assert len(app_context.run_state.calls) == calls_before + 1
    quarter, consensus = app_context.run_state.calls[-1]
    assert quarter == "2026Q4"
    assert consensus["revenue_value"] == "123.4"


def test_other_quarter_management_does_not_rerun_current_forecast(app_context):
    app = app_context.app
    calls_before = len(app_context.run_state.calls)

    _submit_consensus(app, quarter="2026Q3", revenue="99")

    assert len(app_context.run_state.calls) == calls_before
    assert backend.get_consensus_record("2026Q3") is not None
    assert backend.get_consensus_record("2026Q4") is None


def test_switching_management_quarter_resets_editor_without_changing_saved_data(app_context):
    app = app_context.app
    _submit_consensus(app)
    saved = backend.get_consensus_record("2026Q4")
    calls_before = len(app_context.run_state.calls)

    app.selectbox(key="forecast_consensus_manage_quarter").select("2026Q3").run(timeout=15)

    assert app.text_input(key="forecast_consensus_revenue_value").value == ""
    assert app.selectbox(key="forecast_consensus_accounting_basis").value == "확인 불가"
    assert app.text_input(key="forecast_consensus_source_url").value == ""
    assert backend.get_consensus_record("2026Q4") == saved
    assert len(app_context.run_state.calls) == calls_before


def test_source_metadata_refreshes_without_recalculating_forecast(app_context):
    app = app_context.app
    _submit_consensus(app, revenue="100")
    calls_before = len(app_context.run_state.calls)
    existing = backend.get_consensus_record("2026Q4")
    backend.save_consensus_record(
        target_quarter="2026Q4",
        revenue_value=existing["revenue_value"],
        revenue_unit=existing["revenue_unit"],
        accounting_basis=existing["accounting_basis"],
        source_name="새 출처",
        source_url="https://example.com/new-source",
        source_as_of=None,
        checked_on="2026-10-03",
    )

    app.slider(key="exports_months").set_value(12).run(timeout=15)

    assert len(app_context.run_state.calls) == calls_before
    assert any("새 출처" in element.value for element in app.markdown)
    assert any(link.url == "https://example.com/new-source" for link in app.link_button)


def test_corrupt_store_warns_but_forecast_continues_without_consensus(app_context):
    store_path = app_context.data_dir / "consensus_store.json"
    store_path.write_text("{broken", encoding="utf-8")

    app_context.app.button(key="forecast_refresh").click().run(timeout=15)

    assert not app_context.app.exception
    assert app_context.run_state.calls[-1] == ("2026Q4", None)
    assert any("저장소를 읽지 못해 비교를 생략" in warning.value for warning in app_context.app.warning)
    assert not any(
        "해당 분기의 컨센서스 자료가 등록되지 않았습니다" in info.value
        for info in app_context.app.info
    )


def test_delete_clears_applied_consensus_and_reruns_without_it(app_context):
    app = app_context.app
    _submit_consensus(app)
    assert backend.get_consensus_record("2026Q4") is not None

    app.button(key="forecast_consensus_delete").click().run(timeout=15)

    assert backend.get_consensus_record("2026Q4") is None
    assert app_context.run_state.calls[-1] == ("2026Q4", None)


@pytest.mark.parametrize(
    ("status", "fallback", "expected_label"),
    [
        ("mock", False, "규칙 기반 mock 사용"),
        ("error", True, "호출 오류"),
        ("invalid_response", True, "응답 검증 실패"),
        ("skipped", False, "호출 생략"),
        ("ok", False, "정상 생성"),
    ],
)
def test_llm_status_and_fallback_are_displayed(app_context, status, fallback, expected_label):
    app = app_context.app
    app_context.run_state.llm = {
        "llm_status": status,
        "llm_message": "안전한 상태 안내",
        "used_fallback": fallback,
        "retryable": False,
        "usage": None,
    }

    app.button(key="forecast_refresh").click().run(timeout=15)

    assert any(expected_label in caption.value for caption in app.caption)
    if fallback:
        assert any("대체 문장 틀" in caption.value for caption in app.caption)
    assert not app.exception


def test_consensus_cache_key_uses_normalized_values_not_decimal_scale(app_context):
    app = app_context.app
    _submit_consensus(app, revenue="100.0")
    normalized = backend.get_consensus_record("2026Q4")
    key_from_first = normalized["revenue_krw"]
    first_cache_key = app.session_state["forecast_cache_key"]
    assert key_from_first == app_context.run_state.calls[-1][1]["revenue_krw"]

    _submit_consensus(app, revenue="100.00")

    assert len(app_context.run_state.calls) == 2
    assert backend.get_consensus_record("2026Q4") is not None
    assert app.session_state["forecast_cache_key"] == first_cache_key


def _fetched_consensus(quarter="2026Q4"):
    return {
        "status": "ok",
        "stock_code": "000660",
        "target_quarter": quarter,
        "period_label": f"{quarter[:4]}.{int(quarter[-1]) * 3:02d}(E)",
        "revenue_value": "123,456.78",
        "revenue_decimal": "123456.78",
        "revenue_unit": "KRW_100M",
        "source_unit": "억원",
        "estimate_marker": "E",
        "data_type": "consensus",
        "is_estimate": True,
        "accounting_basis": "consolidated",
        "accounting_basis_source_text": "IFRS연결",
        "source_as_of": None,
        "collected_at": "2026-12-04T07:09:29+00:00",
        "source_name": "네이버 증권",
        "source_url": "https://stock.naver.com/domestic/stock/000660/info/consensus",
    }


def test_fetch_preview_only_saves_on_explicit_confirmation(app_context):
    app = app_context.app
    app_context.run_state.fetch_result = _fetched_consensus()

    app.button(key="forecast_consensus_fetch").click().run(timeout=15)

    assert app_context.run_state.fetch_calls == ["2026Q4"]
    assert len(app_context.run_state.calls) == 1
    assert backend.get_consensus_record("2026Q4") is None
    assert any("아직 저장되지 않음" in item.value for item in app.markdown)
    assert any("자료 기준일: 확인 불가" in item.value for item in app.caption)

    app.button(key="forecast_consensus_fetch_save").click().run(timeout=15)

    saved = backend.get_consensus_record("2026Q4")
    assert saved is not None
    assert saved["revenue_value"] == "123,456.78"
    assert saved["revenue_unit"] == "KRW_100M"
    assert saved["revenue_krw"] == Decimal("12345678000000")
    assert saved["source_as_of"] is None
    assert saved["accounting_basis"] == "consolidated"
    assert app_context.run_state.fetch_calls == ["2026Q4"]
    assert len(app_context.run_state.calls) == 2
    assert "forecast_consensus_fetch_preview" not in app.session_state


def test_failed_refetch_clears_old_preview_without_changing_saved_or_forecast(
    app_context,
):
    app = app_context.app
    app_context.run_state.fetch_result = _fetched_consensus()
    app.button(key="forecast_consensus_fetch").click().run(timeout=15)
    assert "forecast_consensus_fetch_preview" in app.session_state
    calls_before = len(app_context.run_state.calls)

    app_context.run_state.fetch_result = {
        "status": "network_error",
        "message": "safe message",
    }
    app.button(key="forecast_consensus_fetch").click().run(timeout=15)

    assert app_context.run_state.fetch_calls == ["2026Q4", "2026Q4"]
    assert "forecast_consensus_fetch_preview" not in app.session_state
    assert backend.get_consensus_record("2026Q4") is None
    assert len(app_context.run_state.calls) == calls_before
    assert any("연결하지 못했습니다" in item.value for item in app.warning)


def test_browser_disconnect_keeps_existing_record_and_forecast(app_context):
    app = app_context.app
    _submit_consensus(app, revenue="100")
    saved_before = backend.get_consensus_record("2026Q4")
    calls_before = len(app_context.run_state.calls)
    app_context.run_state.fetch_result = {
        "status": "browser_disconnected",
        "message": "do not show raw messages",
    }

    app.button(key="forecast_consensus_fetch").click().run(timeout=15)

    assert backend.get_consensus_record("2026Q4") == saved_before
    assert len(app_context.run_state.calls) == calls_before
    assert "forecast_consensus_fetch_preview" not in app.session_state
    assert any("브라우저 연결이 종료" in item.value for item in app.warning)
    assert not any("do not show raw messages" in item.value for item in app.warning)


def test_management_quarter_change_clears_fetch_preview_and_chart_rerun_does_not_fetch(
    app_context,
):
    app = app_context.app
    app_context.run_state.fetch_result = _fetched_consensus()
    app.button(key="forecast_consensus_fetch").click().run(timeout=15)
    calls_before = len(app_context.run_state.calls)

    app.selectbox(key="forecast_consensus_manage_quarter").select("2026Q3").run(
        timeout=15
    )
    assert "forecast_consensus_fetch_preview" not in app.session_state
    assert app_context.run_state.fetch_calls == ["2026Q4"]

    app.slider(key="exports_months").set_value(12).run(timeout=15)
    assert app_context.run_state.fetch_calls == ["2026Q4"]
    assert len(app_context.run_state.calls) == calls_before


def test_actual_fetch_is_saved_as_actual_and_compared_without_rerunning_forecast(app_context):
    app = app_context.app
    actual_preview = {
        **_fetched_consensus(),
        "period_label": "2026.12(A)",
        "estimate_marker": "A",
        "data_type": "actual",
        "is_estimate": False,
        "revenue_value": "100,000",
        "revenue_decimal": "100000",
    }
    app_context.run_state.fetch_result = actual_preview
    app.button(key="forecast_consensus_fetch").click().run(timeout=15)

    assert app_context.run_state.fetch_calls == ["2026Q4"]
    assert backend.get_consensus_record("2026Q4") is None
    assert backend.get_actual_record("2026Q4") is None
    assert len(app_context.run_state.calls) == 1
    assert any("확정 실적" in item.value for item in app.caption)

    app.button(key="forecast_consensus_fetch_save").click().run(timeout=15)

    actual = backend.get_actual_record("2026Q4")
    assert actual is not None
    assert actual["data_type"] == "actual"
    assert actual["estimate_marker"] == "A"
    assert actual["is_estimate"] is False
    assert actual["revenue_value"] == "100,000"
    assert backend.get_consensus_record("2026Q4") is None
    assert len(app_context.run_state.calls) == 1
    assert any(metric.label == "예측 오차율" for metric in app.metric)
    assert any("절대오차율" in item.value for item in app.caption)
    assert any("과대 추정" in item.value for item in app.markdown)

    app.button(key="forecast_actual_delete").click().run(timeout=15)
    assert backend.get_actual_record("2026Q4") is None
    assert len(app_context.run_state.calls) == 1


def test_manual_form_cannot_change_consensus_into_actual(app_context):
    app = app_context.app

    assert not any(
        widget.key == "forecast_consensus_is_estimate"
        for widget in app.selectbox
    )
    assert any("수동 입력은 컨센서스(E)로만 저장됩니다" in item.value for item in app.caption)


def test_failed_actual_fetch_keeps_saved_actual_and_cached_forecast(app_context):
    app = app_context.app
    saved = backend.save_actual_record(
        target_quarter="2026Q4",
        revenue_value="100",
        revenue_unit="KRW_TRILLION",
        accounting_basis="consolidated",
        source_url="https://example.com/actual",
        checked_on="2026-12-03",
        collected_at="2026-12-04T07:09:29+00:00",
        data_dir=app_context.data_dir,
    )
    app.run(timeout=15)
    forecast_calls = len(app_context.run_state.calls)
    app_context.run_state.fetch_result = {
        "status": "network_error",
        "message": "do not show raw details",
    }

    app.button(key="forecast_consensus_fetch").click().run(timeout=15)

    assert backend.get_actual_record("2026Q4") == saved
    assert backend.get_consensus_record("2026Q4") is None
    assert len(app_context.run_state.calls) == forecast_calls
    assert any("연결하지 못했습니다" in item.value for item in app.warning)
    assert not any("do not show raw details" in item.value for item in app.warning)
