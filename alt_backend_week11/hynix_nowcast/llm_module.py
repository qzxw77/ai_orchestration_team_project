"""[모듈 4] LLM (텍스트 입출력 전담).

    extract_guidance  컨콜 텍스트 -> 다음 분기 출하, 가격 전망(guidance dict)
    generate_brief_detail  계산 결과 -> 브리프와 LLM 호출 메타데이터
    generate_brief         상세 브리프의 문자열 호환 래퍼

실제 Claude SDK 호출은 _call_real_with_metadata()에서만 수행한다. 가이던스는 문자열 반환 경로를,
브리프는 메타데이터 포함 반환 경로를 사용한다. .env에 ANTHROPIC_API_KEY가 있으면 실제 Claude API를 부르고,
없으면 규칙 기반 mock이 응답한다(USE_MOCK). mock 응답의 문장에는 "[MOCK] "이 붙는다.
LLM은 숫자를 계산하지 않는다. JSON 해석, 허용값 검사, 숫자 검사는 mock과 실제 응답에 똑같이 적용한다.
프롬프트 지시문은 prompts/ 폴더의 txt 파일에서 읽는다.
"""

import json
import logging
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

ANTHROPIC_API_KEY_ENV = "ANTHROPIC_API_KEY"
USE_MOCK: bool = not (os.getenv(ANTHROPIC_API_KEY_ENV) or "").strip()
MOCK_PREFIX = "[MOCK] "

CLAUDE_MODEL_NAME_ENV = "CLAUDE_MODEL_NAME"
CLAUDE_MODEL_NAME = "claude-sonnet-5-5"
CLAUDE_MAX_TOKENS = 2048
CLAUDE_TIMEOUT_SEC = 20.0
CLAUDE_THINKING: dict | None = {"type": "between_tools"}

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
GUIDANCE_MARKER = "[원문]"
BRIEF_MARKER = "[입력]"

STATUS_OK = "ok"
STATUS_EMPTY_INPUT = "empty_input"
STATUS_PARSE_ERROR = "parse_error"
OUTLOOK_UP = "상승"
OUTLOOK_FLAT = "보합"
OUTLOOK_DOWN = "하락"
OUTLOOK_NONE = "언급없음"
OUTLOOK_NA = "NA"
ALLOWED_PRICE_OUTLOOKS = (OUTLOOK_UP, OUTLOOK_FLAT, OUTLOOK_DOWN, OUTLOOK_NONE)
BIT_GROWTH_MIN = -50.0
BIT_GROWTH_MAX = 100.0
MAX_HBM_COMMENT_LEN = 100
MAX_EVIDENCE_COUNT = 3

FORECAST_STATUS_OK = "ok"
FORECAST_STATUS_INSUFFICIENT = "insufficient_history"
BRIEF_NO_DATA_MESSAGE = "대상 분기의 수출 자료가 아직 없어 매출을 추정할 수 없습니다."
BRIEF_INSUFFICIENT_MESSAGE = "비교할 과거 실적이 4개 분기보다 적어 매출을 추정할 수 없습니다."
FACT_UNAVAILABLE = "확인 불가"
BRIEF_FACT_KEYS = (
    "quarter",
    "estimate",
    "range",
    "qoq",
    "months",
    "ratio",
    "export_yoy",
    "anomaly",
    "consistency",
)
CONSENSUS_FACT_KEYS = (
    "consensus_status",
    "consensus_revenue",
    "consensus_difference",
    "consensus_gap",
    "consensus_direction",
    "consensus_reason",
)
FACT_KEYS = BRIEF_FACT_KEYS + CONSENSUS_FACT_KEYS
KRW_PER_TRILLION = Decimal("1000000000000")
CONSENSUS_DISPLAY_PRECISION = Decimal("0.1")
BRIEF_MIN_SENTENCES = 3
BRIEF_MAX_SENTENCES = 5
# 설명에 쓰는 고정 숫자: 3개월(분기 개월 수), 4개 분기(비율 기준 분기 수), 12개월(전년 동월 비교)
ALLOWED_EXTRA_NUMBERS = ("3", "4", "12")
BRIEF_BANNED_PHRASES = ("매수", "매도")
# LLM 응답이 형식을 어기거나 facts에 없는 숫자를 쓰면 이 문장 틀로 대신한다 (mock도 같은 틀을 쓴다)
BRIEF_TEMPLATES = (
    "{quarter} 예상 매출은 {estimate}({range})이며, 직전 분기 대비 {qoq} 변화가 예상됩니다.",
    "{months} 수출 자료에 최근 4개 분기 평균 비율({ratio})을 적용한 추정입니다.",
    "최근 월 이천, 청주 메모리 수출은 전년 동월 대비 {export_yoy}(이상치 판정: {anomaly})이며, "
    "가이던스 비교 결과는 {consistency}입니다.",
)
CONSENSUS_UNAVAILABLE_TEMPLATE = "컨센서스 비교는 {consensus_reason} 사유로 수행할 수 없습니다."
CONSENSUS_REASON_LABELS = {
    "forecast_invalid": "ALT 예측 자료를 사용할 수 없음",
    "forecast_not_ok": "ALT 매출 예측을 사용할 수 없음",
    "consensus_invalid": "컨센서스 입력 형식이 올바르지 않음",
    "stock_code_mismatch": "종목 코드 불일치",
    "quarter_mismatch": "대상 분기 불일치",
    "accounting_basis_unknown": "회계 기준 확인 불가",
    "accounting_basis_mismatch": "회계 기준 불일치",
    "consensus_not_estimate": "컨센서스가 아닌 확정 실적",
    "forecast_revenue_invalid": "ALT 예상 매출이 유효하지 않음",
    "consensus_revenue_invalid": "컨센서스 매출이 유효하지 않음",
    "comparison_result_invalid": "비교 결과 수치가 유효하지 않음",
}

