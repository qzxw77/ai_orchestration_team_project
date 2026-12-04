import json
import sys
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hynix_nowcast import llm_module


FORECAST = {
    "status": "ok",
    "quarter": "2026Q4",
    "estimate_krw": Decimal("120000000000000"),
    "lower_krw": Decimal("100000000000000"),
    "upper_krw": Decimal("140000000000000"),
    "qoq_change_pct": Decimal("5"),
    "months_available": 2,
    "ratio_used": Decimal("1.234"),
}
ANOMALY = {"yoy_pct": Decimal("-2.5"), "reason": "정상"}
CONSISTENCY = {"status": "일치"}


def _comparison(
    *,
    alt=Decimal("120000000000000"),
    consensus=Decimal("100000000000000"),
    difference=None,
    gap=None,
    direction=None,
):
    calculated_difference = alt - consensus
    if difference is None:
        difference = calculated_difference
    if gap is None:
        gap = calculated_difference / consensus * Decimal("100")
    if direction is None:
        direction = (
            "above"
            if calculated_difference > 0
            else "below"
            if calculated_difference < 0
            else "equal"
        )
    return {
        "status": "ok",
        "alt_revenue_krw": alt,
        "consensus_revenue_krw": consensus,
        "difference_krw": difference,
        "gap_pct": gap,
        "direction": direction,
        "reasons": [],
        "warnings": [],
    }


def _valid_response():
    return json.dumps(
        {
            "sentences": [
                "ALT 예측은 수출 자료를 바탕으로 계산했습니다.",
                "추정에는 최근 수출 자료와 과거 매출 비율을 반영했습니다.",
                "남은 달 자료에 따라 예측이 달라질 수 있습니다.",
            ]
        },
        ensure_ascii=False,
    )


def _call_result(text, **overrides):
    result = {
        "text": text,
        "llm_status": "ok",
        "llm_message": "",
        "retryable": False,
        "usage": {"input_tokens": 23, "output_tokens": 17},
    }
    result.update(overrides)
    return result


@pytest.mark.parametrize(
    ("comparison", "expected_difference", "expected_gap", "expected_direction"),
    [
        (_comparison(), "+20.0조 원", "+20.0%", "높은"),
        (
            _comparison(
                alt=Decimal("80000000000000"),
            ),
            "-20.0조 원",
            "-20.0%",
            "낮은",
        ),
        (
            _comparison(alt=Decimal("100000000000000")),
            "+0.0조 원",
            "+0.0%",
            "동일",
        ),
    ],
)
def test_build_brief_facts_formats_decimal_comparison_values(
    comparison, expected_difference, expected_gap, expected_direction
):
    facts = llm_module.build_brief_facts(
        {**FORECAST, "estimate_krw": comparison["alt_revenue_krw"]},
        ANOMALY,
        CONSISTENCY,
        consensus_comparison=comparison,
    )

    expected_estimate = comparison["alt_revenue_krw"] / Decimal("1000000000000")
    assert facts["estimate"] == f"{expected_estimate:.1f}조 원"
    assert facts["consensus_status"] == "비교 가능"
    assert facts["consensus_revenue"] == "100.0조 원"
    assert facts["consensus_difference"] == expected_difference
    assert facts["consensus_gap"] == expected_gap
    assert facts["consensus_direction"] == expected_direction
    assert json.loads(json.dumps(facts, ensure_ascii=False)) == facts


def test_build_brief_facts_preserves_old_keys_and_old_call_shape():
    facts = llm_module.build_brief_facts(FORECAST, ANOMALY, CONSISTENCY)

    assert {
        "quarter",
        "estimate",
        "range",
        "qoq",
        "months",
        "ratio",
        "export_yoy",
        "anomaly",
        "consistency",
    }.issubset(facts)
    assert facts["consensus_status"] == "미입력"
    assert facts["consensus_reason"] == ""


def test_comparison_unavailable_values_stay_unavailable_and_reason_is_localized():
    comparison = {
        "status": "not_comparable",
        "consensus_revenue_krw": Decimal("100000000000000"),
        "difference_krw": None,
        "gap_pct": None,
        "direction": None,
        "reasons": ["accounting_basis_unknown"],
    }

    facts = llm_module.build_brief_facts(
        FORECAST, ANOMALY, CONSISTENCY, consensus_comparison=comparison
    )

    assert facts["consensus_status"] == "비교 불가"
    assert facts["consensus_revenue"] == "100.0조 원"
    assert facts["consensus_difference"] == "확인 불가"
    assert facts["consensus_gap"] == "확인 불가"
    assert facts["consensus_direction"] == "확인 불가"
    assert facts["consensus_reason"] == "회계 기준 확인 불가"
    assert "accounting_basis_unknown" not in facts["consensus_reason"]


