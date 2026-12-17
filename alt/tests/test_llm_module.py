"""llm_module 방어 코드 테스트 (13주차: 재시도, 실패 분류, 파싱 재요청).

네트워크를 쓰지 않도록 anthropic.Anthropic을 가짜 클라이언트로 바꾸고, 재시도 대기(_sleep)는 0초로 바꾼다.
"""

import json
import types

import anthropic
import pytest

from hynix_nowcast import llm_module

FORECAST = {
    "status": "ok",
    "quarter": "2026Q4",
    "estimate_krw": 26.1e12,
    "lower_krw": 24.4e12,
    "upper_krw": 27.8e12,
    "qoq_change_pct": 16.5,
    "months_available": 2,
    "ratio_used": 1.5,
}
ANOMALY = {"yoy_pct": 40.0, "reason": "정상"}
CONSISTENCY = {"status": "일치"}
GOOD_BRIEF = json.dumps(
    {"sentences": ["2026Q4 예상 매출은 26.1조 원입니다.", "범위는 24.4~27.8조 원입니다.", "가이던스와 일치입니다."]},
    ensure_ascii=False,
)


def _error(error_class: type) -> Exception:
    """SDK 버전마다 다른 생성자 인자 없이 anthropic 예외 객체를 만든다."""
    exc = error_class.__new__(error_class)
    Exception.__init__(exc, "test error")
    return exc


def _message(text: str) -> types.SimpleNamespace:
    """thinking 블록 + text 블록으로 된 가짜 응답."""
    return types.SimpleNamespace(
        content=[types.SimpleNamespace(type="thinking", thinking=""), types.SimpleNamespace(type="text", text=text)],
        usage=types.SimpleNamespace(input_tokens=500, output_tokens=90),
        model="claude-haiku-5-5",
        stop_reason="end_turn",
    )


