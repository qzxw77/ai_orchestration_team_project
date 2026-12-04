from copy import deepcopy
from decimal import Decimal

import pytest

from hynix_nowcast.consensus import compare_actual, compare_consensus, normalize_consensus


def _consensus(**overrides):
    values = {
        "stock_code": "000660",
        "target_quarter": "2026Q4",
        "revenue_value": "100",
        "revenue_unit": "KRW_TRILLION",
        "accounting_basis": "consolidated",
        "source_url": "https://example.com/consensus",
        "checked_on": "2026-12-03",
        "source_as_of": "2026-12-01",
    }
    values.update(overrides)
    return normalize_consensus(**values)


def _actual(**overrides):
    values = {
        "stock_code": "000660",
        "target_quarter": "2026Q4",
        "revenue_value": "100",
        "revenue_unit": "KRW_TRILLION",
        "accounting_basis": "consolidated",
        "source_url": "https://example.com/actual",
        "checked_on": "2026-12-03",
        "source_as_of": None,
        "is_estimate": False,
        "data_type": "actual",
        "estimate_marker": "A",
    }
    values.update(overrides)
    return normalize_consensus(**values)


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        ("123", "KRW", Decimal("123")),
        ("1,234.5", "KRW_100M", Decimal("123450000000")),
        ("0.25", "KRW_TRILLION", Decimal("250000000000")),
    ],
)
def test_normalize_converts_supported_units_to_krw(value, unit, expected):
    result = _consensus(revenue_value=value, revenue_unit=unit)

    assert result["revenue_krw"] == expected
    assert isinstance(result["revenue_krw"], Decimal)


@pytest.mark.parametrize("unit", ["dollars", "", None, []])
def test_normalize_rejects_unsupported_or_invalid_units(unit):
    with pytest.raises(ValueError, match="revenue_unit"):
        _consensus(revenue_unit=unit)


@pytest.mark.parametrize(
    "value",
    ["", " ", "0", "-1", "NaN", "Infinity", "-Infinity", "1,23", "1e3", True, 1],
)
def test_normalize_rejects_invalid_revenue_values(value):
    with pytest.raises(ValueError):
        _consensus(revenue_value=value)


@pytest.mark.parametrize("stock_code", ["660", "1234567", "１２３４５６", " 000660", 660])
def test_normalize_rejects_invalid_stock_codes(stock_code):
    with pytest.raises(ValueError, match="stock_code"):
        _consensus(stock_code=stock_code)


@pytest.mark.parametrize("quarter", ["2026", "2026FY", "2026Q5", "26Q4", "2026q4"])
def test_normalize_rejects_non_quarter_periods(quarter):
    with pytest.raises(ValueError, match="target_quarter"):
        _consensus(target_quarter=quarter)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("checked_on", "2026-02-30"),
        ("checked_on", "2026-2-03"),
        ("checked_on", "2026-12-03T00:00:00"),
        ("source_as_of", "2026-02-30"),
    ],
)
def test_normalize_rejects_invalid_dates(field, value):
    with pytest.raises(ValueError, match=field):
        _consensus(**{field: value})


@pytest.mark.parametrize("basis", ["unknown_value", "", None, []])
def test_normalize_rejects_unsupported_accounting_bases(basis):
    with pytest.raises(ValueError, match="accounting_basis"):
        _consensus(accounting_basis=basis)


@pytest.mark.parametrize(
    "source_url",
    ["", "example.com", "ftp://example.com/report", "https://example.com/a b", "https://example.com:bad"],
)
def test_normalize_rejects_non_http_or_malformed_urls(source_url):
    with pytest.raises(ValueError, match="source_url"):
        _consensus(source_url=source_url)


def test_normalize_preserves_unknown_source_date_and_warns():
    result = _consensus(checked_on="2026-12-03", source_as_of=None)

    assert result["checked_on"] == "2026-12-03"
    assert result["source_as_of"] is None
    assert "source_as_of_unknown" in result["warnings"]


def test_normalize_rejects_source_date_after_checked_date():
    with pytest.raises(ValueError, match="source_as_of는 checked_on보다 늦을 수 없습니다"):
        _consensus(checked_on="2026-12-03", source_as_of="2026-12-04")


