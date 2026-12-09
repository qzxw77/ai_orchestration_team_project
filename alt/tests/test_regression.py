"""버그 수정·리팩토링 회귀 테스트 (커밋별 순차 확장).

    RG01~RG07  LLM 호출 방어: 음수·NaN·무한대·비숫자 retry-after 헤더 및 None text 블록·빈 content 예외 비전파

추후 커밋(data_loader, preprocess, forecaster, backend, app)에서 수정하는 버그와
경계 조건의 회귀 테스트를 이 파일 아래 구역으로 계속 추가한다.
"""

import json
import math
import types

import anthropic
import pytest

from hynix_nowcast import llm_module

# =============================================================================
# 1. LLM 호출 방어 회귀 테스트 (RG01~RG07)
# =============================================================================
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
    {"sentences": ["2026Q4 예상 매출 26.1조 원", "예상 범위 24.4~27.8조 원", "가이던스 비교 일치"]},
    ensure_ascii=False,
)


def _rate_limit_error(retry_after: object = None) -> Exception:
    """retry-after 헤더를 담은 RateLimitError 가짜 객체를 만든다."""
    exc = anthropic.RateLimitError.__new__(anthropic.RateLimitError)
    Exception.__init__(exc, "rate limit")
    if retry_after is not None:
        exc.response = types.SimpleNamespace(headers={"retry-after": retry_after})
    return exc


def _raw_message(content: object) -> types.SimpleNamespace:
    """원하는 content 구조로 가짜 Claude 응답 객체를 만든다."""
    return types.SimpleNamespace(
        content=content,
        usage=types.SimpleNamespace(input_tokens=400, output_tokens=80),
        model="claude-haiku-5-5",
        stop_reason="end_turn",
    )


@pytest.fixture
def llm_fake_api(monkeypatch):
    """응답·예외 목록과 실제 _sleep 대기 시간 기록을 함께 돌려주는 가짜 클라이언트."""
    state = {"outcomes": [], "calls": 0, "waits": []}

    class FakeMessages:
        def create(self, **request):
            state["calls"] += 1
            outcome = state["outcomes"].pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
            self.messages = FakeMessages()

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(llm_module, "USE_MOCK", False)
    monkeypatch.setattr(llm_module, "_sleep", lambda seconds: state["waits"].append(seconds))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key-for-test")
    return state


@pytest.mark.parametrize("bad_header", ["-1", "-0.5", "nan", "NaN", "inf", "-inf", "abc", "", True])
def test_rg01_retry_after_invalid_values_fallback_to_backoff(bad_header):
    """음수·NaN·무한대·비숫자·bool retry-after 헤더는 지수 백오프(1초, 2초)로 대체한다."""
    exc = _rate_limit_error(bad_header)
    wait_1 = llm_module._retry_wait_sec(exc, 1)
    wait_2 = llm_module._retry_wait_sec(exc, 2)
    assert math.isfinite(wait_1) and wait_1 == pytest.approx(1.0)
    assert math.isfinite(wait_2) and wait_2 == pytest.approx(2.0)


@pytest.mark.parametrize("header, expected", [("0", 0.0), ("3.5", 3.5), ("30", llm_module.RETRY_AFTER_MAX_SEC)])
def test_rg02_retry_after_valid_values_clamped(header, expected):
    """0 이상 유한 숫자 retry-after 헤더는 RETRY_AFTER_MAX_SEC(10초) 상한 안에서 적용한다."""
    exc = _rate_limit_error(header)
    assert llm_module._retry_wait_sec(exc, 1) == pytest.approx(expected)


@pytest.mark.parametrize("bad_header", ["-1", "nan", "-inf"])
def test_rg03_rate_limit_invalid_retry_after_retries_and_succeeds(llm_fake_api, bad_header):
    """음수·NaN retry-after 헤더가 와도 예외 누출 없이 지수 백오프로 재시도해 성공한다."""
    llm_fake_api["outcomes"] = [
        _rate_limit_error(bad_header),
        _rate_limit_error(bad_header),
        _raw_message([types.SimpleNamespace(type="text", text=GOOD_BRIEF)]),
    ]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == llm_module.LLM_STATUS_OK
    assert detail["used_fallback"] is False
    assert llm_fake_api["calls"] == 3
    assert llm_fake_api["waits"] == [1.0, 2.0]
    assert all(math.isfinite(sec) and sec >= 0 for sec in llm_fake_api["waits"])


def test_rg04_rate_limit_negative_retry_after_exhausts_without_exception(llm_fake_api):
    """음수·NaN retry-after가 최대 시도 횟수까지 반복돼도 예외 없이 rate_limit 상태와 대체 브리프를 반환한다."""
    llm_fake_api["outcomes"] = [
        _rate_limit_error("-5"),
        _rate_limit_error("nan"),
        _rate_limit_error("-1"),
    ]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == llm_module.LLM_STATUS_RATE_LIMIT
    assert detail["retryable"] is True
    assert detail["used_fallback"] is True
    assert llm_fake_api["calls"] == llm_module.CLAUDE_MAX_ATTEMPTS
    assert llm_fake_api["waits"] == [1.0, 2.0]


def test_rg05_none_text_block_skipped_when_valid_text_exists(llm_fake_api):
    """text가 None인 블록이 섞여 있어도 TypeError 없이 건너뛰고 정상 text 블록을 파싱한다."""
    llm_fake_api["outcomes"] = [
        _raw_message([
            types.SimpleNamespace(type="thinking", thinking=""),
            types.SimpleNamespace(type="text", text=None),
            types.SimpleNamespace(type="text", text=GOOD_BRIEF),
        ])
    ]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == llm_module.LLM_STATUS_OK
    assert detail["used_fallback"] is False
    assert llm_fake_api["calls"] == 1


@pytest.mark.parametrize(
    "empty_content",
    [
        [types.SimpleNamespace(type="text", text=None)],
        None,
    ],
)
def test_rg06_only_none_text_or_empty_content_returns_parse_error(llm_fake_api, empty_content):
    """응답에 text=None 블록만 있거나 content가 None이어도 예외 없이 parse_error 상태와 대체 브리프를 반환한다."""
    llm_fake_api["outcomes"] = [_raw_message(empty_content), _raw_message(empty_content)]
    detail = llm_module.generate_brief_detail(FORECAST, ANOMALY, CONSISTENCY)
    assert detail["llm_status"] == llm_module.LLM_STATUS_PARSE_ERROR
    assert detail["retryable"] is True
    assert detail["used_fallback"] is True
    assert llm_fake_api["calls"] == 1 + llm_module.PARSE_RETRY_COUNT


def test_rg07_guidance_none_text_block_returns_parse_error(llm_fake_api):
    """가이던스 추출 응답의 text 블록이 None이어도 예외 없이 parse_error와 price_outlook NA를 반환한다."""
    none_msg = _raw_message([types.SimpleNamespace(type="text", text=None)])
    llm_fake_api["outcomes"] = [none_msg, none_msg]
    guidance = llm_module.extract_guidance("2026년 4분기 D램 출하량은 10% 증가 전망")
    assert guidance["status"] == llm_module.STATUS_PARSE_ERROR
    assert guidance["llm_status"] == llm_module.LLM_STATUS_PARSE_ERROR
    assert guidance["price_outlook"] == llm_module.OUTLOOK_NA
    assert llm_fake_api["calls"] == 1 + llm_module.PARSE_RETRY_COUNT