def test_inconsistent_comparison_calculation_is_blocked():
    comparison = _comparison(difference=Decimal("1"))

    facts = llm_module.build_brief_facts(
        FORECAST, ANOMALY, CONSISTENCY, consensus_comparison=comparison
    )

    assert facts["consensus_status"] == "비교 불가"
    assert facts["consensus_difference"] == "확인 불가"
    assert facts["consensus_gap"] == "확인 불가"
    assert facts["consensus_reason"] == "비교 결과 수치가 유효하지 않음"


@pytest.mark.parametrize(
    ("comparison", "expected_status", "expected_reason"),
    [
        (None, "미입력", ""),
        (
            {
                "status": "unavailable",
                "reasons": ["consensus_missing"],
                "difference_krw": None,
                "gap_pct": None,
            },
            "미입력",
            "",
        ),
    ],
)
def test_missing_consensus_is_not_reported_as_an_error(comparison, expected_status, expected_reason):
    facts = llm_module.build_brief_facts(
        FORECAST, ANOMALY, CONSISTENCY, consensus_comparison=comparison
    )

    assert facts["consensus_status"] == expected_status
    assert facts["consensus_reason"] == expected_reason


def test_generate_brief_detail_keeps_success_metadata_and_passes_formatted_facts(monkeypatch):
    prompts = []

    def fake_call(prompt):
        prompts.append(prompt)
        return _call_result(_valid_response())

    monkeypatch.setattr(llm_module, "_call_llm_with_metadata", fake_call)
    detail = llm_module.generate_brief_detail(
        FORECAST,
        ANOMALY,
        CONSISTENCY,
        consensus_comparison=_comparison(),
    )

    supplied_facts = json.loads(prompts[0].split(f"{llm_module.BRIEF_MARKER}\n", 1)[1])
    assert "consensus_revenue" not in supplied_facts
    assert "consensus_difference" not in supplied_facts
    assert detail["llm_status"] == "ok"
    assert detail["llm_message"] == ""
    assert detail["retryable"] is False
    assert detail["used_fallback"] is False
    assert detail["usage"] == {"input_tokens": 23, "output_tokens": 17}
    assert "예상 매출 간 차이는 +20.0조 원" in detail["brief"]
    assert "괴리율은 +20.0%입니다." in detail["brief"]
    assert "보다 높으며" in detail["brief"]
    assert len(detail["brief"].split(". ")) == 4
    assert "100.0조 원" not in prompts[0]


def test_generate_brief_three_positional_arguments_remain_compatible(monkeypatch):
    monkeypatch.setattr(
        llm_module, "_call_llm_with_metadata", Mock(return_value=_call_result(_valid_response()))
    )

    brief = llm_module.generate_brief(FORECAST, ANOMALY, CONSISTENCY)

    assert isinstance(brief, str)
    assert brief


def test_mock_brief_gets_python_comparison_sentence_without_external_call(monkeypatch):
    monkeypatch.setattr(llm_module, "USE_MOCK", True)

    detail = llm_module.generate_brief_detail(
        FORECAST,
        ANOMALY,
        CONSISTENCY,
        consensus_comparison=_comparison(),
    )
    assert detail["llm_status"] == "mock"
    assert detail["used_fallback"] is False
    assert detail["usage"] is None
    assert "20.0%" in detail["brief"]
    assert "예상 매출 간 차이" in detail["brief"]
    assert detail["brief"].count("[MOCK] ") == 3
    assert len(detail["brief"].split(". ")) == 4