QUARTER_PATTERN = re.compile(r"[0-9]{4}Q[1-4]")
CODE_FENCE_PATTERN = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)
# 문장 속 숫자 검사용. \d는 전각 숫자도 잡고 float()도 읽으므로 전각으로 쓴 숫자도 같은 값으로 비교된다
NUMBER_PATTERN = re.compile(r"\d+(?:\.\d+)?")
MOCK_SENTENCE_SPLIT = re.compile(r"(?<![0-9])\.(?![0-9])|\n+")
MOCK_QUARTER_PATTERN = re.compile(r"([0-9]{4})\s*년\s*([1-4])\s*분기")
MOCK_DRAM_PATTERN = re.compile(r"(?:D램|DRAM).*?(-?[0-9]+(?:\.[0-9]+)?)%", re.IGNORECASE)
MOCK_NAND_PATTERN = re.compile(r"(?:낸드|NAND).*?(-?[0-9]+(?:\.[0-9]+)?)%", re.IGNORECASE)
MOCK_HBM_PATTERN = re.compile(r"HBM", re.IGNORECASE)


def _read_prompt(filename: str) -> str:
    """prompts/ 폴더의 지시문을 읽는다. 표시 줄([원문], [입력])은 코드가 붙이므로 파일에 쓰지 않는다.

    Returns:
        앞뒤 공백을 지운 지시문.

    Raises:
        FileNotFoundError: 프롬프트 파일이 없을 때 (import할 때 바로 드러나게 한다).
    """
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8").strip()


GUIDANCE_INSTRUCTIONS = _read_prompt("guidance_extraction.txt")
BRIEF_INSTRUCTIONS = _read_prompt("brief_generation.txt")


# =============================================================================
# LLM 호출
# =============================================================================
def _call_llm(prompt: str) -> str:
    """프롬프트를 LLM에 보내고 응답 텍스트를 받는다 (LLM 호출의 유일한 지점).

    Args:
        prompt: 지시문 + 표시 줄 + 입력으로 된 프롬프트.

    Returns:
        응답 텍스트. 실패하면 "" (예외를 밖으로 내지 않는다).
    """
    if not isinstance(prompt, str):
        return ""
    if USE_MOCK:
        return _mock_response(prompt)
    return _call_real(prompt)


def _call_llm_with_metadata(prompt: str) -> dict:
    """브리프 호출 결과와 상태 메타데이터를 함께 돌려준다."""
    if not isinstance(prompt, str):
        return {
            "text": "",
            "llm_status": "error",
            "llm_message": "LLM 프롬프트 형식이 올바르지 않습니다.",
            "retryable": False,
            "usage": None,
        }
    if USE_MOCK:
        return {
            "text": _mock_response(prompt),
            "llm_status": "mock",
            "llm_message": "규칙 기반 mock 응답을 사용했습니다.",
            "retryable": False,
            "usage": None,
        }
    return _call_real_with_metadata(prompt)


def _call_real(prompt: str) -> str:
    """Claude API(Messages)를 호출해 text 블록만 이어 붙여 돌려준다.

    실패 원인은 원문 없이 안전한 분류 메시지로 로그에 남긴다.

    Returns:
        응답 텍스트. 키가 없거나, anthropic 패키지가 없거나, API 오류(인증, 모델, 시간 초과 등)면 "".
    """
    return _call_real_with_metadata(prompt)["text"]


