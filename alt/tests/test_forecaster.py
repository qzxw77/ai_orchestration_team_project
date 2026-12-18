import pandas as pd
import pytest

from hynix_nowcast import forecaster


EXPORT = 10_000_000_000.0
FX = 1400.0


def _forecast_tables(ratios=(1.4, 1.5, 1.5, 1.6), target_export=12_000_000_000.0, months=3):
    quarters = ["2025Q1", "2025Q2", "2025Q3", "2025Q4"]
    quarterly = pd.DataFrame(
        {
            "quarter": quarters + ["2026Q1"],
            "export_usd": [EXPORT] * 4 + [target_export],
            "months_available": [3] * 4 + [months],
            "fx_avg": [FX] * 4 + [1450.0],
        }
    )
    actuals = pd.DataFrame(
        {
            "quarter": quarters,
            "revenue_krw": [ratio * EXPORT * FX for ratio in ratios],
            "announced_date": ["2025-04-25", "2025-07-25", "2025-10-25", "2026-01-25"],
        }
    )
    return quarterly, actuals


def test_t07_estimate_revenue_contract_for_common_input():
    quarterly, actuals = _forecast_tables()

    result = forecaster.estimate_revenue(quarterly, actuals, "2026Q1")

    assert len(result) == 14
    assert result["estimate_krw"] == pytest.approx(26.1e12, rel=1e-6)
    assert result["lower_krw"] == pytest.approx(24.36e12, rel=1e-6)
    assert result["upper_krw"] == pytest.approx(27.84e12, rel=1e-6)
    assert result["qoq_change_pct"] == pytest.approx(16.52, rel=1e-3)
    assert result["ratio_rule"] == "avg"
    assert result["band_method"] == "ratio_range"


def test_t08_estimate_revenue_fills_partial_quarter():
    quarterly, actuals = _forecast_tables(target_export=8_000_000_000.0, months=2)

    result = forecaster.estimate_revenue(quarterly, actuals, "2026Q1")

    assert result["estimate_krw"] == pytest.approx(26.1e12, rel=1e-6)
    assert result["months_available"] == 2


def test_t09_estimate_revenue_requires_four_prior_actuals():
    quarterly, actuals = _forecast_tables()
    actuals = actuals.loc[actuals["quarter"] != "2025Q1"]

    result = forecaster.estimate_revenue(quarterly, actuals, "2026Q1")

    assert result["status"] == "insufficient_history"
    assert result["estimate_krw"] is None
    assert result["lower_krw"] is None
    assert result["months_available"] == 3


@pytest.mark.parametrize(
    "quarterly,target,expected_status,expected_months",
    [
        (pd.DataFrame(columns=["quarter", "export_usd", "months_available", "fx_avg"]), "2026Q2", "no_data", 0),
        (_forecast_tables()[0], "2026-Q1", "no_data", 0),
        (_forecast_tables()[0].assign(months_available=[3, 3, 3, 3, 0]), "2026Q1", "no_data", 0),
        (_forecast_tables()[0].assign(fx_avg=[1400, 1400, 1400, 1400, float("nan")]), "2026Q1", "no_data", 3),
    ],
    ids=["missing-target", "invalid-quarter", "zero-months", "missing-fx"],
)
def test_t11_estimate_revenue_no_data_cases(quarterly, target, expected_status, expected_months):
    _, actuals = _forecast_tables()

    result = forecaster.estimate_revenue(quarterly, actuals, target)

    assert result["status"] == expected_status
    assert result["months_available"] == expected_months


def test_r10_auto_breaks_ties_by_preferring_avg():
    quarterly, actuals = _forecast_tables(ratios=(1.5, 1.5, 1.5, 1.5))

    result = forecaster.estimate_revenue(quarterly, actuals, "2026Q1")

    assert result["ratio_rule"] == "avg"


