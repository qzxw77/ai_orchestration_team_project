"""최종 보안 감사 체크리스트(15주차 3.5절 (2)) 4번 근거 + 토큰 사용 리포트 자료.

13주차 week13/test_pii_payload.py(13주차 체크리스트 9번)를 alt/tests/로 옮겼다. 이제 PR마다 도는
python -m pytest에 함께 들어간다.

LLM에 보내는 내용에 PII가 없는지 검사하고, 실제 호출 모드에서는 response.usage를 기록한다.

실행 방법 (alt/ 에서. pytest.ini가 프로젝트 루트를 import 경로에 넣는다)
- 기본 (비용 0원, 외부 전송 0건, 파일을 만들지 않음):
    python -m pytest tests/test_pii_payload.py -v
  Anthropic SDK의 Messages.create 자리를 가짜로 바꿔, llm_module._call_real이 보내려던 요청을
  붙잡아 검사만 한다. 토큰 기록 테스트 1건은 skip된다.
- 실제 호출 (체크리스트 4번 최종 근거 + 토큰 사용 리포트):
    cmd:        set LIVE_LLM=1 && python -m pytest tests/test_pii_payload.py -v   (끝나면 set LIVE_LLM=)
    Git Bash:   LIVE_LLM=1 python -m pytest tests/test_pii_payload.py -v
    PowerShell: $env:LIVE_LLM="1"; python -m pytest tests/test_pii_payload.py -v   (끝나면 Remove-Item Env:LIVE_LLM)
  .env의 본인 키와 LLM_MODEL로 실제 API를 부른다. 보내기 직전에 같은 PII 검사를 거쳐 통과한 요청만
  전송하고, 호출 수는 MAX_LIVE_CALLS를 넘지 않는다. 보낸 요청 사본은 ai_log/llm_payload_week15/에,
  토큰 기록은 ai_log/token_usage_week15.md에 남는다 (교차 확인과 제출 근거).

파일 위치는 앱과 같은 곳을 쓴다: 지시문은 llm_module.PROMPTS_DIR, 컨콜은 backend.DEFAULT_DATA_DIR/transcripts,
업로드 CSV는 화면 업로드와 같은 backend.read_uploaded_csv로 읽는다(관세청 원자료 열 이름 그대로).

정규식은 이메일, 전화번호, 주민등록번호처럼 형식이 있는 PII만 잡는다. 이름은 잡지 못하므로
실제 호출로 저장된 요청 사본(ai_log/llm_payload_week15/)을 팀원 2명이 직접 읽어 확인한다.
"""
from __future__ import annotations

import json
import os
import re
import time
import warnings
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

try:
    from anthropic.resources.messages import Messages
except ImportError:  # SDK 버전에 따라 위치가 다를 때
    from anthropic.resources import Messages

ROOT = Path(__file__).resolve().parents[1]               # alt/
LIVE = os.getenv("LIVE_LLM", "").strip().lower() in ("1", "true", "yes")
MAX_LIVE_CALLS = 10          # 실제 호출 상한 (강의 2.4절: 반복 호출에는 반드시 상한)

if LIVE:  # llm_module이 import 시점에 USE_MOCK, LLM_MODEL을 읽으므로 그 전에 .env를 올린다
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")

import backend  # noqa: E402  (pytest.ini의 pythonpath = . 로 import)
from hynix_nowcast import llm_module, preprocess  # noqa: E402

PROMPT_DIR = llm_module.PROMPTS_DIR                       # system 지시문 (앱과 같은 경로)
TRANSCRIPT_DIR = backend.DEFAULT_DATA_DIR / "transcripts" # 컨콜 텍스트 (앱과 같은 경로)
SAMPLE_UPLOAD = ROOT / "samples" / "exports_normal.csv"   # 정상 업로드 예시 (관세청 원자료 열)
LOG_DIR = ROOT / "ai_log"
PAYLOAD_DIR = LOG_DIR / "llm_payload_week15"              # 교차 확인용 요청 사본 (실제 호출에서만 저장)
USAGE_MD = LOG_DIR / "token_usage_week15.md"              # 토큰 사용 리포트 자료
USAGE_JSON = LOG_DIR / "token_usage_week15.json"