def _call_real_with_metadata(prompt: str) -> dict:
    """기존 호출 설정으로 Claude를 호출하고 응답 및 usage를 반환한다."""
    api_key = (os.getenv(ANTHROPIC_API_KEY_ENV) or "").strip()
    if not api_key:
        return {
            "text": "",
            "llm_status": "error",
            "llm_message": "ANTHROPIC_API_KEY가 설정되지 않았습니다.",
            "retryable": False,
            "usage": None,
        }
    try:
        import anthropic
    except ImportError:
        logger.warning("anthropic 패키지가 없어 LLM을 호출하지 못했습니다 (pip install -r requirements.txt)")
        return {
            "text": "",
            "llm_status": "error",
            "llm_message": "anthropic 패키지가 설치되지 않았습니다.",
            "retryable": False,
            "usage": None,
        }

    request: dict = {
        "model": _configured_model_name(),
        "max_tokens": CLAUDE_MAX_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
    }
    if CLAUDE_THINKING is not None:
        request["thinking"] = CLAUDE_THINKING
    try:
        client = anthropic.Anthropic(api_key=api_key, timeout=CLAUDE_TIMEOUT_SEC, max_retries=1)
        message = client.messages.create(**request)
    except (anthropic.AnthropicError, OSError, ValueError, TypeError) as exc:
        message, retryable = _safe_api_error_message(exc)
        logger.warning("LLM API 호출 실패: %s", message)
        return {
            "text": "",
            "llm_status": "error",
            "llm_message": message,
            "retryable": retryable,
            "usage": None,
        }
    text = "".join(
        getattr(block, "text", "")
        for block in message.content
        if getattr(block, "type", "") == "text"
    )
    raw_usage = getattr(message, "usage", None)
    usage = None
    if raw_usage is not None:
        usage = {
            name: value
            for name in (
                "input_tokens",
                "output_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
            if (value := getattr(raw_usage, name, None)) is not None
        }
        usage = usage or None
    return {
        "text": text,
        "llm_status": "ok",
        "llm_message": "",
        "retryable": False,
        "usage": usage,
    }


def _configured_model_name() -> str:
    """환경변수에 모델명이 있으면 사용하고, 없으면 기존 기본값을 유지한다."""
    return (os.getenv(CLAUDE_MODEL_NAME_ENV) or "").strip() or CLAUDE_MODEL_NAME


def _safe_api_error_message(exc: Exception) -> tuple[str, bool]:
    """외부 API 오류를 원문 노출 없이 사용자 안내와 재시도 여부로 분류한다."""
    status = getattr(exc, "status_code", None)
    error_name = type(exc).__name__
    if status in (401, 403):
        return "LLM 인증에 실패했습니다. API 키 설정을 확인해 주세요.", False
    if status == 429:
        return "LLM 요청 한도를 초과했습니다. 잠시 후 다시 시도해 주세요.", True
    if isinstance(status, int) and status >= 500:
        return "LLM 서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.", True
    if isinstance(exc, OSError) or error_name in {
        "APIConnectionError",
        "APITimeoutError",
        "ConnectError",
        "ReadTimeout",
    }:
        return "LLM 서버에 연결할 수 없습니다. 네트워크를 확인해 주세요.", True
    if status in (408, 409):
        return "LLM 요청 처리에 시간이 걸리고 있습니다. 잠시 후 다시 시도해 주세요.", True
    if isinstance(status, int) and 400 <= status < 500 or isinstance(exc, (ValueError, TypeError)):
        return "LLM 요청을 처리할 수 없습니다. 모델 설정과 요청 내용을 확인해 주세요.", False
    return "LLM 요청 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.", False


def _strip_code_fence(text: str) -> str:
    """응답 앞뒤의 공백과 코드 블록 표시(```json ... ```)를 지운다.

    Returns:
        코드 블록 안쪽 문자열 (없으면 앞뒤 공백만 지운 문자열).
    """
    cleaned = text.strip()
    match = CODE_FENCE_PATTERN.match(cleaned)
    return match.group(1).strip() if match else cleaned


def _parse_json_object(text: object) -> dict | None:
    """LLM 응답에서 JSON 객체 하나를 꺼낸다. 앞뒤에 설명 문장이 붙어 있으면 첫 "{"부터 마지막 "}"까지 다시 읽는다.

    Returns:
        dict. JSON 객체를 찾지 못하면 None.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    cleaned = _strip_code_fence(text)
    candidates = [cleaned]
    if "{" in cleaned and "}" in cleaned:
        candidates.append(cleaned[cleaned.find("{"): cleaned.rfind("}") + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


# =============================================================================
# mock (API 키가 없을 때 _call_llm이 대신 부른다)
# =============================================================================
def _mock_response(prompt: str) -> str:
    """프롬프트의 마지막 표시 줄로 요청 종류를 구분해 mock 응답을 만든다.

    Returns:
        가이던스 또는 브리프 JSON 문자열. 표시 줄이 없으면 "".
    """
    for marker, responder in ((GUIDANCE_MARKER, _mock_guidance), (BRIEF_MARKER, _mock_brief)):
        separator = f"\n{marker}\n"
        if separator in prompt:
            return responder(prompt.rsplit(separator, 1)[1])
    return ""


def _mock_guidance(transcript_text: str) -> str:
    """컨콜 텍스트에 규칙을 적용해 가이던스 JSON을 만든다.

    가격은 "상승"만 있으면 상승, "하락"만 있으면 하락, 그 밖에는 언급없음. 출하 증가율은 D램(DRAM), 낸드(NAND)
    뒤에 처음 나오는 "N%". 분기는 "YYYY년 N분기". hbm_comment와 evidence 문장 앞에는 "[MOCK] "을 붙인다.

    Returns:
        guidance 응답 JSON 문자열 (키 6개).
    """
    sentences = [part.strip() for part in MOCK_SENTENCE_SPLIT.split(transcript_text) if part.strip()]
    has_up, has_down = OUTLOOK_UP in transcript_text, OUTLOOK_DOWN in transcript_text
    if has_up and not has_down:
        price_outlook = OUTLOOK_UP
    elif has_down and not has_up:
        price_outlook = OUTLOOK_DOWN
    else:
        price_outlook = OUTLOOK_NONE

    def first_number(pattern: re.Pattern) -> float | None:
        for sentence in sentences:
            match = pattern.search(sentence)
            if match:
                return float(match.group(1))
        return None

    quarter_match = MOCK_QUARTER_PATTERN.search(transcript_text)
    hbm_sentence = next((sentence for sentence in sentences if MOCK_HBM_PATTERN.search(sentence)), "")
    evidence = [
        f"{MOCK_PREFIX}{sentence}"
        for sentence in sentences
        if OUTLOOK_UP in sentence or OUTLOOK_DOWN in sentence or "%" in sentence
    ][:MAX_EVIDENCE_COUNT]
    payload = {
        "target_quarter": f"{quarter_match.group(1)}Q{quarter_match.group(2)}" if quarter_match else None,
        "dram_bit_growth_pct": first_number(MOCK_DRAM_PATTERN),
        "nand_bit_growth_pct": first_number(MOCK_NAND_PATTERN),
        "price_outlook": price_outlook,
        "hbm_comment": f"{MOCK_PREFIX}{hbm_sentence}"[:MAX_HBM_COMMENT_LEN] if hbm_sentence else "",
        "evidence": evidence,
    }
    return json.dumps(payload, ensure_ascii=False)


def _mock_brief(facts_json: str) -> str:
    """facts를 문장 틀에 채우고 문장마다 "[MOCK] "을 붙인다.

    Returns:
        {"sentences": [...]} JSON 문자열. facts를 읽을 수 없으면 "".
    """
    facts = _parse_json_object(facts_json)
    if facts is None:
        return ""
    values = {key: str(facts.get(key, FACT_UNAVAILABLE)) for key in BRIEF_FACT_KEYS}
    sentences = [f"{MOCK_PREFIX}{sentence}" for sentence in _brief_template_sentences(values)]
    return json.dumps({"sentences": sentences}, ensure_ascii=False)


# =============================================================================
# extract_guidance
# =============================================================================
def extract_guidance(transcript_text: str) -> dict:
    """컨콜 텍스트에서 다음 분기 출하, 가격 전망을 LLM으로 뽑아 guidance dict로 정리한다.

    빈 입력이면 LLM을 부르지 않는다. 응답 값은 허용값과 범위를 검사하고, 벗어나면 기본값으로 둔다.

    Args:
        transcript_text: 직전 분기 컨콜 정리 텍스트 (없으면 "").

    Returns:
        guidance dict
            status ("ok", "empty_input", "parse_error"), target_quarter (str "YYYYQn" | None),
            dram_bit_growth_pct, nand_bit_growth_pct (float | None, -50~100),
            price_outlook ("상승", "보합", "하락", "언급없음", 추출 실패면 "NA"),
            hbm_comment (str, 100자 이내), evidence (list[str], 최대 3개).
        status가 "ok"가 아니면 나머지 키는 기본값(None, "NA", "", [])이다.

    Raises:
        없음.
    """
    result = {
        "status": STATUS_OK,
        "target_quarter": None,
        "dram_bit_growth_pct": None,
        "nand_bit_growth_pct": None,
        "price_outlook": OUTLOOK_NA,
        "hbm_comment": "",
        "evidence": [],
    }
    if not isinstance(transcript_text, str) or not transcript_text.strip():
        result["status"] = STATUS_EMPTY_INPUT
        return result

    parsed = _parse_json_object(_call_llm(f"{GUIDANCE_INSTRUCTIONS}\n\n{GUIDANCE_MARKER}\n{transcript_text.strip()}"))
    if parsed is None:
        result["status"] = STATUS_PARSE_ERROR
        return result

    quarter = parsed.get("target_quarter")
    if isinstance(quarter, str) and QUARTER_PATTERN.fullmatch(quarter):
        result["target_quarter"] = quarter
    for key in ("dram_bit_growth_pct", "nand_bit_growth_pct"):
        value = parsed.get(key)
        if _finite_number(value) is not None and BIT_GROWTH_MIN <= float(value) <= BIT_GROWTH_MAX:
            result[key] = float(value)
    outlook = parsed.get("price_outlook")
    if isinstance(outlook, str) and outlook in ALLOWED_PRICE_OUTLOOKS:
        result["price_outlook"] = outlook
    hbm_comment = parsed.get("hbm_comment")
    if isinstance(hbm_comment, str):
        result["hbm_comment"] = hbm_comment.strip()[:MAX_HBM_COMMENT_LEN]
    evidence = parsed.get("evidence")
    if isinstance(evidence, list):
        result["evidence"] = [item.strip() for item in evidence if isinstance(item, str) and item.strip()][
            :MAX_EVIDENCE_COUNT
        ]
    return result


# =============================================================================
# generate_brief
# =============================================================================
def generate_brief(
    forecast: dict,
    anomaly: dict,
    consistency: dict,
    *,
    consensus_comparison: dict | None = None,
) -> str:
    """상세 브리프 생성기의 기존 문자열 반환 호환 래퍼."""
    return generate_brief_detail(
        forecast,
        anomaly,
        consistency,
        consensus_comparison=consensus_comparison,
    )["brief"]


def generate_brief_detail(
    forecast: dict,
    anomaly: dict,
    consistency: dict,
    *,
    consensus_comparison: dict | None = None,
) -> dict:
    """계산 결과로 브리프와 LLM 호출 상태·사용량 정보를 만든다.

    forecast의     status가 "ok"가 아니면 LLM을 부르지 않고 안내 문장을 돌려준다.
    비교 정보가 있으면 LLM의 ALT 설명 2~4문장 뒤에 Python 비교 문장 하나를 결합한다.
    최종 문장은 항상 3~5개이며, 형식·숫자·금지 표현 검증에 실패하면 기존 문장 틀로 대신한다.

    Args:
        forecast: estimate_revenue 결과.
        anomaly: detect_anomaly 결과 (없으면 {}).
        consistency: compare_guidance 결과 (없으면 {}).
        consensus_comparison: 컨센서스 비교 결과 (없으면 None).

    Returns:
        brief, llm_status, llm_message, retryable, used_fallback, usage를 포함한 dict.
        llm_status는 ok, mock, invalid_response, error, skipped 중 하나다.

    Raises:
        없음.
    """
    status = forecast.get("status") if isinstance(forecast, dict) else None
    facts = build_brief_facts(
        forecast,
        anomaly,
        consistency,
        consensus_comparison=consensus_comparison,
    )
    if status == FORECAST_STATUS_INSUFFICIENT:
        brief = BRIEF_INSUFFICIENT_MESSAGE
        if facts["consensus_status"] == "비교 불가" and facts["consensus_reason"]:
            brief += f" 컨센서스 비교는 {facts['consensus_reason']} 사유로 수행할 수 없습니다."
        return {
            "brief": brief,
            "llm_status": "skipped",
            "llm_message": "과거 실적 자료가 부족해 LLM 호출을 생략했습니다.",
            "retryable": False,
            "used_fallback": False,
            "usage": None,
        }
    if status != FORECAST_STATUS_OK:
        brief = BRIEF_NO_DATA_MESSAGE
        if facts["consensus_status"] == "비교 불가" and facts["consensus_reason"]:
            brief += f" 컨센서스 비교는 {facts['consensus_reason']} 사유로 수행할 수 없습니다."
        return {
            "brief": brief,
            "llm_status": "skipped",
            "llm_message": "예측 자료가 없어 LLM 호출을 생략했습니다.",
            "retryable": False,
            "used_fallback": False,
            "usage": None,
        }

    comparison_sentence = _consensus_brief_sentence(facts)
    comparison_requested = facts["consensus_status"] in ("비교 가능", "비교 불가")
    prompt_instructions = BRIEF_INSTRUCTIONS
    if comparison_requested:
        prompt_instructions += (
            "\n\n[문장 수 제한]\n"
            "이번 응답에는 ALT 예측 근거와 한계만 2~4문장으로 작성한다. "
            "컨센서스, 예상 매출 간 차이, 괴리율, 비교 방향은 언급하지 않는다. "
            "Python이 별도의 검증된 비교 문장 또는 비교 불가 안내를 마지막에 결합한다."
        )
    model_facts = {key: facts[key] for key in BRIEF_FACT_KEYS}
    prompt = (
        f"{prompt_instructions}\n\n{BRIEF_MARKER}\n"
        f"{json.dumps(model_facts, ensure_ascii=False)}"
    )
    call = _call_llm_with_metadata(prompt)
    minimum_sentences = BRIEF_MIN_SENTENCES - 1 if comparison_requested else BRIEF_MIN_SENTENCES
    maximum_sentences = BRIEF_MAX_SENTENCES - 1 if comparison_requested else BRIEF_MAX_SENTENCES
    sentences = _parse_brief_sentences(
        call.get("text", ""),
        min_sentences=minimum_sentences,
        max_sentences=maximum_sentences,
    )
    fallback_reason = ""
    if sentences is None:
        fallback_reason = (
            f"LLM 응답이 {minimum_sentences}~{maximum_sentences}문장 JSON 형식이 아닙니다."
        )
    elif _mentions_consensus_comparison(sentences):
        fallback_reason = "LLM 응답에 비교 문장이 포함되어 문장 틀을 사용했습니다."
    elif not _uses_only_fact_numbers(sentences, model_facts):
        fallback_reason = "LLM 응답에 facts에 없는 숫자가 포함되어 문장 틀을 사용했습니다."
    elif _has_banned_phrase(sentences):
        fallback_reason = "LLM 응답에 투자 권유 표현이 포함되어 문장 틀을 사용했습니다."

    used_fallback = bool(fallback_reason or not sentences)
    if used_fallback:
        sentences = _brief_template_sentences(facts)
    final_sentences = [*sentences]
    if comparison_sentence is not None:
        final_sentences.append(comparison_sentence)
    if (
        not BRIEF_MIN_SENTENCES <= len(final_sentences) <= BRIEF_MAX_SENTENCES
        or not _uses_only_fact_numbers(final_sentences, facts)
        or _has_banned_phrase(final_sentences)
    ):
        final_sentences = _brief_template_sentences(facts)
        if comparison_sentence is not None:
            final_sentences.append(comparison_sentence)
        used_fallback = True

    llm_status = call.get("llm_status", "error")
    llm_message = call.get("llm_message", "")
    if fallback_reason:
        if llm_status == "ok":
            llm_status = "invalid_response"
        llm_message = "; ".join(message for message in (llm_message, fallback_reason) if message)
    return {
        "brief": " ".join(final_sentences),
        "llm_status": llm_status,
        "llm_message": llm_message,
        "retryable": bool(call.get("retryable", False)),
        "used_fallback": used_fallback,
        "usage": call.get("usage"),
    }


def build_brief_facts(
    forecast: dict,
    anomaly: dict,
    consistency: dict,
    *,
    consensus_comparison: dict | None = None,
) -> dict[str, str]:
    """계산 결과를 LLM과 화면에서 함께 사용할 표시용 문자열 facts로 만든다.

    Returns:
        기존 FACT_KEYS와 컨센서스 비교 키를 가진 새 dict. 값이 없으면 "확인 불가".
        예: {"quarter": "2026Q4", "estimate": "26.1조 원", "range": "24.4~27.8조 원", "qoq": "+16.5%",
             "months": "2개월", "ratio": "1.50", "export_yoy": "+40.0%", "anomaly": "정상", "consistency": "일치",
             "consensus_status": "비교 가능", "consensus_revenue": "25.0조 원", ...}
    """
    forecast = forecast if isinstance(forecast, dict) else {}
    anomaly = anomaly if isinstance(anomaly, dict) else {}
    consistency = consistency if isinstance(consistency, dict) else {}
    lower, upper = _finite_number(forecast.get("lower_krw")), _finite_number(forecast.get("upper_krw"))
    months = forecast.get("months_available")
    ratio = _finite_number(forecast.get("ratio_used"))
    facts = {
        "quarter": _text_or_unavailable(forecast.get("quarter")),
        "estimate": _format_trillion(forecast.get("estimate_krw")),
        "range": (
            f"{lower / KRW_PER_TRILLION:.1f}~{upper / KRW_PER_TRILLION:.1f}조 원"
            if lower is not None and upper is not None
            else FACT_UNAVAILABLE
        ),
        "qoq": _format_signed_pct(forecast.get("qoq_change_pct")),
        "months": f"{months}개월" if isinstance(months, int) and not isinstance(months, bool) else FACT_UNAVAILABLE,
        "ratio": f"{ratio:.2f}" if ratio is not None else FACT_UNAVAILABLE,
        "export_yoy": _format_signed_pct(anomaly.get("yoy_pct")),
        "anomaly": _text_or_unavailable(anomaly.get("reason")),
        "consistency": _text_or_unavailable(consistency.get("status")),
    }
    facts.update(
        _consensus_display_facts(
            consensus_comparison,
            expected_alt_revenue=forecast.get("estimate_krw"),
        )
    )
    return facts


def build_actual_comparison_facts(
    comparison: object,
    *,
    calculation_type: str = "unknown",
    expected_forecast_revenue: object = None,
) -> dict[str, str]:
    """이미 계산된 확정치 비교를 표시 문자열과 Python 생성 문장으로 바꾼다."""
    facts = {
        "status": "비교 불가",
        "forecast_revenue": FACT_UNAVAILABLE,
        "actual_revenue": FACT_UNAVAILABLE,
        "error_krw": FACT_UNAVAILABLE,
        "error_pct": FACT_UNAVAILABLE,
        "absolute_error_krw": FACT_UNAVAILABLE,
        "absolute_error_pct": FACT_UNAVAILABLE,
        "direction": FACT_UNAVAILABLE,
        "calculation_type": _calculation_type_label(calculation_type),
        "reason": "비교 조건을 확인할 수 없음",
        "sentence": "",
    }
    if not isinstance(comparison, dict):
        return facts

    reasons = comparison.get("reasons")
    reason_codes = (
        [reason for reason in reasons if isinstance(reason, str)]
        if isinstance(reasons, list)
        else []
    )
    labels = {
        "actual_missing": "확정 실적 미등록",
        "forecast_invalid": "ALT 예측 자료를 사용할 수 없음",
        "forecast_not_ok": "ALT 매출 예측을 사용할 수 없음",
        "actual_invalid": "확정 실적 입력 형식이 올바르지 않음",
        "stock_code_mismatch": "종목 코드 불일치",
        "quarter_mismatch": "대상 분기 불일치",
        "accounting_basis_unknown": "회계 기준 확인 불가",
        "accounting_basis_mismatch": "회계 기준 불일치",
        "actual_record_type_mismatch": "원문 A 확정 실적이 아님",
        "forecast_revenue_invalid": "ALT 예상 매출이 유효하지 않음",
        "actual_revenue_invalid": "확정 매출이 유효한 양수가 아님",
    }
    if comparison.get("status") != "ok":
        facts["reason"] = " / ".join(
            dict.fromkeys(labels.get(reason, "비교 조건을 충족하지 않음") for reason in reason_codes)
        ) or "비교 조건을 확인할 수 없음"
        return facts

    forecast = _finite_number(comparison.get("forecast_revenue_krw"))
    actual = _finite_number(comparison.get("actual_revenue_krw"))
    difference = _finite_number(comparison.get("difference_krw"))
    error_pct = _finite_number(comparison.get("error_pct"))
    absolute_error = _finite_number(comparison.get("absolute_error_krw"))
    absolute_error_pct = _finite_number(comparison.get("absolute_error_pct"))
    expected_forecast = _finite_number(expected_forecast_revenue)
    if (
        forecast is None
        or actual is None
        or actual <= 0
        or forecast <= 0
        or difference != forecast - actual
        or error_pct != difference / actual * Decimal("100")
        or absolute_error != abs(difference)
        or absolute_error_pct != abs(error_pct)
        or (expected_forecast is not None and forecast != expected_forecast)
    ):
        facts["reason"] = "비교 결과 수치가 유효하지 않음"
        return facts

    direction = comparison.get("direction")
    expected_direction = "over" if difference > 0 else "under" if difference < 0 else "equal"
    if direction != expected_direction:
        facts["reason"] = "비교 결과 수치가 유효하지 않음"
        return facts

    facts.update(
        status="비교 가능",
        forecast_revenue=_format_trillion(forecast),
        actual_revenue=_format_trillion(actual),
        error_krw=_format_signed_consensus_trillion(difference),
        error_pct=_format_signed_consensus_pct(error_pct),
        absolute_error_krw=_without_positive_sign(
            _format_signed_consensus_trillion(absolute_error)
        ),
        absolute_error_pct=_without_positive_sign(
            _format_signed_consensus_pct(absolute_error_pct)
        ),
        direction={"over": "과대 추정", "under": "과소 추정", "equal": "동일"}[direction],
        reason="",
    )
    forecast_kind = "사후 재계산 ALT 예측" if calculation_type == "post_hoc_recalculation" else "ALT 예측"
    if direction == "equal":
        sentence = (
            f"{forecast_kind}({facts['forecast_revenue']})은 확정 매출과 동일했습니다. "
            f"예측 오차는 {facts['error_krw']}, 오차율은 {facts['error_pct']}입니다."
        )
    else:
        relative = "높아" if direction == "over" else "낮아"
        sentence = (
            f"{forecast_kind}({facts['forecast_revenue']})은 확정 매출"
            f"({facts['actual_revenue']})보다 {facts['absolute_error_krw']} {relative} "
            f"{facts['direction']}했습니다. 예측 오차율은 {facts['error_pct']}입니다."
        )
    facts["sentence"] = sentence
    return facts


def _calculation_type_label(calculation_type: str) -> str:
    return {
        "current_estimate": "현재 추정",
        "post_hoc_recalculation": "사후 재계산",
        "unknown": "시점 확인 불가",
    }.get(calculation_type, "시점 확인 불가")


def _brief_template_sentences(facts: dict[str, str]) -> list[str]:
    values = {key: str(facts.get(key, FACT_UNAVAILABLE)) for key in BRIEF_FACT_KEYS}
    return [template.format(**values) for template in BRIEF_TEMPLATES]


def _consensus_brief_sentence(facts: dict[str, str]) -> str | None:
    if facts["consensus_status"] == "비교 가능":
        alt_revenue = facts["estimate"]
        consensus_revenue = facts["consensus_revenue"]
        difference = facts["consensus_difference"]
        gap = facts["consensus_gap"]
        direction = facts["consensus_direction"]
        if any(value == FACT_UNAVAILABLE for value in (alt_revenue, consensus_revenue, difference, gap)):
            return CONSENSUS_UNAVAILABLE_TEMPLATE.format(
                consensus_reason=CONSENSUS_REASON_LABELS["comparison_result_invalid"]
            )
        if direction == "높은":
            rounding_note = (
                " (표시 반올림상 금액이 같아 보일 수 있으나)"
                if alt_revenue == consensus_revenue
                else ""
            )
            return (
                f"ALT 예상 매출({alt_revenue})은 시장 컨센서스 예상 매출({consensus_revenue})보다 "
                f"높으며{rounding_note}, 예상 매출 간 차이는 {difference}, 괴리율은 {gap}입니다."
            )
        if direction == "낮은":
            rounding_note = (
                " (표시 반올림상 금액이 같아 보일 수 있으나)"
                if alt_revenue == consensus_revenue
                else ""
            )
            return (
                f"ALT 예상 매출({alt_revenue})은 시장 컨센서스 예상 매출({consensus_revenue})보다 "
                f"낮으며{rounding_note}, 예상 매출 간 차이는 {difference}, 괴리율은 {gap}입니다."
            )
        if direction == "동일":
            return (
                f"ALT 예상 매출과 시장 컨센서스 예상 매출은 모두 {alt_revenue}이며, "
                f"예상 매출 간 차이는 {_without_positive_sign(difference)}, "
                f"괴리율은 {_without_positive_sign(gap)}입니다."
            )
        return CONSENSUS_UNAVAILABLE_TEMPLATE.format(
            consensus_reason=CONSENSUS_REASON_LABELS["comparison_result_invalid"]
        )
    if facts["consensus_status"] == "비교 불가":
        return CONSENSUS_UNAVAILABLE_TEMPLATE.format(
            consensus_reason=facts["consensus_reason"] or "비교 조건을 확인할 수 없음"
        )
    return None


def _without_positive_sign(value: str) -> str:
    return value[1:] if value.startswith("+") else value


def _verified_comparison_values(comparison: dict) -> tuple[Decimal, Decimal, Decimal, Decimal, str] | None:
    alt_revenue = _finite_number(comparison.get("alt_revenue_krw"))
    consensus_revenue = _finite_number(comparison.get("consensus_revenue_krw"))
    difference = _finite_number(comparison.get("difference_krw"))
    gap = _finite_number(comparison.get("gap_pct"))
    if (
        alt_revenue is None
        or consensus_revenue is None
        or consensus_revenue <= 0
        or difference is None
        or gap is None
    ):
        return None
    calculated_difference = alt_revenue - consensus_revenue
    calculated_gap = calculated_difference / consensus_revenue * Decimal("100")
    direction = (
        "above"
        if calculated_difference > 0
        else "below"
        if calculated_difference < 0
        else "equal"
    )
    if (
        difference != calculated_difference
        or gap != calculated_gap
        or comparison.get("direction") != direction
    ):
        return None
    return alt_revenue, consensus_revenue, calculated_difference, calculated_gap, direction


def _mentions_consensus_comparison(sentences: list[str]) -> bool:
    comparison_terms = ("컨센서스", "괴리율", "예상 매출 간 차이", "예상 매출 차이")
    return any(term in sentence for sentence in sentences for term in comparison_terms)


def _consensus_display_facts(
    comparison: object, *, expected_alt_revenue: object = None
) -> dict[str, str]:
    facts = {
        "consensus_status": "미입력" if comparison is None else "비교 불가",
        "consensus_revenue": FACT_UNAVAILABLE,
        "consensus_difference": FACT_UNAVAILABLE,
        "consensus_gap": FACT_UNAVAILABLE,
        "consensus_direction": FACT_UNAVAILABLE,
        "consensus_reason": "",
    }
    if comparison is None:
        return facts
    if not isinstance(comparison, dict):
        facts["consensus_reason"] = "비교 결과를 확인할 수 없음"
        return facts

    revenue = _format_trillion(comparison.get("consensus_revenue_krw"))
    if revenue != FACT_UNAVAILABLE:
        facts["consensus_revenue"] = revenue

    reasons = comparison.get("reasons")
    reason_codes = [reason for reason in reasons if isinstance(reason, str)] if isinstance(reasons, list) else []
    if "consensus_missing" in reason_codes:
        facts["consensus_status"] = "미입력"
        return facts

    if comparison.get("status") == "ok":
        values = _verified_comparison_values(comparison)
        expected_revenue = _finite_number(expected_alt_revenue)
        if values is not None and values[0] != expected_revenue:
            values = None
        direction_labels = {"above": "높은", "below": "낮은", "equal": "동일"}
        if values is not None:
            _, _, difference_value, gap_value, exact_direction = values
            difference = _format_signed_consensus_trillion(difference_value)
            gap = _format_signed_consensus_pct(gap_value)
            direction = direction_labels[exact_direction]
        else:
            difference = gap = direction = FACT_UNAVAILABLE
        if (
            facts["consensus_revenue"] != FACT_UNAVAILABLE
            and difference != FACT_UNAVAILABLE
            and gap != FACT_UNAVAILABLE
            and direction != FACT_UNAVAILABLE
        ):
            facts.update(
                consensus_status="비교 가능",
                consensus_difference=difference,
                consensus_gap=gap,
                consensus_direction=direction,
            )
            return facts
        reason_codes.append("comparison_result_invalid")

    facts["consensus_status"] = "비교 불가"
    if not reason_codes:
        facts["consensus_reason"] = "비교 조건을 확인할 수 없음"
    else:
        labels = [
            CONSENSUS_REASON_LABELS.get(reason, "비교 조건을 충족하지 않음")
            for reason in reason_codes
        ]
        facts["consensus_reason"] = " / ".join(dict.fromkeys(labels))
    return facts


def _finite_number(value: object) -> Decimal | None:
    """bool이 아닌 유한한 int, float 또는 Decimal을 Decimal로 변환한다."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _text_or_unavailable(value: object) -> str:
    """비어 있지 않은 문자열이면 그대로 돌려준다.

    Returns:
        문자열 또는 "확인 불가".
    """
    return value if isinstance(value, str) and value.strip() else FACT_UNAVAILABLE


def _format_trillion(value: object) -> str:
    """원 단위 금액을 조 원 소수 첫째 자리로 바꾼다.

    Returns:
        "26.1조 원" 형식 문자열 또는 "확인 불가".
    """
    number = _finite_number(value)
    return f"{number / KRW_PER_TRILLION:.1f}조 원" if number is not None else FACT_UNAVAILABLE


def _format_signed_consensus_trillion(value: object) -> str:
    number = _finite_number(value)
    if number is None:
        return FACT_UNAVAILABLE
    scaled = number / KRW_PER_TRILLION
    rounded = scaled.quantize(CONSENSUS_DISPLAY_PRECISION)
    if number != 0 and rounded == 0:
        sign = "+" if number > 0 else "-"
        return f"{sign}<0.1조 원"
    return f"{rounded:+.1f}조 원"


def _format_signed_consensus_pct(value: object) -> str:
    number = _finite_number(value)
    if number is None:
        return FACT_UNAVAILABLE
    rounded = number.quantize(CONSENSUS_DISPLAY_PRECISION)
    if number != 0 and rounded == 0:
        sign = "+" if number > 0 else "-"
        return f"{sign}<0.1%"
    return f"{rounded:+.1f}%"


def _format_signed_pct(value: object) -> str:
    """퍼센트 값을 부호를 붙여 소수 첫째 자리로 바꾼다 (-0.0%는 +0.0%로).

    Returns:
        "+16.5%" 형식 문자열 또는 "확인 불가".
    """
    number = _finite_number(value)
    if number is None:
        return FACT_UNAVAILABLE
    text = f"{number:+.1f}%"
    return "+0.0%" if text == "-0.0%" else text


def _parse_brief_sentences(
    raw_response: str,
    *,
    min_sentences: int = BRIEF_MIN_SENTENCES,
    max_sentences: int = BRIEF_MAX_SENTENCES,
) -> list[str] | None:
    """브리프 응답 {"sentences": [...]}에서 문장 목록을 꺼낸다.

    Returns:
        앞뒤 공백을 지운 문장 3~5개. 형식이 다르면 None.
    """
    parsed = _parse_json_object(raw_response)
    sentences = parsed.get("sentences") if parsed else None
    if (
        not isinstance(sentences, list)
        or not min_sentences <= len(sentences) <= max_sentences
        or any(not isinstance(item, str) or not item.strip() for item in sentences)
    ):
        return None
    return [item.strip() for item in sentences]


def _uses_only_fact_numbers(sentences: list[str], facts: dict[str, str]) -> bool:
    """문장 속 숫자가 모두 facts 값이나 ALLOWED_EXTRA_NUMBERS에 있는지 확인한다 (부호는 보지 않는다).

    Returns:
        모두 허용된 숫자면 True.
    """
    allowed = {float(token) for token in ALLOWED_EXTRA_NUMBERS}
    for value in facts.values():
        allowed.update(float(token) for token in NUMBER_PATTERN.findall(value))
    return all(float(token) in allowed for sentence in sentences for token in NUMBER_PATTERN.findall(sentence))


def _has_banned_phrase(sentences: list[str]) -> bool:
    """문장에 투자 권유 표현(BRIEF_BANNED_PHRASES)이 있는지 확인한다.

    Returns:
        하나라도 있으면 True.
    """
    return any(phrase in sentence for sentence in sentences for phrase in BRIEF_BANNED_PHRASES)