def test_normalize_keeps_leading_zero_and_marks_unknown_accounting_basis():
    result = _consensus(stock_code="000660", accounting_basis="unknown")

    assert result["stock_code"] == "000660"
    assert "accounting_basis_unknown" in result["warnings"]


@pytest.mark.parametrize(
    ("forecast_value", "expected_difference", "expected_gap", "direction"),
    [
        (Decimal("120000000000000"), Decimal("20000000000000"), Decimal("20"), "above"),
        (Decimal("80000000000000"), Decimal("-20000000000000"), Decimal("-20"), "below"),
        (Decimal("100000000000000"), Decimal("0"), Decimal("0"), "equal"),
    ],
)
def test_compare_calculates_difference_gap_and_direction(
    forecast_value, expected_difference, expected_gap, direction
):
    result = compare_consensus(
        {"status": "ok", "quarter": "2026Q4", "estimate_krw": forecast_value},
        _consensus(),
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "ok"
    assert result["difference_krw"] == expected_difference
    assert result["gap_pct"] == expected_gap
    assert result["direction"] == direction


def test_compare_without_consensus_is_unavailable_without_zero_fallback():
    result = compare_consensus(
        {"status": "ok", "quarter": "2026Q4", "estimate_krw": 100},
        None,
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "unavailable"
    assert result["reasons"] == ["consensus_missing"]
    assert result["difference_krw"] is None
    assert result["gap_pct"] is None
    assert result["direction"] is None


def test_compare_marks_non_ok_forecast_unavailable():
    result = compare_consensus(
        {"status": "no_data", "quarter": "2026Q4", "estimate_krw": None},
        _consensus(),
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "unavailable"
    assert result["reasons"] == ["forecast_not_ok"]
    assert result["difference_krw"] is None


@pytest.mark.parametrize(
    ("forecast", "consensus_overrides", "stock_code", "basis", "reason"),
    [
        ({"status": "ok", "quarter": "2026Q4", "estimate_krw": 100}, {}, "000001", "consolidated", "stock_code_mismatch"),
        ({"status": "ok", "quarter": "2026Q3", "estimate_krw": 100}, {}, "000660", "consolidated", "quarter_mismatch"),
        ({"status": "ok", "quarter": "2026Q4", "estimate_krw": 100}, {"accounting_basis": "separate"}, "000660", "consolidated", "accounting_basis_mismatch"),
        ({"status": "ok", "quarter": "2026Q4", "estimate_krw": 100}, {}, "000660", "unknown", "accounting_basis_unknown"),
        ({"status": "ok", "quarter": "2026Q4", "estimate_krw": 100}, {"is_estimate": False, "data_type": "actual", "estimate_marker": "A"}, "000660", "consolidated", "consensus_not_estimate"),
    ],
)
def test_compare_blocks_incompatible_inputs(forecast, consensus_overrides, stock_code, basis, reason):
    result = compare_consensus(
        forecast,
        _consensus(**consensus_overrides),
        forecast_stock_code=stock_code,
        forecast_accounting_basis=basis,
    )

    assert result["status"] == "not_comparable"
    assert reason in result["reasons"]
    assert result["difference_krw"] is None
    assert result["gap_pct"] is None
    assert result["direction"] is None


@pytest.mark.parametrize("estimate", [None, 0, -1, float("nan"), float("inf"), True, "bad"])
def test_compare_rejects_invalid_forecast_revenue(estimate):
    result = compare_consensus(
        {"status": "ok", "quarter": "2026Q4", "estimate_krw": estimate},
        _consensus(),
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "not_comparable"
    assert "forecast_revenue_invalid" in result["reasons"]
    assert result["gap_pct"] is None


@pytest.mark.parametrize("revenue", [None, 0, -1, Decimal("NaN"), Decimal("Infinity"), True, "bad"])
def test_compare_rejects_invalid_consensus_revenue(revenue):
    consensus = _consensus()
    consensus["revenue_krw"] = revenue

    result = compare_consensus(
        {"status": "ok", "quarter": "2026Q4", "estimate_krw": 100},
        consensus,
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "not_comparable"
    assert "consensus_revenue_invalid" in result["reasons"]
    assert result["difference_krw"] is None
    assert result["gap_pct"] is None


def test_compare_does_not_mutate_inputs_and_propagates_warnings():
    forecast = {"status": "ok", "quarter": "2026Q4", "estimate_krw": 100}
    consensus = _consensus(source_as_of=None)
    forecast_before = deepcopy(forecast)
    consensus_before = deepcopy(consensus)

    result = compare_consensus(
        forecast,
        consensus,
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert forecast == forecast_before
    assert consensus == consensus_before
    assert "source_as_of_unknown" in result["warnings"]


def test_annual_period_is_rejected_instead_of_converted_to_quarter():
    with pytest.raises(ValueError, match="target_quarter"):
        _consensus(target_quarter="2026")


def test_data_type_marker_and_estimate_flag_must_agree():
    with pytest.raises(ValueError, match="is_estimate"):
        _consensus(data_type="actual")
    with pytest.raises(ValueError, match="estimate_marker"):
        _actual(estimate_marker="E")
    with pytest.raises(ValueError, match="actual 자료"):
        _actual(estimate_marker=None)


def test_actual_record_is_rejected_from_consensus_comparison():
    result = compare_consensus(
        {"status": "ok", "quarter": "2026Q4", "estimate_krw": Decimal("120000000000000")},
        _actual(),
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "not_comparable"
    assert "consensus_record_type_mismatch" in result["reasons"]
    assert result["difference_krw"] is None


@pytest.mark.parametrize(
    ("prediction", "expected_difference", "expected_pct", "direction"),
    [
        ("120000000000000", "20000000000000", "20", "over"),
        ("80000000000000", "-20000000000000", "-20", "under"),
        ("100000000000000", "0", "0", "equal"),
    ],
)
def test_compare_actual_calculates_signed_absolute_and_direction(
    prediction, expected_difference, expected_pct, direction
):
    result = compare_actual(
        {"status": "ok", "quarter": "2026Q4", "estimate_krw": Decimal(prediction)},
        _actual(),
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "ok"
    assert result["difference_krw"] == Decimal(expected_difference)
    assert result["error_pct"] == Decimal(expected_pct)
    assert result["absolute_error_krw"] == abs(Decimal(expected_difference))
    assert result["absolute_error_pct"] == abs(Decimal(expected_pct))
    assert result["direction"] == direction


@pytest.mark.parametrize(
    ("forecast", "actual", "stock_code", "basis", "reason"),
    [
        ({"status": "ok", "quarter": "2026Q4", "estimate_krw": 120}, _actual(), "000001", "consolidated", "stock_code_mismatch"),
        ({"status": "ok", "quarter": "2026Q3", "estimate_krw": 120}, _actual(), "000660", "consolidated", "quarter_mismatch"),
        ({"status": "ok", "quarter": "2026Q4", "estimate_krw": 120}, _actual(accounting_basis="separate"), "000660", "consolidated", "accounting_basis_mismatch"),
        ({"status": "ok", "quarter": "2026Q4", "estimate_krw": 120}, _actual(), "000660", "unknown", "accounting_basis_unknown"),
    ],
)
def test_compare_actual_rejects_mismatched_comparison_inputs(
    forecast, actual, stock_code, basis, reason
):
    result = compare_actual(
        forecast,
        actual,
        forecast_stock_code=stock_code,
        forecast_accounting_basis=basis,
    )

    assert result["status"] == "not_comparable"
    assert reason in result["reasons"]
    assert result["difference_krw"] is None
    assert result["error_pct"] is None


@pytest.mark.parametrize("value", [None, 0, -1, "bad", True])
def test_compare_actual_rejects_invalid_actual_amount(value):
    actual = _actual()
    actual["revenue_krw"] = value
    result = compare_actual(
        {"status": "ok", "quarter": "2026Q4", "estimate_krw": 120},
        actual,
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "not_comparable"
    assert "actual_revenue_invalid" in result["reasons"]
    assert result["difference_krw"] is None


def test_compare_actual_missing_forecast_is_unavailable_without_zero_fallback():
    result = compare_actual(
        {"status": "no_data", "quarter": "2026Q4", "estimate_krw": None},
        _actual(),
        forecast_stock_code="000660",
        forecast_accounting_basis="consolidated",
    )

    assert result["status"] == "unavailable"
    assert result["difference_krw"] is None
    assert result["error_pct"] is None