_REAL_CREATE = Messages.create   # 바꿔 끼우기 전의 진짜 SDK 함수 (LIVE에서만 사용)
USAGE_LOG: list[dict] = []       # LIVE 모드에서 실제 호출 1번마다 1행
RUN_NOTES: dict[str, str] = {}   # 리포트에 적을 입력 출처

# 컨콜 파일이 아직 없을 때 가이던스 요청 경로를 확인하는 테스트용 문장 (data/transcripts/README.md 규칙대로 작성)
SAMPLE_TRANSCRIPT = (
    "2026년 4분기 D램 출하량은 10% 증가할 것으로 전망한다. 낸드 출하량은 5% 증가가 예상된다.\n"
    "D램 가격은 상승 흐름이 이어질 것으로 본다.\n"
    "HBM은 내년 공급 물량까지 고객과 협의를 마쳤다."
)

# 형식이 있는 PII. 이름은 정규식으로 잡을 수 없어 사람이 확인한다.
PII_PATTERNS = {
    "이메일": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "휴대전화": re.compile(r"(?<!\d)01[016789][-. ]?\d{3,4}[-. ]?\d{4}(?!\d)"),
    "유선전화": re.compile(r"(?<!\d)0(?:2|[3-6][1-5])[-. )]\d{3,4}[-. ]\d{4}(?!\d)"),
    "주민등록번호": re.compile(r"(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])-?[1-4]\d{6}(?!\d)"),
}

# 100만 토큰당 달러: (입력, 출력, 5분 캐시 쓰기, 캐시 읽기). Anthropic 공식 가격표, 2026-11 확인
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),    # 요청 입력 10만 토큰 이하
    "claude-sonnet-4-6": (3.00, 15.00, 3.75, 0.30),
    "claude-haiku-4-5": (1.00, 5.00, 1.25, 0.10),
}
HAIKU_55_OVER_100K = (0.50, 2.50, 0.625, 0.05)       # haiku-5-5 요청 입력 10만 토큰 초과

# tests/test_llm_module.py와 같은 정상 입력 (forecast status가 ok여야 LLM을 부른다)
FORECAST_OK = {
    "status": "ok", "quarter": "2026Q4", "estimate_krw": 26.1e12, "lower_krw": 24.4e12,
    "upper_krw": 27.8e12, "qoq_change_pct": 16.5, "months_available": 2, "ratio_used": 1.5,
}
ANOMALY = {"ym": "2026-11", "yoy_pct": 40.0, "z_score": 1.2, "is_anomaly": False, "reason": "정상"}
CONSISTENCY = {"status": "일치", "forecast_direction": "상승", "guidance_direction": "상승"}

# 기본 모드의 가짜 응답: 요청만 검사하므로 형식만 맞춘다(재요청이 생기지 않게)
BRIEF_REPLY = json.dumps(
    {"sentences": ["요약 문장입니다.", "근거 문장입니다.", "확인 문장입니다."]}, ensure_ascii=False
)
GUIDANCE_REPLY = json.dumps(
    {"target_quarter": None, "dram_bit_growth_pct": None, "nand_bit_growth_pct": None,
     "price_outlook": "언급없음", "hbm_comment": "", "evidence": []},
    ensure_ascii=False,
)


def find_pii(text: str) -> list[tuple[str, str]]:
    """text에서 PII 형식에 맞는 부분을 (종류, 찾은 문자열) 목록으로 돌려준다."""
    return [(label, m.group(0)) for label, pattern in PII_PATTERNS.items()
            for m in pattern.finditer(text)]


def _transcript_files() -> list[Path]:
    """앱이 읽는 컨콜 파일(YYYYQn.txt)만 고른다. 같은 폴더의 README.md는 보내지 않으므로 제외된다."""
    return sorted(TRANSCRIPT_DIR.glob("*.txt")) if TRANSCRIPT_DIR.is_dir() else []


