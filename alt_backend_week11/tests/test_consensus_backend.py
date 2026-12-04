from copy import deepcopy
from decimal import Decimal
from unittest.mock import Mock

import pandas as pd
import pytest

import backend
from hynix_nowcast.consensus import normalize_consensus


TARGET_QUARTER = "2026Q4"
FORECAST = {
    "quarter": TARGET_QUARTER,
    "estimate_krw": 120_000_000_000_000.0,
    "lower_krw": 100_000_000_000_000.0,
    "upper_krw": 140_000_000_000_000.0,
    "qoq_change_pct": 5.0,
    "ratio_used": 0.5,
    "months_available": 3,
    "status": "ok",
}


@pytest.fixture
def forecast_setup(monkeypatch, tmp_path):
    forecast = deepcopy(FORECAST)
    brief_calls = []

    monkeypatch.setattr(backend.data_loader, "load_actuals", Mock(return_value=pd.DataFrame()))
    monkeypatch.setattr(backend, "read_exports", Mock(return_value=pd.DataFrame()))
    monkeypatch.setattr(
        backend.preprocess, "aggregate_quarterly", Mock(return_value=pd.DataFrame())
    )
    monkeypatch.setattr(backend.forecaster, "estimate_revenue", Mock(return_value=forecast))
    monkeypatch.setattr(backend, "_latest_complete_ym", Mock(return_value="2026-10"))
    monkeypatch.setattr(backend.forecaster, "detect_anomaly", Mock(return_value={}))
    monkeypatch.setattr(backend, "_read_transcript", Mock(return_value=""))
    monkeypatch.setattr(
        backend.llm_module, "extract_guidance", Mock(return_value={"status": "empty_input"})
    )
    monkeypatch.setattr(
        backend.forecaster,
        "compare_guidance",
        Mock(return_value={"status": "unavailable"}),
    )
    monkeypatch.setattr(backend.llm_module, "build_brief_facts", Mock(return_value={}))

    def generate_brief_detail(
        forecast, anomaly, consistency, *, consensus_comparison=None
    ):
        brief_calls.append((forecast, anomaly, consistency, consensus_comparison))
        return {
            "brief": "기존 브리프",
            "llm_status": "mock",
            "llm_message": "test mock",
            "retryable": False,
            "used_fallback": False,
            "usage": {"input_tokens": 11, "output_tokens": 22},
        }

    monkeypatch.setattr(backend.llm_module, "generate_brief_detail", generate_brief_detail)
    return {
        "data_dir": tmp_path,
        "forecast": forecast,
        "brief_calls": brief_calls,
    }


def _consensus(**overrides):
    values = {
        "stock_code": "000660",
        "target_quarter": TARGET_QUARTER,
        "revenue_value": "100",
        "revenue_unit": "KRW_TRILLION",
        "accounting_basis": "consolidated",
        "source_url": "https://example.com/consensus",
        "checked_on": "2026-12-03",
        "source_as_of": "2026-12-01",
    }
    values.update(overrides)
    return normalize_consensus(**values)


def _run(forecast_setup, **kwargs):
    return backend.run_forecast(
        TARGET_QUARTER,
        forecast_setup["data_dir"],
        today=pd.Timestamp("2026-12-03").date(),
        **kwargs,
    )


def test_run_forecast_without_consensus_preserves_existing_results(forecast_setup):
    expected_forecast = deepcopy(forecast_setup["forecast"])

    result = _run(forecast_setup)

    assert result["forecast"] == expected_forecast
    assert result["brief"] == "기존 브리프"
    assert result["consensus"] is None
    assert result["consensus_comparison"]["status"] == "unavailable"
    assert result["consensus_comparison"]["reasons"] == ["consensus_missing"]
    assert result["llm"]["brief"] == result["brief"]
    assert result["llm"]["llm_status"] == "mock"
    assert result["llm"]["usage"] == {"input_tokens": 11, "output_tokens": 22}
    assert len(forecast_setup["brief_calls"]) == 1
    assert len(forecast_setup["brief_calls"][0]) == 4
    assert forecast_setup["brief_calls"][0][3]["reasons"] == ["consensus_missing"]


def test_run_forecast_compares_valid_consensus_without_changing_forecast(forecast_setup):
    expected_forecast = deepcopy(forecast_setup["forecast"])
    supplied_consensus = _consensus()

    result = _run(forecast_setup, consensus=supplied_consensus)

    assert result["consensus"] is supplied_consensus
    assert result["consensus_comparison"]["status"] == "ok"
    assert result["consensus_comparison"]["alt_revenue_krw"] == Decimal("120000000000000")
    assert result["consensus_comparison"]["consensus_revenue_krw"] == Decimal("100000000000000")
    assert result["consensus_comparison"]["difference_krw"] == Decimal("20000000000000")
    assert result["consensus_comparison"]["gap_pct"] == Decimal("20.0")
    assert result["forecast"] == expected_forecast
    assert result["brief"] == "기존 브리프"
    assert result["llm"]["brief"] == result["brief"]
    assert len(forecast_setup["brief_calls"][0]) == 4
    assert forecast_setup["brief_calls"][0][3]["status"] == "ok"


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"stock_code": "000001"}, "stock_code_mismatch"),
        ({"target_quarter": "2026Q3"}, "quarter_mismatch"),
        ({"accounting_basis": "separate"}, "accounting_basis_mismatch"),
        ({"accounting_basis": "unknown"}, "accounting_basis_unknown"),
    ],
)
def test_incompatible_consensus_only_blocks_comparison(forecast_setup, overrides, reason):
    expected_forecast = deepcopy(forecast_setup["forecast"])

    result = _run(forecast_setup, consensus=_consensus(**overrides))

    assert result["consensus_comparison"]["status"] == "not_comparable"
    assert reason in result["consensus_comparison"]["reasons"]
    assert result["consensus_comparison"]["difference_krw"] is None
    assert result["consensus_comparison"]["gap_pct"] is None
    assert result["forecast"] == expected_forecast
    assert result["brief"] == "기존 브리프"