@pytest.mark.parametrize(
    "sentences",
    [
        ["분기 매출은 확인했습니다.", "수출 자료도 확인했습니다.", "매수하세요."],
        ["분기 매출은 9999조 원입니다.", "수출 자료도 확인했습니다.", "결과를 검토했습니다."],
    ],
)
def test_invalid_numbers_and_investment_phrases_use_comparison_fallback(monkeypatch, sentences):
    raw = json.dumps({"sentences": sentences}, ensure_ascii=False)
    monkeypatch.setattr(
        llm_module,
        "_call_llm_with_metadata",
        Mock(return_value=_call_result(raw)),
    )

    detail = llm_module.generate_brief_detail(
        FORECAST,
        ANOMALY,
        CONSISTENCY,
        consensus_comparison=_comparison(),
    )

    assert detail["llm_status"] == "invalid_response"
    assert detail["used_fallback"] is True
    assert "예상 매출 간 차이" in detail["brief"]
    assert "9999" not in detail["brief"]
    assert "매수" not in detail["brief"]
    assert detail["usage"] == {"input_tokens": 23, "output_tokens": 17}


@pytest.mark.parametrize(
    ("comparison", "direction_text", "difference_text", "gap_text"),
    [
        (_comparison(), "보다 높으며", "+20.0조 원", "+20.0%"),
        (
            _comparison(alt=Decimal("80000000000000")),
            "보다 낮으며",
            "-20.0조 원",
            "-20.0%",
        ),
        (
            _comparison(alt=Decimal("100000000000000")),
            "모두 100.0조 원",
            "0.0조 원",
            "0.0%",
        ),
    ],
)
def test_python_comparison_sentence_uses_exact_direction_and_values(
    monkeypatch, comparison, direction_text, difference_text, gap_text
):
    monkeypatch.setattr(
        llm_module, "_call_llm_with_metadata", Mock(return_value=_call_result(_valid_response()))
    )

    detail = llm_module.generate_brief_detail(
        {**FORECAST, "estimate_krw": comparison["alt_revenue_krw"]},
        ANOMALY,
        CONSISTENCY,
        consensus_comparison=comparison,
    )

    assert direction_text in detail["brief"]
    assert difference_text in detail["brief"]
    assert gap_text in detail["brief"]
    assert detail["brief"].count("괴리율은") == 1
    assert "컨센서스보다 같은 수준" not in detail["brief"]
    assert 3 <= len(detail["brief"].split(". ")) <= 5


def test_nonzero_comparison_rounding_to_zero_uses_signed_resolution_text(monkeypatch):
    consensus = Decimal("120000000000000")
    comparison = _comparison(
        alt=consensus + Decimal("1"),
        consensus=consensus,
    )
    monkeypatch.setattr(
        llm_module, "_call_llm_with_metadata", Mock(return_value=_call_result(_valid_response()))
    )

    detail = llm_module.generate_brief_detail(
        {**FORECAST, "estimate_krw": comparison["alt_revenue_krw"]},
        ANOMALY,
        CONSISTENCY,
        consensus_comparison=comparison,
    )

    assert "보다 높으며" in detail["brief"]
    assert "+<0.1조 원" in detail["brief"]
    assert "+<0.1%" in detail["brief"]
    assert "표시 반올림상 금액이 같아 보일 수 있으나" in detail["brief"]
    assert "+0.0조 원" not in detail["brief"]
    assert "+0.0%" not in detail["brief"]


def test_missing_consensus_omits_comparison_sentence(monkeypatch):
    monkeypatch.setattr(
        llm_module, "_call_llm_with_metadata", Mock(return_value=_call_result(_valid_response()))
    )

    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)

    assert "컨센서스" not in detail["brief"]
    assert "괴리율" not in detail["brief"]
    assert len(detail["brief"].split(". ")) == 3


def test_llm_comparison_claim_is_rejected_and_python_sentence_is_not_duplicated(monkeypatch):
    model_response = json.dumps(
        {
            "sentences": [
                "ALT 예측은 수출 자료를 바탕으로 계산했습니다.",
                "컨센서스보다 높습니다.",
                "남은 달 자료에 따라 예측이 달라질 수 있습니다.",
            ]
        },
        ensure_ascii=False,
    )
    monkeypatch.setattr(
        llm_module, "_call_llm_with_metadata", Mock(return_value=_call_result(model_response))
    )

    detail = llm_module.generate_brief_detail(
        FORECAST, ANOMALY, CONSISTENCY, consensus_comparison=_comparison()
    )

    assert detail["llm_status"] == "invalid_response"
    assert detail["used_fallback"] is True
    assert detail["brief"].count("예상 매출 간 차이") == 1
    assert detail["brief"].count("괴리율은") == 1