def _read_utf8(path: Path) -> str:
    """앱(backend._read_transcript, llm_module._read_prompt)과 같이 UTF-8로 읽는다."""
    return path.read_text(encoding="utf-8-sig")


def _as_json(requests: list[dict]) -> str:
    """보낸 요청에서 모델이 읽는 부분(system, messages)만 사람이 읽기 좋게 펼친다."""
    body = [{"system": r.get("system"), "messages": r.get("messages")} for r in requests]
    return json.dumps(body, ensure_ascii=False, indent=2, default=str)


def _kind(request: dict) -> str:
    return "가이던스" if llm_module.GUIDANCE_MARKER in _as_json([request]) else "브리프"


def _fake_message(text: str, model: str) -> SimpleNamespace:
    return SimpleNamespace(
        id="msg_test", type="message", role="assistant", model=model,
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason="end_turn", stop_sequence=None,
        usage=SimpleNamespace(input_tokens=0, output_tokens=0,
                              cache_creation_input_tokens=0, cache_read_input_tokens=0),
    )


def _usage_row(request: dict, response, seconds: float) -> dict:
    usage = response.usage
    return {
        "기능": _kind(request),
        "model": str(getattr(response, "model", None) or request.get("model")),
        "max_tokens": request.get("max_tokens"),
        "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
        "cache_creation_input_tokens": int(getattr(usage, "cache_creation_input_tokens", 0) or 0),
        "cache_read_input_tokens": int(getattr(usage, "cache_read_input_tokens", 0) or 0),
        "stop_reason": str(getattr(response, "stop_reason", None)),
        "seconds": round(seconds, 2),
    }


@pytest.fixture
def sent(monkeypatch) -> SimpleNamespace:
    """LLM으로 나가려던 요청을 모은다. PII가 있거나 상한을 넘으면 전송 전에 막는다."""
    log = SimpleNamespace(requests=[], blocked=[])

    def guarded_create(self, *args, **kwargs):
        log.requests.append(kwargs)
        hits = find_pii(_as_json([kwargs]))
        if hits:
            log.blocked.append(("PII", hits))
            raise AssertionError(f"PII 형식이 있어 전송을 막았다: {hits}")
        if not LIVE:
            reply = GUIDANCE_REPLY if _kind(kwargs) == "가이던스" else BRIEF_REPLY
            return _fake_message(reply, kwargs.get("model", "test-model"))
        if len(USAGE_LOG) >= MAX_LIVE_CALLS:
            log.blocked.append(("호출 상한", MAX_LIVE_CALLS))
            raise AssertionError(f"실제 호출 상한 {MAX_LIVE_CALLS}회를 넘어 전송을 막았다")
        started = time.perf_counter()
        response = _REAL_CREATE(self, *args, **kwargs)
        USAGE_LOG.append(_usage_row(kwargs, response, time.perf_counter() - started))
        return response

    monkeypatch.setattr(Messages, "create", guarded_create)
    monkeypatch.setattr(llm_module, "USE_MOCK", False)  # .env의 USE_MOCK과 상관없이 _call_real 경로를 탄다
    if LIVE:
        if not (os.getenv(llm_module.ANTHROPIC_API_KEY_ENV) or "").strip():
            pytest.fail(f"LIVE_LLM=1인데 ANTHROPIC_API_KEY가 없다: {ROOT / '.env'} 확인")
    else:
        monkeypatch.setenv(llm_module.ANTHROPIC_API_KEY_ENV, "test-dummy-key")
        monkeypatch.setattr(llm_module, "_sleep", lambda seconds: None)
    return log


