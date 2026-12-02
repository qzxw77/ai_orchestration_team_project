"""estimate_revenue의 예상 범위(하한~상한) 테스트.

    N01  과거 오차가 BAND_MIN_ERRORS개 이상이면 중앙값 기준 대칭 범위, 반폭 = 과거 |실제/추정-1|의 60% 분위수
    N02  과거 오차가 부족하면 예전 방식(기준 비율 최소~최대)으로 범위를 잡고 band_method로 알린다
    N03  예전 방식 범위는 비교용으로 항상 ratio_lower_krw, ratio_upper_krw에 들어간다
    N04  auto의 과거 오차는 각 분기 시점에 auto가 골랐을 규칙으로 구한다 (선택 결과를 미리 보지 않음)
    N05  수출이 3개월 미만이면 같은 시점의 "남은 달 채우기" 오차가 범위에 들어간다
    N06  채우기 비율 계산 (두 지역이 모두 있는 달만, 3개월이 다 없으면 건너뜀)
    N07  범위는 대상 분기와 그 뒤의 실적을 읽지 않는다
    B04  샘플 백테스트(t3, auto): 새 범위의 적중 수가 예전 이상이고 평균 폭이 30%p 이하 (회귀 방지)
"""

from pathlib import Path

import pandas as pd
import pytest

import backtest_ratio_rule as bt
from hynix_nowcast import forecaster

FX = 1000.0
EXPORT = 1_000_000_000.0


def _tables(ratios, target_months=3, target_export=EXPORT):
    """2025Q1부터 len(ratios)개 기준 분기 + 대상 분기(그 다음 분기) 표."""
    quarters = [f"{2025 + i // 4}Q{i % 4 + 1}" for i in range(len(ratios) + 1)]
    quarterly = pd.DataFrame(
        {
            "quarter": quarters,
            "export_usd": [EXPORT] * len(ratios) + [target_export],
            "months_available": [3] * len(ratios) + [target_months],
            "fx_avg": [FX] * len(quarters),
        }
    )
    actuals = pd.DataFrame(
        {"quarter": quarters[:-1], "revenue_krw": [r * FX * EXPORT for r in ratios],
         "announced_date": ["2025-01-01"] * len(ratios)}
    )
    return quarterly, actuals


def _monthly(quarters, first_month_shares, target_quarter, target_months):
    """분기마다 첫 달 비중이 주어진 월별 수출 표 (이천, 청주 반반). 대상 분기는 target_months개월만."""
    rows = []
    for quarter in quarters:
        year, q = int(quarter[:4]), int(quarter[-1])
        share = first_month_shares.get(quarter, 1 / 3)
        months = [share, (1 - share) / 2, (1 - share) / 2]
        n_months = target_months if quarter == target_quarter else 3
        for offset in range(n_months):
            ym = f"{year}-{(q - 1) * 3 + offset + 1:02d}"
            for region in forecaster.ALLOWED_REGIONS:
                rows.append({"ym": ym, "region": region, "export_usd": EXPORT * months[offset] / 2})
    return pd.DataFrame(rows)


# 기준 분기 8개: 앞 4개 이후 4개 분기가 채점된다. 비율이 들쭉날쭉해 오차가 서로 다르다.
RATIOS = [2.0, 2.1, 2.0, 2.2, 2.6, 2.4, 2.9, 2.7]


def _manual_errors(ratios, rule):
    errors = []
    for index in range(forecaster.RATIO_WINDOW, len(ratios)):
        estimate = forecaster._apply_ratio_rule(ratios[index - forecaster.RATIO_WINDOW:index], rule)
        errors.append(ratios[index] / estimate - 1)
    return errors


@pytest.mark.parametrize("rule", forecaster.BASE_RATIO_RULES)
def test_n01_band_is_symmetric_past_error_quantile(rule):
    quarterly, actuals = _tables(RATIOS)
    result = forecaster.estimate_revenue(quarterly, actuals, "2027Q1", ratio_rule=rule)
    errors = [abs(e) for e in _manual_errors(RATIOS, rule)]
    expected_h = float(pd.Series(errors).quantile(forecaster.BAND_COVERAGE))  # pandas 기본 = 선형 보간
    assert result["band_method"] == forecaster.BAND_METHOD_PAST_ERROR
    assert result["band_error_count"] == len(errors) == 4
    assert result["band_half_width_pct"] == pytest.approx(expected_h * 100)
    assert result["lower_krw"] == pytest.approx(result["estimate_krw"] * (1 - expected_h))
    assert result["upper_krw"] == pytest.approx(result["estimate_krw"] * (1 + expected_h))


def test_n02_few_errors_fall_back_to_ratio_range():
    ratios = RATIOS[:forecaster.RATIO_WINDOW + forecaster.BAND_MIN_ERRORS - 1]  # 채점 분기 2개
    quarterly, actuals = _tables(ratios)
    result = forecaster.estimate_revenue(quarterly, actuals, "2026Q3", ratio_rule="avg")
    window = ratios[-forecaster.RATIO_WINDOW:]
    assert result["band_method"] == forecaster.BAND_METHOD_RATIO_RANGE
    assert result["band_error_count"] == forecaster.BAND_MIN_ERRORS - 1
    assert result["band_half_width_pct"] is None
    assert result["lower_krw"] == pytest.approx(EXPORT * min(window) * FX)
    assert result["upper_krw"] == pytest.approx(EXPORT * max(window) * FX)