def test_api_failure_fallback_preserves_metadata_and_comparison_reason(monkeypatch):
    comparison = {
        "status": "not_comparable",
        "consensus_revenue_krw": Decimal("100000000000000"),
        "difference_krw": None,
        "gap_pct": None,
        "direction": None,
        "reasons": ["accounting_basis_unknown"],
    }
    monkeypatch.setattr(
        llm_module,
        "_call_llm_with_metadata",
        Mock(
            return_value=_call_result(
                "",
                llm_status="error",
                llm_message="호출 실패",
                retryable=True,
                usage=None,
            )
        ),
    )

    detail = llm_module.generate_brief_detail(
        FORECAST, ANOMALY, CONSISTENCY, consensus_comparison=comparison
    )

    assert detail["llm_status"] == "error"
    assert detail["llm_message"].startswith("호출 실패")
    assert detail["retryable"] is True
    assert detail["used_fallback"] is True
    assert detail["usage"] is None
    assert "회계 기준 확인 불가" in detail["brief"]
    assert "괴리율" not in detail["brief"]


def test_no_data_skips_llm_but_returns_detail_contract_and_comparison_reason(monkeypatch):
    monkeypatch.setattr(
        llm_module,
        "_call_llm_with_metadata",
        Mock(side_effect=AssertionError("no_data must not call an LLM")),
    )
    comparison = {
        "status": "unavailable",
        "difference_krw": None,
        "gap_pct": None,
        "reasons": ["forecast_not_ok"],
    }
    forecast = {"status": "no_data", "quarter": "2026Q4"}

    detail = llm_module.generate_brief_detail(
        forecast, {}, {}, consensus_comparison=comparison
    )

    assert detail["llm_status"] == "skipped"
    assert detail["retryable"] is False
    assert detail["used_fallback"] is False
    assert detail["usage"] is None
    assert "ALT 매출 예측을 사용할 수 없음" in detail["brief"]


@pytest.mark.parametrize(
    ("direction", "difference", "error_pct", "label"),
    [
        ("over", Decimal("20000000000000"), Decimal("20"), "과대 추정"),
        ("under", Decimal("-20000000000000"), Decimal("-20"), "과소 추정"),
        ("equal", Decimal("0"), Decimal("0"), "동일"),
    ],
)
def test_actual_comparison_display_formats_python_facts_without_llm(
    direction, difference, error_pct, label
):
    comparison = {
        "status": "ok",
        "forecast_revenue_krw": Decimal("120000000000000")
        if direction == "over"
        else Decimal("80000000000000")
        if direction == "under"
        else Decimal("100000000000000"),
        "actual_revenue_krw": Decimal("100000000000000"),
        "difference_krw": difference,
        "error_pct": error_pct,
        "absolute_error_krw": abs(difference),
        "absolute_error_pct": abs(error_pct),
        "direction": direction,
        "reasons": [],
    }

    facts = llm_module.build_actual_comparison_facts(
        comparison,
        calculation_type="post_hoc_recalculation",
        expected_forecast_revenue=comparison["forecast_revenue_krw"],
    )

    assert facts["status"] == "비교 가능"
    assert facts["direction"] == label
    assert facts["calculation_type"] == "사후 재계산"
    assert "사후 재계산 ALT 예측" in facts["sentence"]
    assert facts["error_pct"] == f"{error_pct:+.1f}%"
    assert "절대오차" not in facts["sentence"]


def test_actual_comparison_display_keeps_unrounded_nonzero_sign_and_rejects_bad_math():
    comparison = {
        "status": "ok",
        "forecast_revenue_krw": Decimal("100000000000001"),
        "actual_revenue_krw": Decimal("100000000000000"),
        "difference_krw": Decimal("1"),
        "error_pct": Decimal("0.000000000001"),
        "absolute_error_krw": Decimal("1"),
        "absolute_error_pct": Decimal("0.000000000001"),
        "direction": "over",
        "reasons": [],
    }

    facts = llm_module.build_actual_comparison_facts(
        comparison, expected_forecast_revenue=Decimal("100000000000001")
    )
    invalid = llm_module.build_actual_comparison_facts(
        {**comparison, "difference_krw": Decimal("2")}
    )

    assert facts["status"] == "비교 가능"
    assert facts["error_krw"] == "+<0.1조 원"
    assert facts["error_pct"] == "+<0.1%"
    assert facts["absolute_error_pct"] == "<0.1%"
    assert invalid["status"] == "비교 불가"
    assert invalid["error_krw"] == "확인 불가"