def _check_and_save(name: str, log: SimpleNamespace, source: str) -> None:
    assert log.requests, (
        f"{name}: 잡힌 LLM 요청이 0건이다. llm_module._call_real까지 가지 못했다(입력이 비었거나 키 확인에서 끝남)."
    )
    hits = find_pii(_as_json(log.requests))
    assert not hits, f"{name} 요청에서 PII 형식 발견(전송 안 함): {hits}"
    assert not log.blocked, f"{name}: 전송을 막은 요청이 있다: {log.blocked}"
    RUN_NOTES[name] = source
    if not LIVE:  # 기본 모드는 PR마다 돌므로 저장소에 파일을 남기지 않는다 (사본은 실제 호출 실행에서 만든다)
        return
    body = [{"system": r.get("system"), "messages": r.get("messages")} for r in log.requests]
    PAYLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (PAYLOAD_DIR / f"{name}_request.json").write_text(
        json.dumps({"입력 출처": source, "요청": body}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def test_detector_finds_pii_and_ignores_brief_numbers():
    """검사기가 헛돌지 않는지 먼저 확인한다(가짜 PII는 잡고, facts 숫자는 통과)."""
    fake_pii = ["hong.gildong@example.com", "010-1234-5678", "01012345678",
                "02-123-4567", "031-123-4567", "900101-1234567"]
    for value in fake_pii:
        assert find_pii(f"문의: {value}"), value
    facts_like = ["2026년 4분기", "2026Q4", "26.1조 원", "24.4~27.8조 원", "+16.5%", "1.50", "2개월",
                  "+40.0%", "정상", "일치", "판단 불가", "HS 854232", "2026-11-29", "3,650,354"]
    for value in facts_like:
        assert not find_pii(value), value


def test_prompt_files_have_no_pii():
    """모든 요청에 system으로 붙는 지시문 파일 2개에 연락처 같은 값이 없는지."""
    files = sorted(PROMPT_DIR.glob("*.txt"))
    assert files, f"프롬프트 파일이 없다: {PROMPT_DIR}"
    hits = {f.name: find_pii(_read_utf8(f)) for f in files}
    assert not any(hits.values()), {name: h for name, h in hits.items() if h}
    assert not find_pii(llm_module.INJECTION_GUARD)


def test_transcript_files_have_no_pii():
    """컨콜 텍스트는 원문 그대로 전송되므로 파일마다 한 번 더 확인한다."""
    files = _transcript_files()
    if not files:
        warnings.warn(f"컨콜 파일(*.txt)이 아직 없다: {TRANSCRIPT_DIR}. 앱은 가이던스를 empty_input으로 두고 "
                      "LLM을 부르지 않는다. 파일을 넣은 뒤 다시 실행한다.", UserWarning)
        return
    hits = {f.name: find_pii(_read_utf8(f)) for f in files}
    assert not any(hits.values()), {name: h for name, h in hits.items() if h}


def test_brief_request_has_no_pii(sent):
    """브리프 요청에는 지시문과 코드가 만든 facts 9개만 들어간다."""
    detail = llm_module.generate_brief_detail(FORECAST_OK, ANOMALY, CONSISTENCY)
    _check_and_save("brief", sent, "테스트용 forecast, anomaly, consistency (tests/test_llm_module.py와 같은 값)")
    if LIVE:  # 이 테스트가 기록한 토큰이 llm_module._log_usage가 센 값과 같은지
        rows = [r for r in USAGE_LOG if r["기능"] == "브리프"]
        assert detail["usage"] is not None, detail
        assert detail["usage"]["input_tokens"] == sum(r["input_tokens"] for r in rows)
        assert detail["usage"]["output_tokens"] == sum(r["output_tokens"] for r in rows)


def test_guidance_request_has_no_pii(sent):
    """가이던스 요청: 컨콜 텍스트를 실제로 넣어 보낸 요청 전체를 검사한다.

    컨콜 파일이 있으면 기본 모드는 모든 파일, LIVE 모드는 비용을 아끼려고 가장 최근 분기 1개만 보낸다.
    파일이 아직 없으면 README 규칙대로 쓴 테스트용 문장으로 요청 경로를 확인한다.
    """
    files = _transcript_files()
    if files:
        chosen = files[-1:] if LIVE else files
        for path in chosen:
            llm_module.extract_guidance(_read_utf8(path))
        source = ", ".join(f"data/transcripts/{p.name}" for p in chosen)
    else:
        llm_module.extract_guidance(SAMPLE_TRANSCRIPT)
        source = "테스트용 예시 문장 (컨콜 파일 없음, tests/test_pii_payload.py의 SAMPLE_TRANSCRIPT)"
    _check_and_save("guidance", sent, source)


def test_pii_in_upload_does_not_survive_cleaning():
    """업로드 CSV에 PII를 심어도 정제 결과(이후 집계와 facts의 재료)에 남지 않는다."""
    if not SAMPLE_UPLOAD.is_file():
        pytest.skip(f"업로드 예시 파일이 없다: {SAMPLE_UPLOAD}")
    raw = backend.read_uploaded_csv(SAMPLE_UPLOAD)  # 화면 업로드와 같은 읽기 (모든 열 문자열)
    used = {std: next(c for c in names if c in raw.columns)  # clean_exports가 쓰는 원자료 열 (sggNm 등)
            for std, names in preprocess.RAW_COLUMN_CANDIDATES.items() if any(c in raw.columns for c in names)}
    region_col, ym_col = used["region"], used["ym"]
    target_rows = raw.index[raw[region_col].str.contains("이천|청주")][:2]
    other_rows = raw.index[~raw[region_col].str.contains("이천|청주")][:1]
    assert len(target_rows) == 2 and len(other_rows) == 1, "예시 파일에 이천, 청주와 그 밖의 지역 행이 있어야 한다"

    raw.loc[target_rows, region_col] = raw.loc[target_rows, region_col] + " 홍길동 010-1234-5678"
    raw.loc[other_rows, region_col] = "hong.gildong@example.com"
    unused_cols = [c for c in raw.columns if c not in set(used.values()) | {"collected_at"}]
    raw.loc[target_rows, unused_cols] = "900101-1234567"  # 정제에 쓰지 않는 열(품목명, 건수 등)에도 심는다
    try:
        cleaned = preprocess.clean_exports(raw)
    except ValueError:
        return  # 형식 검사에서 거절: 저장도, 집계도, LLM 전송도 되지 않는다

    assert not find_pii(cleaned.to_csv(index=False)), "PII가 정제 결과에 남았다"
    assert set(cleaned["region"]) <= set(preprocess.ALLOWED_REGIONS)
    kept = set(zip(cleaned["ym"], cleaned["region"]))
    for idx in target_rows:  # PII를 심은 이천, 청주 행도 버려지지 않고 지역 이름만 남는다
        key = (preprocess._parse_ym(raw.at[idx, ym_col]), preprocess._normalize_region(raw.at[idx, region_col]))
        assert key in kept, key


# 토큰 사용 리포트 (LIVE 모드에서만). 위 테스트들이 남긴 USAGE_LOG를 쓰므로 파일 맨 끝에 둔다.

def _price(model: str, prompt_tokens: int) -> tuple | None:
    for name, price in PRICES.items():
        if model.startswith(name):
            if name == "claude-haiku-5-5" and prompt_tokens > 100_000:
                return HAIKU_55_OVER_100K
            return price
    return None


def _cost(row: dict) -> float | None:
    cached = row["cache_creation_input_tokens"] + row["cache_read_input_tokens"]
    price = _price(row["model"], row["input_tokens"] + cached)
    if price is None:
        return None
    p_in, p_out, p_write, p_read = price
    return (row["input_tokens"] * p_in + row["output_tokens"] * p_out
            + row["cache_creation_input_tokens"] * p_write
            + row["cache_read_input_tokens"] * p_read) / 1_000_000


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _write_usage_report(rows: list[dict]) -> None:
    for row in rows:
        row["cost_usd"] = _cost(row)
    known = [r for r in rows if r["cost_usd"] is not None]
    by_kind = {k: [r for r in rows if r["기능"] == k] for k in ("브리프", "가이던스")}
    per_run_in = sum(_mean([r["input_tokens"] for r in by_kind[k]]) for k in by_kind)
    per_run_out = sum(_mean([r["output_tokens"] for r in by_kind[k]]) for k in by_kind)
    per_run_cost = sum(_mean([r["cost_usd"] for r in by_kind[k] if r["cost_usd"] is not None])
                       for k in by_kind)
    headroom = max((r["output_tokens"] / r["max_tokens"] for r in rows if r["max_tokens"]),
                   default=None)

    lines = [
        "# 15주차 토큰 사용 기록 (response.usage)",
        "",
        f"- 실행: {datetime.now():%Y-%m-%d %H:%M}, `LIVE_LLM=1 python -m pytest tests/test_pii_payload.py -v`",
        f"- 모델: {', '.join(sorted({r['model'] for r in rows}))}",
        f"- 실제 호출: {len(rows)}회 (브리프 {len(by_kind['브리프'])}, 가이던스 {len(by_kind['가이던스'])})."
        " 모든 요청은 보내기 직전 PII 검사를 통과한 것만 전송했다(최종 체크리스트 4번).",
        f"- 브리프 입력: {RUN_NOTES.get('brief', '-')}",
        f"- 가이던스 입력: {RUN_NOTES.get('guidance', '-')}",
        "",
        "| # | 기능 | 모델 | max_tokens | 입력 | 출력 | 캐시 쓰기 | 캐시 읽기 | stop_reason | 응답(초) | 비용($) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        cost = "-" if r["cost_usd"] is None else f"{r['cost_usd']:.6f}"
        lines.append(
            f"| {i} | {r['기능']} | {r['model']} | {r['max_tokens']} | {r['input_tokens']:,} | "
            f"{r['output_tokens']:,} | {r['cache_creation_input_tokens']:,} | "
            f"{r['cache_read_input_tokens']:,} | {r['stop_reason']} | {r['seconds']} | {cost} |"
        )
    lines += [
        "",
        "## 요약",
        "",
        f"- 합계: 입력 {sum(r['input_tokens'] for r in rows):,} / 출력 "
        f"{sum(r['output_tokens'] for r in rows):,} 토큰, 약 ${sum(r['cost_usd'] for r in known):.6f}",
        f"- 앱 1회 예측 실행(브리프 1번 + 가이던스 1번) 기준: 입력 약 {per_run_in:,.0f}, "
        f"출력 약 {per_run_out:,.0f} 토큰, 약 ${per_run_cost:.6f}",
        f"- 같은 조건으로 100회 실행하면 약 ${per_run_cost * 100:.4f}",
        "- 출력 여유: " + ("max_tokens 정보 없음" if headroom is None else
                         f"출력이 max_tokens의 최대 {headroom:.0%}까지 사용됨"
                         " (stop_reason이 max_tokens면 응답이 잘린 것)"),
        "- 단가(100만 토큰당 달러, Anthropic 공식 가격표 2026-11 확인): haiku-5-5 입력 0.10, 출력 0.50"
        " (요청 입력 10만 토큰 이하) / sonnet-4-6 입력 3, 출력 15 / haiku-4-5 입력 1, 출력 5",
    ]
    if len(known) < len(rows):
        lines.append("- 단가표에 없는 모델은 비용을 '-'로 두고 합계에서 뺐다. PRICES에 추가하면 계산된다.")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    USAGE_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    USAGE_JSON.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def test_token_usage_report():
    """실제 호출의 response.usage를 표로 남긴다(토큰 사용 리포트 자료)."""
    if not LIVE:
        pytest.skip("실제 response.usage는 LIVE_LLM=1로 실행할 때만 기록된다")
    assert USAGE_LOG, "기록된 실제 호출이 없다. -k로 이 테스트만 고르지 말고 파일 전체를 실행한다"
    _write_usage_report(USAGE_LOG)
    for row in USAGE_LOG:
        assert row["input_tokens"] > 0 and row["output_tokens"] > 0, row
        assert row["stop_reason"] != "max_tokens", f"출력이 max_tokens에서 잘렸다: {row}"