@pytest.mark.parametrize("status", ["no_data", "insufficient_history"])
def test_non_ok_forecast_returns_comparison_keys_and_keeps_history_schema(
    forecast_setup, status
):
    forecast_setup["forecast"].update(
        status=status,
        estimate_krw=None,
        lower_krw=None,
        upper_krw=None,
        qoq_change_pct=None,
        ratio_used=None,
        months_available=0,
    )

    result = _run(forecast_setup, consensus=_consensus())

    assert "consensus" in result
    assert "consensus_comparison" in result
    assert "llm" in result
    assert result["llm"]["brief"] == result["brief"]
    assert result["consensus_comparison"]["status"] == "unavailable"
    assert result["consensus_comparison"]["reasons"] == ["forecast_not_ok"]
    if status == "no_data":
        assert result["brief"] == "기존 브리프"
    else:
        history_file = forecast_setup["data_dir"] / "forecasts.csv"
        assert list(pd.read_csv(history_file).columns) == list(backend.FORECASTS_COLUMNS)


def test_invalid_consensus_uses_comparison_status_without_stopping_forecast(forecast_setup):
    result = _run(forecast_setup, consensus="not-normalized")

    assert result["consensus"] == "not-normalized"
    assert result["consensus_comparison"]["status"] == "not_comparable"
    assert result["consensus_comparison"]["reasons"] == ["consensus_invalid"]
    assert result["forecast"] == forecast_setup["forecast"]


def test_actual_comparison_uses_existing_forecast_without_model_or_llm_recalculation(
    forecast_setup,
):
    forecast = deepcopy(forecast_setup["forecast"])
    actual = normalize_consensus(
        stock_code="000660",
        target_quarter=TARGET_QUARTER,
        revenue_value="100",
        revenue_unit="KRW_TRILLION",
        accounting_basis="consolidated",
        source_url="https://example.com/actual",
        checked_on="2026-12-03",
        source_as_of=None,
        is_estimate=False,
        data_type="actual",
        estimate_marker="A",
    )

    comparison = backend.compare_actual_record(forecast, actual)

    assert comparison["status"] == "ok"
    assert forecast == forecast_setup["forecast"]
    assert forecast_setup["brief_calls"] == []


def test_actual_storage_does_not_modify_actuals_csv(forecast_setup):
    actuals_path = forecast_setup["data_dir"] / "actuals.csv"
    original = b"existing actuals\n"
    actuals_path.write_bytes(original)

    saved = backend.save_actual_record(
        target_quarter=TARGET_QUARTER,
        revenue_value="100",
        revenue_unit="KRW_TRILLION",
        accounting_basis="consolidated",
        source_url="https://example.com/actual",
        checked_on="2026-12-03",
        source_as_of=None,
        collected_at="2026-12-04T07:09:29+00:00",
        data_dir=forecast_setup["data_dir"],
    )

    assert saved["data_type"] == "actual"
    assert saved["source_as_of"] is None
    assert actuals_path.read_bytes() == original


def test_forecast_history_appends_duplicate_quarter_and_run_date(tmp_path):
    first = backend._save_forecast(
        tmp_path / "forecasts.csv",
        FORECAST,
        "2026-12-03",
        calculated_at="2026-12-03T08:00:00+00:00",
        calculation_type="current_estimate",
    )
    second = backend._save_forecast(
        tmp_path / "forecasts.csv",
        {**FORECAST, "estimate_krw": 121_000_000_000_000.0},
        "2026-12-03",
        calculated_at="2026-12-03T08:05:00+00:00",
        calculation_type="post_hoc_recalculation",
    )

    assert len(first) == 1
    assert len(second) == 2
    assert list(second["estimate_krw"]) == [
        FORECAST["estimate_krw"],
        121_000_000_000_000.0,
    ]
    assert list(second["calculation_type"]) == [
        "current_estimate",
        "post_hoc_recalculation",
    ]


def test_legacy_forecast_history_is_unknown_and_read_without_rewriting(tmp_path):
    history_path = tmp_path / "forecasts.csv"
    legacy = pd.DataFrame(
        [{
            "quarter": TARGET_QUARTER,
            "as_of": "2026-12-03",
            "estimate_krw": 120_000_000_000_000,
            "lower_krw": 100_000_000_000_000,
            "upper_krw": 140_000_000_000_000,
            "qoq_change_pct": 5,
            "ratio_used": 0.5,
            "months_available": 3,
            "status": "ok",
        }]
    )
    legacy.to_csv(history_path, index=False, encoding="utf-8")
    original = history_path.read_bytes()

    history = backend._read_forecasts(history_path)

    assert history.iloc[0]["calculation_type"] == "unknown"
    assert history.iloc[0]["calculated_at"] == ""
    assert history_path.read_bytes() == original


def test_forecast_quarter_before_as_of_is_marked_post_hoc():
    assert backend._forecast_calculation_type("2026Q1", "2026-12-03") == (
        "post_hoc_recalculation"
    )
    assert backend._forecast_calculation_type("2026Q4", "2026-12-03") == (
        "current_estimate"
    )