@pytest.mark.parametrize("rule", forecaster.RATIO_RULES)
def test_n03_old_range_kept_for_comparison(rule):
    quarterly, actuals = _tables(RATIOS)
    result = forecaster.estimate_revenue(quarterly, actuals, "2027Q1", ratio_rule=rule)
    window = RATIOS[-forecaster.RATIO_WINDOW:] + [result["ratio_used"]]
    assert result["ratio_lower_krw"] == pytest.approx(EXPORT * min(window) * FX)
    assert result["ratio_upper_krw"] == pytest.approx(EXPORT * max(window) * FX)
    assert result["lower_krw"] <= result["estimate_krw"] <= result["upper_krw"]


def test_n04_auto_errors_use_rule_chosen_at_each_point():
    quarterly, actuals = _tables(RATIOS)
    base = quarterly.merge(actuals, on="quarter").sort_values("quarter")
    errors = forecaster._past_relative_errors(base, forecaster.RATIO_RULE_AUTO, 3, None)
    expected = []
    for index in range(forecaster.RATIO_WINDOW, len(RATIOS)):
        rule = forecaster._select_ratio_rule(base.iloc[:index])
        window = RATIOS[index - forecaster.RATIO_WINDOW:index]
        expected.append(RATIOS[index] / forecaster._apply_ratio_rule(window, rule) - 1)
    assert errors == pytest.approx(expected)


def test_n05_partial_quarter_band_includes_fill_error():
    """과거 분기의 첫 달 비중이 1/3에서 벗어나 있으면 1개월 시점 범위가 3개월 기준 범위보다 넓어진다."""
    shares = {"2026Q1": 0.25, "2026Q2": 0.40, "2026Q3": 0.28, "2026Q4": 0.38}
    quarterly, actuals = _tables(RATIOS, target_months=1, target_export=EXPORT / 3)
    monthly = _monthly(quarterly["quarter"].tolist(), shares, "2027Q1", 1)
    with_fill = forecaster.estimate_revenue(quarterly, actuals, "2027Q1", ratio_rule="avg", exports_df=monthly)
    ratio_only = forecaster.estimate_revenue(quarterly, actuals, "2027Q1", ratio_rule="avg")
    assert with_fill["estimate_krw"] == pytest.approx(ratio_only["estimate_krw"])
    assert with_fill["band_error_count"] == ratio_only["band_error_count"] == 4
    expected = []
    for index, quarter in zip(range(forecaster.RATIO_WINDOW, len(RATIOS)), ["2026Q1", "2026Q2", "2026Q3", "2026Q4"]):
        estimate = forecaster._apply_ratio_rule(RATIOS[index - forecaster.RATIO_WINDOW:index], "avg")
        fill = shares[quarter] * 3
        expected.append(abs(RATIOS[index] / (estimate * fill) - 1))
    expected_h = float(pd.Series(expected).quantile(forecaster.BAND_COVERAGE))
    assert with_fill["band_half_width_pct"] == pytest.approx(expected_h * 100)
    assert with_fill["band_half_width_pct"] > ratio_only["band_half_width_pct"]


def test_n06_fill_factor_needs_both_regions_and_three_months():
    monthly = forecaster._complete_monthly_exports(pd.DataFrame(
        [
            {"ym": "2026-01", "region": "이천시", "export_usd": 1.0},
            {"ym": "2026-01", "region": "청주시", "export_usd": 1.0},
            {"ym": "2026-02", "region": "이천시", "export_usd": 2.0},
            {"ym": "2026-02", "region": "청주시", "export_usd": 2.0},
            {"ym": "2026-03", "region": "이천시", "export_usd": 3.0},
            {"ym": "2026-03", "region": "청주시", "export_usd": 3.0},
            {"ym": "2026-04", "region": "이천시", "export_usd": 1.0},  # 청주 없음 -> 그 달은 빼므로 2026Q2는 3개월이 안 됨
            {"ym": "2026-05", "region": "이천시", "export_usd": 1.0},
            {"ym": "2026-05", "region": "청주시", "export_usd": 1.0},
            {"ym": "2026-06", "region": "이천시", "export_usd": 1.0},
            {"ym": "2026-06", "region": "청주시", "export_usd": 1.0},
        ]
    ))
    assert forecaster._fill_factor(monthly, "2026Q1", 1) == pytest.approx(2.0 * 3 / 12.0)
    assert forecaster._fill_factor(monthly, "2026Q1", 2) == pytest.approx(6.0 * 3 / 2 / 12.0)
    assert forecaster._fill_factor(monthly, "2026Q2", 1) is None


def test_n07_band_ignores_future_actuals():
    quarterly, actuals = _tables(RATIOS)
    future = pd.concat(
        [actuals, pd.DataFrame({"quarter": ["2027Q1"], "revenue_krw": [9e15], "announced_date": ["2027-04-25"]})],
        ignore_index=True,
    )
    base = forecaster.estimate_revenue(quarterly, actuals, "2027Q1")
    with_future = forecaster.estimate_revenue(quarterly, future, "2027Q1")
    assert base == with_future


def test_b04_new_band_not_worse_on_sample():
    """샘플 자료(2025Q1~2026Q3, t3, auto): 새 범위가 예전보다 적중이 적지 않고 평균 폭이 30%p 이하."""
    exports, fx, actuals = bt.load_inputs(Path(bt.ROOT) / "samples" / "exports_normal.csv")
    table = bt.run_backtest(exports, fx, actuals, forecaster.RATIO_RULE_AUTO)
    new = bt.summarize_band(table)
    old = bt.summarize_band(table, lower="ratio_lower_krw", upper="ratio_upper_krw")
    assert new["n"] == old["n"] > 0
    assert new["hits"] >= old["hits"]
    assert new["mean_width_pctp"] <= 30.0