def test_real_call_metadata_uses_sdk_usage_without_network(monkeypatch):
    class FakeAnthropicError(Exception):
        pass

    class FakeMessages:
        def create(self, **request):
            assert request["model"] == "claude-test-model"
            return SimpleNamespace(
                content=[
                    SimpleNamespace(type="thinking", text="hidden"),
                    SimpleNamespace(type="text", text="response"),
                ],
                usage=SimpleNamespace(
                    input_tokens=8,
                    output_tokens=13,
                    cache_creation_input_tokens=2,
                    cache_read_input_tokens=1,
                ),
            )

    class FakeClient:
        def __init__(self, *, api_key, timeout, max_retries):
            assert api_key == "test-key"
            assert timeout == llm_module.CLAUDE_TIMEOUT_SEC
            assert max_retries == 1
            self.messages = FakeMessages()

    fake_sdk = SimpleNamespace(Anthropic=FakeClient, AnthropicError=FakeAnthropicError)
    monkeypatch.setitem(sys.modules, "anthropic", fake_sdk)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_MODEL_NAME", "claude-test-model")

    result = llm_module._call_real_with_metadata("test prompt")

    assert result["text"] == "response"
    assert result["llm_status"] == "ok"
    assert result["usage"] == {
        "input_tokens": 8,
        "output_tokens": 13,
        "cache_creation_input_tokens": 2,
        "cache_read_input_tokens": 1,
    }


def test_real_call_retryable_error_metadata_without_network(monkeypatch):
    class FakeRateLimitError(Exception):
        status_code = 429
        message = "private response body with api_key=sk-secret"

    class FakeMessages:
        def create(self, **_request):
            assert _request["max_tokens"] == llm_module.CLAUDE_MAX_TOKENS
            raise FakeRateLimitError("private response body with api_key=sk-secret")

    class FakeClient:
        def __init__(self, **_kwargs):
            assert _kwargs["api_key"] == "test-key"
            self.messages = FakeMessages()

    fake_sdk = SimpleNamespace(Anthropic=FakeClient, AnthropicError=FakeRateLimitError)
    monkeypatch.setitem(sys.modules, "anthropic", fake_sdk)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    result = llm_module._call_real_with_metadata("test prompt")

    assert result["llm_status"] == "error"
    assert result["retryable"] is True
    assert result["llm_message"] == "LLM 요청 한도를 초과했습니다. 잠시 후 다시 시도해 주세요."
    assert "private response body" not in result["llm_message"]
    assert "sk-secret" not in result["llm_message"]
    assert result["usage"] is None


@pytest.mark.parametrize(
    ("error_name", "status_code", "expected_message", "retryable"),
    [
        (
            "FakeAuthenticationError",
            401,
            "LLM 인증에 실패했습니다. API 키 설정을 확인해 주세요.",
            False,
        ),
        (
            "FakeRequestError",
            400,
            "LLM 요청을 처리할 수 없습니다. 모델 설정과 요청 내용을 확인해 주세요.",
            False,
        ),
        (
            "FakeServerError",
            503,
            "LLM 서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
            True,
        ),
        (
            "APIConnectionError",
            None,
            "LLM 서버에 연결할 수 없습니다. 네트워크를 확인해 주세요.",
            True,
        ),
    ],
)
def test_api_error_categories_never_expose_exception_content(
    monkeypatch, caplog, error_name, status_code, expected_message, retryable
):
    class FakeAnthropicError(Exception):
        pass

    error_type = type(
        error_name,
        (FakeAnthropicError,),
        {"status_code": status_code, "message": "secret token=sk-secret header=Bearer private"},
    )

    class FakeMessages:
        def create(self, **_request):
            raise error_type("secret token=sk-secret header=Bearer private")

    class FakeClient:
        def __init__(self, **_kwargs):
            self.messages = FakeMessages()

    fake_sdk = SimpleNamespace(Anthropic=FakeClient, AnthropicError=FakeAnthropicError)
    monkeypatch.setitem(sys.modules, "anthropic", fake_sdk)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    result = llm_module._call_real_with_metadata("test prompt")

    assert result["llm_message"] == expected_message
    assert result["retryable"] is retryable
    assert "sk-secret" not in result["llm_message"]
    assert "private" not in result["llm_message"]
    assert "sk-secret" not in caplog.text
    assert "Bearer private" not in caplog.text