def test_r11_estimate_revenue_exposes_missing_quarterly_column():
    quarterly, actuals = _forecast_tables()
    quarterly = quarterly.drop(columns="fx_avg")

    with pytest.raises(KeyError):
        forecaster.estimate_revenue(quarterly, actuals, "2026Q1")


def _anomaly_exports(target_yoy=50.0, missing_month=None, constant_yoy=False):
    target = pd.Period("2026-01", freq="M")
    rows = []
    for offset in range(-24, 1):
        ym = str(target + offset)
        if ym == missing_month:
            continue
        if offset < -12:
            total = 100.0
        elif offset < 0:
            base_yoy = 0.0 if constant_yoy else (0.0 if offset % 2 == 0 else 10.0)
            total = 100.0 * (1 + base_yoy / 100)
        else:
            total = 100.0 * (1 + target_yoy / 100)
        rows.extend(
            [
                {"ym": ym, "region": "이천시", "export_usd": total / 2},
                {"ym": ym, "region": "청주시", "export_usd": total / 2},
            ]
        )
    return pd.DataFrame(rows)


def test_an01_detects_anomaly_surge():
    result = forecaster.detect_anomaly(_anomaly_exports(), "2026-01")

    assert result["reason"] == "급증"
    assert result["is_anomaly"] is True


def test_an02_detects_anomaly_drop():
    result = forecaster.detect_anomaly(_anomaly_exports(target_yoy=-40.0), "2026-01")

    assert result["reason"] == "급감"
    assert result["is_anomaly"] is True


def test_an03_threshold_equal_to_z_score_is_not_anomaly():
    exports = _anomaly_exports()
    measured = forecaster.detect_anomaly(exports, "2026-01")
    equal = forecaster.detect_anomaly(exports, "2026-01", threshold=abs(measured["z_score"]))
    below = forecaster.detect_anomaly(exports, "2026-01", threshold=abs(measured["z_score"]) - 1e-9)

    assert equal["reason"] == "정상"
    assert equal["is_anomaly"] is False
    assert below["reason"] == "급증"


def test_an04_detect_anomaly_reports_missing_history():
    exports = _anomaly_exports(missing_month="2024-02")

    result = forecaster.detect_anomaly(exports, "2026-01")

    assert result["reason"] == "데이터 부족"
    assert result["yoy_pct"] is None


def test_an05_detect_anomaly_reports_zero_baseline_variance():
    result = forecaster.detect_anomaly(_anomaly_exports(constant_yoy=True), "2026-01")

    assert result["reason"] == "데이터 부족"
    assert result["yoy_pct"] == pytest.approx(50.0)
    assert result["z_score"] is None


def test_an06_detect_anomaly_rejects_string_threshold():
    with pytest.raises(TypeError):
        forecaster.detect_anomaly(_anomaly_exports(), "2026-01", threshold="2")


@pytest.mark.parametrize(
    "forecast,guidance,expected",
    [
        ({"status": "ok", "qoq_change_pct": 5.0}, {"status": "ok", "price_outlook": "상승", "dram_bit_growth_pct": 10}, "일치"),
        ({"status": "ok", "qoq_change_pct": -5.0}, {"status": "ok", "price_outlook": "상승", "dram_bit_growth_pct": 10}, "불일치"),
        ({"status": "ok", "qoq_change_pct": 2.0}, {"status": "ok", "price_outlook": "상승", "dram_bit_growth_pct": 10}, "판단불가"),
        ({"status": "ok", "qoq_change_pct": 5.0}, {"status": "empty_input"}, "판단불가"),
        (None, "상승", "판단불가"),
        ({"status": "ok", "qoq_change_pct": 5.0}, {"status": "ok", "price_outlook": "상승", "dram_bit_growth_pct": -1}, "판단불가"),
    ],
    ids=["match", "mismatch", "flat-boundary", "empty-guidance", "bad-inputs", "contradictory-guidance"],
)
def test_g_compare_guidance_cases(forecast, guidance, expected):
    result = forecaster.compare_guidance(forecast, guidance)

    assert result["status"] == expected