@pytest.fixture
def fake_api(monkeypatch):
    """outcomes 목록을 차례로 돌려주는(예외면 raise) 가짜 클라이언트를 끼운다. calls에 호출 횟수가 쌓인다."""
    state = {"outcomes": [], "calls": 0}

    class FakeMessages:
        def create(self, **request):
            state["calls"] += 1
            outcome = state["outcomes"].pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return _message(outcome)

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0  # SDK 재시도와 겹치지 않아야 한다
            self.messages = FakeMessages()

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(llm_module, "USE_MOCK", False)
    monkeypatch.setattr(llm_module, "_sleep", lambda seconds: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key-for-test")
    return state


def test_rate_limit_then_success_retries(fake_api):
    fake_api["outcomes"] = [_error(anthropic.RateLimitError), _error(anthropic.RateLimitError), GOOD_BRIEF]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "ok"
    assert detail["used_fallback"] is False
    assert detail["usage"]["input_tokens"] == 500
    assert fake_api["calls"] == 3


def test_timeout_every_time_stops_after_max_attempts(fake_api):
    fake_api["outcomes"] = [_error(anthropic.APITimeoutError)] * 3
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "timeout"
    assert detail["retryable"] is True
    assert detail["used_fallback"] is True
    assert detail["brief"].startswith("2026Q4 예상 매출")  # 문장 틀로 대체 (개조식)
    assert fake_api["calls"] == llm_module.CLAUDE_MAX_ATTEMPTS


def test_auth_error_is_not_retried(fake_api):
    fake_api["outcomes"] = [_error(anthropic.AuthenticationError)]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "auth"
    assert detail["retryable"] is False
    assert fake_api["calls"] == 1


@pytest.mark.parametrize(
    "error_class, status, setting",
    [(anthropic.AuthenticationError, "auth", "ANTHROPIC_API_KEY"), (anthropic.NotFoundError, "model_not_found", "LLM_MODEL")],
)
def test_setting_errors_show_generic_message_and_log_setting_name(fake_api, caplog, error_class, status, setting):
    """보안 체크리스트 N4: 화면 안내에는 내부 설정 이름이 없고, 확인할 설정 이름은 로그에만 남는다 (키 값은 남지 않음)."""
    caplog.set_level("WARNING", logger=llm_module.__name__)
    fake_api["outcomes"] = [_error(error_class)]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == status
    assert "관리자에게 알려 주세요" in detail["llm_message"]
    assert setting not in detail["llm_message"] and ".env" not in detail["llm_message"]
    assert f"LLM 설정 확인 필요 ({status})" in caplog.text and setting in caplog.text
    assert "dummy-key-for-test" not in caplog.text


def test_connection_error_is_not_retried(fake_api):
    fake_api["outcomes"] = [_error(anthropic.APIConnectionError)]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "connection"
    assert detail["retryable"] is True
    assert fake_api["calls"] == 1


def test_invalid_json_is_requested_once_more_then_falls_back(fake_api):
    fake_api["outcomes"] = ["죄송하지만 JSON이 아닙니다", "여전히 JSON이 아닙니다"]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "parse_error"
    assert detail["used_fallback"] is True
    assert detail["usage"]["output_tokens"] == 180  # 두 번 호출한 토큰을 더한다
    assert fake_api["calls"] == 2


def test_invalid_json_then_valid_json_succeeds(fake_api):
    fake_api["outcomes"] = ["JSON 아님", GOOD_BRIEF]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "ok"
    assert fake_api["calls"] == 2


def test_number_outside_facts_falls_back_with_validation_status(fake_api):
    fake_api["outcomes"] = [json.dumps({"sentences": ["매출은 99.9조 원입니다.", "두 번째.", "세 번째."]}, ensure_ascii=False)]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "validation_failed"
    assert detail["used_fallback"] is True
    assert "99.9" not in detail["brief"]


@pytest.mark.parametrize(
    "markup",
    [
        "자세한 내용은 [여기](https://example.com) 참고",   # 마크다운 링크
        "![차트](https://example.com/a.png)",              # 마크다운 이미지
        "참고 자료 [보고서][ref]",                           # 참조식 링크
        "원문은 https://example.com 에서 확인",              # URL
        "원문은 www.example.com 에서 확인",                  # 프로토콜 없는 주소
        "<a href='x'>원문 보기</a>",                         # HTML 태그
        "<img src=x onerror=alert(1)>",                     # HTML 이미지 태그
    ],
)
def test_brief_with_display_markup_falls_back(fake_api, markup):
    """보안 체크리스트 6-b: 링크, 이미지, URL, HTML이 든 브리프는 st.markdown에 그리지 않고 문장 틀로 바꾼다."""
    sentences = ["2026Q4 예상 매출은 26.1조 원입니다.", markup, "가이던스와 일치입니다."]
    fake_api["outcomes"] = [json.dumps({"sentences": sentences}, ensure_ascii=False)]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "validation_failed"
    assert detail["used_fallback"] is True
    assert markup not in detail["brief"]


def test_brief_with_plain_brackets_and_comparison_is_kept(fake_api):
    """표시 형식 검사의 오탐 점검: 괄호 사이에 공백이 있는 대괄호, 한글 비교 기호는 링크가 아니므로 그대로 쓴다."""
    sentences = ["[요약] (2026Q4) 예상 매출 26.1조 원", "범위 24.4~27.8조 원 (직전 분기 < 이번 분기)", "가이던스와 일치"]
    fake_api["outcomes"] = [json.dumps({"sentences": sentences}, ensure_ascii=False)]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "ok"
    assert detail["brief"].split(llm_module.BRIEF_ITEM_SEPARATOR) == sentences


def test_missing_key_reports_no_key(fake_api, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "no_key"
    assert fake_api["calls"] == 0


def test_guidance_reports_llm_status_on_failure(fake_api):
    fake_api["outcomes"] = [_error(anthropic.NotFoundError)]
    guidance = llm_module.extract_guidance("2026년 4분기 D램 출하량은 10% 증가 전망")
    assert guidance["status"] == "parse_error"
    assert guidance["llm_status"] == "model_not_found"
    assert guidance["price_outlook"] == "NA"


def test_mock_mode_keeps_old_behaviour(monkeypatch):
    monkeypatch.setattr(llm_module, "USE_MOCK", True)
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == "mock"
    assert detail["llm_message"] == ""
    assert detail["brief"].startswith("[MOCK]")
    assert llm_module.generate_brief(FORECAST, ANOMALY, CONSISTENCY) == detail["brief"]
    assert llm_module.extract_guidance("2026년 4분기 가격은 상승 전망")["llm_status"] == "mock"


def test_no_llm_call_when_forecast_not_ok():
    detail = llm_module.generate_brief_detail({"status": "no_data"}, {}, {})
    assert detail["llm_status"] == "skipped"
    assert detail["brief"] == llm_module.BRIEF_NO_DATA_MESSAGE
