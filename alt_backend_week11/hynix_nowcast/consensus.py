"""수동 입력한 분기 매출 컨센서스를 검증하고 ALT 예측과 비교한다."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit


_STOCK_CODE_PATTERN = re.compile(r"[0-9]{6}")
_QUARTER_PATTERN = re.compile(r"[0-9]{4}Q[1-4]")
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_AMOUNT_PATTERN = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?")
_UNIT_MULTIPLIERS = {
    "KRW": Decimal("1"),
    "KRW_100M": Decimal("100000000"),
    "KRW_TRILLION": Decimal("1000000000000"),
}
_ACCOUNTING_BASES = {"consolidated", "separate", "unknown"}
_DATA_TYPES = {"consensus", "actual"}


def normalize_consensus(
    *,
    stock_code: str,
    target_quarter: str,
    revenue_value: str,
    revenue_unit: str,
    accounting_basis: str,
    source_url: str,
    checked_on: str,
    source_name: str = "네이버 증권",
    provider_name: str | None = None,
    source_as_of: str | None = None,
    is_estimate: bool = True,
    data_type: str = "consensus",
    estimate_marker: str | None = None,
    collected_at: str | None = None,
) -> dict:
    """분기 매출 자료의 공통 필드를 검증하고 원화 기준으로 변환한다."""
    if not isinstance(stock_code, str) or not _STOCK_CODE_PATTERN.fullmatch(stock_code):
        raise ValueError("stock_code는 앞자리 0을 보존한 6자리 문자열이어야 합니다.")
    if not isinstance(target_quarter, str) or not _QUARTER_PATTERN.fullmatch(target_quarter):
        raise ValueError("target_quarter는 YYYYQn 형식이어야 합니다.")

    revenue_krw = _parse_revenue(revenue_value, revenue_unit)
    if not isinstance(accounting_basis, str) or accounting_basis not in _ACCOUNTING_BASES:
        raise ValueError("accounting_basis는 consolidated, separate, unknown 중 하나여야 합니다.")

    checked_on = _validate_date(checked_on, "checked_on")
    if source_as_of is not None:
        source_as_of = _validate_date(source_as_of, "source_as_of")
        if date.fromisoformat(source_as_of) > date.fromisoformat(checked_on):
            raise ValueError("source_as_of는 checked_on보다 늦을 수 없습니다.")

    source_url = _validate_source_url(source_url)
    source_name = _required_text(source_name, "source_name")
    if provider_name is not None:
        provider_name = _required_text(provider_name, "provider_name")
    if not isinstance(is_estimate, bool):
        raise ValueError("is_estimate는 bool이어야 합니다.")
    if not isinstance(data_type, str) or data_type not in _DATA_TYPES:
        raise ValueError("data_type은 consensus 또는 actual이어야 합니다.")
    expected_estimate = data_type == "consensus"
    if is_estimate is not expected_estimate:
        raise ValueError("data_type과 is_estimate가 일치하지 않습니다.")
    expected_marker = "E" if expected_estimate else "A"
    if data_type == "actual" and estimate_marker is None:
        raise ValueError("actual 자료에는 원문 estimate_marker A가 필요합니다.")
    if estimate_marker is not None and estimate_marker != expected_marker:
        raise ValueError("estimate_marker가 data_type과 일치하지 않습니다.")
    if collected_at is not None:
        collected_at = _validate_collected_at(collected_at)

    warnings = []
    if accounting_basis == "unknown":
        warnings.append("accounting_basis_unknown")
    if source_as_of is None:
        warnings.append("source_as_of_unknown")

    return {
        "stock_code": stock_code,
        "target_quarter": target_quarter,
        "revenue_krw": revenue_krw,
        "accounting_basis": accounting_basis,
        "source_name": source_name,
        "provider_name": provider_name,
        "source_url": source_url,
        "checked_on": checked_on,
        "source_as_of": source_as_of,
        "is_estimate": is_estimate,
        "data_type": data_type,
        "estimate_marker": estimate_marker,
        "collected_at": collected_at,
        "warnings": warnings,
    }


def compare_consensus(
    forecast: dict,
    consensus: dict | None,
    *,
    forecast_stock_code: str,
    forecast_accounting_basis: str,
) -> dict:
    """ALT 분기 매출 예측과 동일 분기의 시장 컨센서스를 비교한다."""
    alt_revenue = _positive_decimal(forecast.get("estimate_krw")) if isinstance(forecast, dict) else None
    consensus_revenue = (
        _positive_decimal(consensus.get("revenue_krw")) if isinstance(consensus, dict) else None
    )
    warnings = _consensus_warnings(consensus)
    reasons = []

    if consensus is None:
        return _comparison_result(
            "unavailable", ["consensus_missing"], warnings, alt_revenue, consensus_revenue
        )
    if not isinstance(forecast, dict):
        return _comparison_result(
            "unavailable", ["forecast_invalid"], warnings, alt_revenue, consensus_revenue
        )
    if forecast.get("status") != "ok":
        return _comparison_result(
            "unavailable", ["forecast_not_ok"], warnings, alt_revenue, consensus_revenue
        )
    if not isinstance(consensus, dict):
        return _comparison_result(
            "not_comparable", ["consensus_invalid"], warnings, alt_revenue, consensus_revenue
        )

    if consensus.get("data_type", "consensus") != "consensus":
        reasons.append("consensus_record_type_mismatch")
    if consensus.get("estimate_marker") == "A":
        reasons.append("consensus_not_estimate")
    if forecast_stock_code != consensus.get("stock_code"):
        reasons.append("stock_code_mismatch")
    if forecast.get("quarter") != consensus.get("target_quarter"):
        reasons.append("quarter_mismatch")
    consensus_basis = consensus.get("accounting_basis")
    if (
        not isinstance(forecast_accounting_basis, str)
        or forecast_accounting_basis not in _ACCOUNTING_BASES - {"unknown"}
        or not isinstance(consensus_basis, str)
        or consensus_basis not in _ACCOUNTING_BASES - {"unknown"}
    ):
        reasons.append("accounting_basis_unknown")
    elif forecast_accounting_basis != consensus_basis:
        reasons.append("accounting_basis_mismatch")
    if consensus.get("is_estimate") is not True:
        if "consensus_not_estimate" not in reasons:
            reasons.append("consensus_not_estimate")
    if alt_revenue is None:
        reasons.append("forecast_revenue_invalid")
    if consensus_revenue is None:
        reasons.append("consensus_revenue_invalid")

    if reasons:
        return _comparison_result(
            "not_comparable", reasons, warnings, alt_revenue, consensus_revenue
        )

    difference = alt_revenue - consensus_revenue
    gap_pct = difference / consensus_revenue * Decimal("100")
    direction = "above" if difference > 0 else "below" if difference < 0 else "equal"
    return {
        "status": "ok",
        "alt_revenue_krw": alt_revenue,
        "consensus_revenue_krw": consensus_revenue,
        "difference_krw": difference,
        "gap_pct": gap_pct,
        "direction": direction,
        "reasons": [],
        "warnings": warnings,
    }


def compare_actual(
    forecast: dict,
    actual: dict | None,
    *,
    forecast_stock_code: str,
    forecast_accounting_basis: str,
) -> dict:
    """ALT 예측을 같은 분기의 원문 확정 실적(A)과 비교한다."""
    forecast_revenue = (
        _positive_decimal(forecast.get("estimate_krw"))
        if isinstance(forecast, dict)
        else None
    )
    actual_revenue = (
        _positive_decimal(actual.get("revenue_krw"))
        if isinstance(actual, dict)
        else None
    )
    reasons = []

    if actual is None:
        return _actual_comparison_result(
            "unavailable", ["actual_missing"], forecast_revenue, actual_revenue
        )
    if not isinstance(forecast, dict):
        return _actual_comparison_result(
            "unavailable", ["forecast_invalid"], forecast_revenue, actual_revenue
        )
    if forecast.get("status") != "ok":
        return _actual_comparison_result(
            "unavailable", ["forecast_not_ok"], forecast_revenue, actual_revenue
        )
    if not isinstance(actual, dict):
        return _actual_comparison_result(
            "not_comparable", ["actual_invalid"], forecast_revenue, actual_revenue
        )

    if forecast_stock_code != actual.get("stock_code"):
        reasons.append("stock_code_mismatch")
    if forecast.get("quarter") != actual.get("target_quarter"):
        reasons.append("quarter_mismatch")
    actual_basis = actual.get("accounting_basis")
    if (
        not isinstance(forecast_accounting_basis, str)
        or forecast_accounting_basis not in _ACCOUNTING_BASES - {"unknown"}
        or not isinstance(actual_basis, str)
        or actual_basis not in _ACCOUNTING_BASES - {"unknown"}
    ):
        reasons.append("accounting_basis_unknown")
    elif forecast_accounting_basis != actual_basis:
        reasons.append("accounting_basis_mismatch")
    if (
        actual.get("data_type") != "actual"
        or actual.get("estimate_marker") != "A"
        or actual.get("is_estimate") is not False
    ):
        reasons.append("actual_record_type_mismatch")
    if forecast_revenue is None:
        reasons.append("forecast_revenue_invalid")
    if actual_revenue is None:
        reasons.append("actual_revenue_invalid")

    if reasons:
        return _actual_comparison_result(
            "not_comparable", reasons, forecast_revenue, actual_revenue
        )

    difference = forecast_revenue - actual_revenue
    error_pct = difference / actual_revenue * Decimal("100")
    return {
        "status": "ok",
        "forecast_revenue_krw": forecast_revenue,
        "actual_revenue_krw": actual_revenue,
        "difference_krw": difference,
        "error_pct": error_pct,
        "absolute_error_krw": abs(difference),
        "absolute_error_pct": abs(error_pct),
        "direction": "over" if difference > 0 else "under" if difference < 0 else "equal",
        "reasons": [],
    }


def _parse_revenue(value: object, unit: str) -> Decimal:
    if not isinstance(unit, str) or unit not in _UNIT_MULTIPLIERS:
        raise ValueError("revenue_unit은 KRW, KRW_100M, KRW_TRILLION 중 하나여야 합니다.")
    if not isinstance(value, str):
        raise ValueError("revenue_value는 양수 금액 문자열이어야 합니다.")

    normalized = value.strip()
    if not _AMOUNT_PATTERN.fullmatch(normalized):
        raise ValueError("revenue_value는 쉼표를 허용하는 유효한 양수 금액이어야 합니다.")
    try:
        amount = Decimal(normalized.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError("revenue_value를 금액으로 해석할 수 없습니다.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("revenue_value는 유한한 양수여야 합니다.")
    return amount * _UNIT_MULTIPLIERS[unit]


def _validate_date(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name}는 YYYY-MM-DD 형식이어야 합니다.")
    normalized = value.strip()
    if not _DATE_PATTERN.fullmatch(normalized):
        raise ValueError(f"{field_name}는 YYYY-MM-DD 형식이어야 합니다.")
    try:
        date.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"{field_name}는 유효한 날짜여야 합니다.") from exc
    return normalized


def _validate_collected_at(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("collected_at은 시간대가 포함된 ISO 시각이어야 합니다.")
    normalized = value.strip()
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError("collected_at은 시간대가 포함된 ISO 시각이어야 합니다.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("collected_at에는 시간대가 포함되어야 합니다.")
    return normalized


def _validate_source_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("source_url은 http 또는 https URL이어야 합니다.")
    normalized = value.strip()
    if any(character.isspace() for character in normalized):
        raise ValueError("source_url은 공백이 없는 http 또는 https URL이어야 합니다.")
    try:
        parsed = urlsplit(normalized)
        parsed.port
    except ValueError as exc:
        raise ValueError("source_url 형식이 올바르지 않습니다.") from exc
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("source_url은 호스트가 포함된 http 또는 https URL이어야 합니다.")
    return normalized


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name}은 비어 있지 않은 문자열이어야 합니다.")
    return value.strip()


def _positive_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float, str)):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def _consensus_warnings(consensus: object) -> list[str]:
    if not isinstance(consensus, dict):
        return []
    raw_warnings = consensus.get("warnings")
    warnings = [warning for warning in raw_warnings if isinstance(warning, str)] if isinstance(raw_warnings, list) else []
    if consensus.get("source_as_of") is None and "source_as_of_unknown" not in warnings:
        warnings.append("source_as_of_unknown")
    return warnings


def _comparison_result(
    status: str,
    reasons: list[str],
    warnings: list[str],
    alt_revenue: Decimal | None,
    consensus_revenue: Decimal | None,
) -> dict:
    return {
        "status": status,
        "alt_revenue_krw": alt_revenue,
        "consensus_revenue_krw": consensus_revenue,
        "difference_krw": None,
        "gap_pct": None,
        "direction": None,
        "reasons": reasons,
        "warnings": warnings,
    }


def _actual_comparison_result(
    status: str,
    reasons: list[str],
    forecast_revenue: Decimal | None,
    actual_revenue: Decimal | None,
) -> dict:
    return {
        "status": status,
        "forecast_revenue_krw": forecast_revenue,
        "actual_revenue_krw": actual_revenue,
        "difference_krw": None,
        "error_pct": None,
        "absolute_error_krw": None,
        "absolute_error_pct": None,
        "direction": None,
        "reasons": reasons,
    }
