import pandas as pd

from hynix_nowcast.forecaster import estimate_revenue


def _quarterly_and_actuals(target_revenue, later_revenue):
    quarters = [
        "2025Q1",
        "2025Q2",
        "2025Q3",
        "2025Q4",
        "2026Q1",
        "2026Q2",
    ]
    quarterly = pd.DataFrame(
        [
            {
                "quarter": quarter,
                "months_available": 3,
                "export_usd": 100.0,
                "fx_avg": 1000.0,
            }
            for quarter in quarters
        ]
    )
    revenues = [100_000.0, 110_000.0, 120_000.0, 130_000.0, target_revenue, later_revenue]
    actuals = pd.DataFrame(
        {"quarter": quarters, "revenue_krw": revenues}
    )
    return quarterly, actuals


def test_target_and_later_actuals_do_not_change_historical_ratio_or_prediction():
    quarterly, actuals = _quarterly_and_actuals(10_000_000_000_000, 20_000_000_000_000)
    changed_quarterly, changed_actuals = _quarterly_and_actuals(
        900_000_000_000_000, 800_000_000_000_000
    )

    original = estimate_revenue(quarterly, actuals, "2026Q1")
    changed = estimate_revenue(changed_quarterly, changed_actuals, "2026Q1")

    assert original["status"] == changed["status"] == "ok"
    assert original["ratio_used"] == changed["ratio_used"]
    assert original["estimate_krw"] == changed["estimate_krw"]
