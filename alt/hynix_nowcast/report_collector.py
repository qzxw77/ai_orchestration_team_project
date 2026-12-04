"""증권사 리포트 자동 수집: 네이버 금융 리서치(종목분석) 목록 -> PDF -> 분기 매출 추정 -> data/reports.csv.

흐름
    fetch_report_list   네이버 리서치 종목분석 목록에서 (증권사, 발간일, 원문 링크, PDF 링크)를 읽는다
    target_quarter_for  발간일 기준으로 아직 실적이 발표되지 않은 분기 (리포트가 추정하는 분기)
    extract_estimate    PDF 텍스트에서 그 분기 매출 추정과 핵심 포인트를 뽑는다 (LLM -> 표 규칙 순서)
    validate_estimate   숫자가 PDF에 실제로 있는지, 컨센서스와 너무 멀지 않은지 확인한다
    collect             위 단계를 묶어 새 리포트만 reports.csv에 더하고 수집 기록을 남긴다

저장 원칙 (문서 3의 7절과 같음)
    - 원문 텍스트, 투자의견, 목표주가, 애널리스트 이름은 저장하지 않는다. 숫자 1개와 50자 이하 요약만 저장한다.
    - 자동 수집 행은 recorded_by="auto:naver", checked_by="auto:verify"로 적어 사람이 쓴 행과 구분한다.
      checked_by의 "auto:verify"는 사람 확인이 아니라 validate_estimate 자동 검증을 통과했다는 뜻이다.
    - 검증을 통과하지 못한 리포트는 reports.csv에 넣지 않고 수집 기록(reports_collect_log.csv)에 이유를 남긴다.
"""

from __future__ import annotations

import html
import io
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from hynix_nowcast import data_loader, llm_module

logger = logging.getLogger(__name__)

NAVER_LIST_URL = "https://finance.naver.com/research/company_list.naver"
NAVER_READ_URL = "https://finance.naver.com/research/"
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (ALT report collector; educational project)"}
HTTP_TIMEOUT_SEC = 20
PDF_MAX_BYTES = 20 * 1024 * 1024
PDF_TEXT_MAX_CHARS = 15000  # LLM에 보내는 앞부분 (실적 표는 보통 1~2쪽에 있다)
AUTO_RECORDED_BY = "auto:naver"
AUTO_CHECKED_BY = "auto:verify"
REPORT_MARKER = "[리포트]"
REPORT_PROMPT_FILE = "report_extraction.txt"
CONSENSUS_BAND = (0.6, 1.6)  # 컨센서스 대비 이 배수 밖이면 단위나 분기를 잘못 읽은 것으로 본다
REVENUE_RANGE_KRW = (1e12, 1e15)  # 분기 매출 1조~1,000조 원 밖이면 오류
UNIT_MULTIPLIERS = {"조원": 1e12, "십억원": 1e9, "억원": 1e8, "백만원": 1e6}
DEFAULT_UNIT = "십억원"  # 국내 증권사 실적 표의 가장 흔한 단위
LOG_COLUMNS = ("collected_at", "published_date", "broker", "quarter", "status", "reason", "source_url")
STATUS_ADDED = "added"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"


@dataclass(frozen=True)
class ReportItem:
    """네이버 리서치 목록의 한 줄 (제목은 저장하지 않으므로 담지 않는다)."""

    broker: str
    published_date: str  # YYYY-MM-DD
    read_url: str
    pdf_url: str | None


# =============================================================================
# 1. 목록 읽기
# =============================================================================
_ROW_PATTERN = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL_PATTERN = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_READ_LINK_PATTERN = re.compile(r'href="(company_read\.naver\?[^"]*nid=\d+[^"]*)"', re.I)
_PDF_LINK_PATTERN = re.compile(r'href="(https?://[^"]+\.pdf)"', re.I)
_DATE_PATTERN = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2})$")
_TAG_PATTERN = re.compile(r"<[^>]+>")


def parse_report_list(page_html: str) -> list[ReportItem]:
    """네이버 리서치 종목분석 목록 HTML에서 리포트 줄을 읽는다.

    열 순서: 종목명 | 제목(company_read 링크) | 증권사 | 첨부(PDF 링크) | 작성일(YY.MM.DD) | 조회수.
    구조가 바뀌어 읽을 수 없는 줄은 건너뛴다 (목록 전체가 0건이면 collect가 기록에 남긴다).

    Returns:
        ReportItem 목록 (페이지 순서 그대로).
    """
    items: list[ReportItem] = []
    for row in _ROW_PATTERN.findall(page_html):
        read = _READ_LINK_PATTERN.search(row)
        if read is None:
            continue
        cells = [_clean_cell(cell) for cell in _CELL_PATTERN.findall(row)]
        published = next((_to_iso(cell) for cell in cells if _DATE_PATTERN.match(cell)), None)
        if published is None or len(cells) < 3:
            continue
        broker = cells[2]
        if not broker:
            continue
        pdf = _PDF_LINK_PATTERN.search(row)
        items.append(
            ReportItem(
                broker=broker,
                published_date=published,
                read_url=NAVER_READ_URL + html.unescape(read.group(1)),
                pdf_url=html.unescape(pdf.group(1)) if pdf else None,
            )
        )
    return items


def fetch_report_list(item_code: str, pages: int = 1, session=None) -> list[ReportItem]:
    """네이버 리서치 종목분석 목록을 pages쪽까지 내려받아 읽는다 (페이지는 EUC-KR).

    Raises:
        requests.RequestException: 네트워크 오류 (collect가 잡아 기록에 남긴다).
    """
    session = session or _session()
    items: list[ReportItem] = []
    for page in range(1, pages + 1):
        response = session.get(
            NAVER_LIST_URL,
            params={"searchType": "itemCode", "itemCode": item_code, "page": page},
            headers=HTTP_HEADERS,
            timeout=HTTP_TIMEOUT_SEC,
        )
        response.raise_for_status()
        items.extend(parse_report_list(response.content.decode("cp949", errors="replace")))
    return items


def _clean_cell(cell: str) -> str:
    return html.unescape(_TAG_PATTERN.sub("", cell)).strip()


def _to_iso(text: str) -> str | None:
    match = _DATE_PATTERN.match(text)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(2000 + year, month, day).isoformat()
    except ValueError:
        return None


# =============================================================================
# 2. 대상 분기
# =============================================================================
def target_quarter_for(published_date: str, actuals_df: pd.DataFrame) -> str:
    """발간일까지 실적이 발표된 마지막 분기의 다음 분기를 돌려준다 (리포트가 전망하는 분기).

    예: 2026-10-29 발간 (2026Q3 실적 2026-10-28 발표) -> "2026Q4".
    발표된 분기가 하나도 없으면 발간일이 속한 분기.
    """
    announced = actuals_df.loc[actuals_df["announced_date"].astype(str) <= published_date, "quarter"]
    if len(announced) == 0:
        day = date.fromisoformat(published_date)
        return f"{day.year}Q{(day.month - 1) // 3 + 1}"
    year, quarter = int(max(announced)[:4]), int(max(announced)[-1])
    return f"{year + 1}Q1" if quarter == 4 else f"{year}Q{quarter + 1}"


# =============================================================================
# 3. PDF에서 추정치 뽑기
# =============================================================================
def pdf_to_text(pdf_bytes: bytes) -> str:
    """PDF 바이트를 텍스트로 바꾼다 (pypdf). 읽을 수 없으면 ""."""
    try:
        from pypdf import PdfReader
    except ImportError:
        logger.warning("pypdf가 없어 PDF를 읽지 못했습니다 (pip install -r requirements.txt)")
        return ""
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        return "\n".join((page.extract_text() or "") for page in reader.pages[:6])
    except Exception as exc:  # 깨진 PDF는 다양한 예외를 낸다: 이 리포트만 건너뛴다
        logger.warning("PDF 읽기 실패: %s", type(exc).__name__)
        return ""


def quarter_label_patterns(quarter: str) -> list[re.Pattern]:
    """'2026Q4'가 리포트 표에 나올 수 있는 표기 (4Q26E, 4Q26F, 4Q.26, 2026Q4, 4Q2026E, 26.4Q)."""
    year, q = quarter[:4], quarter[-1]
    yy = year[2:]
    forms = [
        rf"{q}Q\s?\.?\s?{yy}[EFP]?",
        rf"{q}Q\s?{year}[EFP]?",
        rf"{year}\s?\.?\s?Q{q}[EFP]?",
        rf"{yy}\.?\s?{q}Q[EFP]?",
    ]
    return [re.compile(rf"(?<![0-9A-Za-z]){form}(?![0-9])") for form in forms]


_ANY_QUARTER = re.compile(r"(?<![0-9A-Za-z])(?:[1-4]Q\s?\.?\s?\d{2,4}[EFP]?|\d{4}\s?\.?\s?Q[1-4][EFP]?|\d{2}\.?\s?[1-4]Q[EFP]?)(?![0-9])")
_ANY_YEAR = re.compile(r"(?<![0-9A-Za-z.])(?:20\d{2}|\d{2})[EFP]?(?![0-9A-Za-z.])")
_NUMBER = re.compile(r"-?\(?\d{1,3}(?:,\d{3})+(?:\.\d+)?\)?|-?\(?\d+(?:\.\d+)?\)?")
_REVENUE_ROW = re.compile(r"^\s*(?:매출액|매출|Revenue|Sales)\b", re.I)
_UNIT_PATTERN = re.compile(r"(?:단위\s*[:：]?\s*)?\(?\s*(조원|십억원|억원|백만원)\s*\)?")


def extract_by_table(text: str, quarter: str) -> dict | None:
    """실적 표 규칙으로 분기 매출 추정을 찾는다 (LLM이 없거나 실패할 때의 대체 경로).

    1) 분기 표기가 3개 이상 든 줄을 머리글로 보고 열(분기, 연도)을 순서대로 읽는다.
    2) 그 아래 '매출액'으로 시작하는 첫 줄의 숫자를 같은 순서로 맞춘다 (숫자 개수가 열 개수와 같을 때만).
    3) 대상 분기 열의 숫자에 머리글 위쪽에서 가장 가까운 단위를 곱한다 (없으면 십억원).

    Returns:
        {"revenue_krw": float, "raw": str, "unit": str, "method": "table"} 또는 못 찾으면 None.
    """
    lines = text.splitlines()
    targets = quarter_label_patterns(quarter)
    for index, line in enumerate(lines):
        if len(_ANY_QUARTER.findall(line)) < 3 or not any(pattern.search(line) for pattern in targets):
            continue
        columns = _header_columns(line)
        position = next((i for i, label in enumerate(columns) if any(p.fullmatch(label) for p in targets)), None)
        if position is None:
            continue
        for row in lines[index + 1 : index + 25]:
            if not _REVENUE_ROW.match(row):
                continue
            numbers = _NUMBER.findall(_REVENUE_ROW.sub("", row))
            if len(numbers) != len(columns):
                break
            raw = numbers[position]
            value = _to_number(raw)
            if value is None:
                break
            unit = _nearest_unit(lines, index)
            return {"revenue_krw": value * UNIT_MULTIPLIERS[unit], "raw": raw, "unit": unit, "method": "table"}
    return None


def _header_columns(line: str) -> list[str]:
    """머리글 줄에서 분기, 연도 열 이름을 왼쪽부터 읽는다."""
    spans = [(m.start(), m.group(0).strip()) for m in _ANY_QUARTER.finditer(line)]
    taken = [(start, start + len(label)) for start, label in spans]
    for match in _ANY_YEAR.finditer(line):
        if not any(a <= match.start() < b for a, b in taken):
            spans.append((match.start(), match.group(0).strip()))
    return [label for _, label in sorted(spans)]


def _nearest_unit(lines: list[str], header_index: int) -> str:
    for line in reversed(lines[max(0, header_index - 8) : header_index + 1]):
        match = _UNIT_PATTERN.search(line)
        if match and ("단위" in line or "(" in line):
            return match.group(1)
    return DEFAULT_UNIT


def _to_number(raw: str) -> float | None:
    text = raw.replace(",", "").strip()
    negative = text.startswith("-") or text.startswith("(")
    text = text.strip("-()")
    try:
        value = float(text)
    except ValueError:
        return None
    return -value if negative else value


def extract_by_llm(text: str, quarter: str) -> dict | None:
    """LLM(llm_module._call_llm)으로 분기 매출 추정과 50자 이하 핵심 포인트를 뽑는다.

    USE_MOCK=true면 mock 응답이 비어 None을 돌려준다 (규칙 경로로 넘어감).

    Returns:
        {"revenue_krw", "raw", "unit", "key_point", "method": "llm"} 또는 None.
    """
    prompt = llm_module._read_prompt(REPORT_PROMPT_FILE)
    data = json.dumps({"target_quarter": quarter, "report_text": text[:PDF_TEXT_MAX_CHARS]}, ensure_ascii=False)
    result = llm_module._call_llm(prompt, REPORT_MARKER, data)
    parsed = llm_module._parse_json_object(result.get("text"))
    if not parsed or parsed.get("revenue") in (None, ""):
        return None
    raw = str(parsed.get("revenue")).strip()
    unit = str(parsed.get("unit") or DEFAULT_UNIT).replace(" ", "")
    value = _to_number(raw)
    if value is None or unit not in UNIT_MULTIPLIERS:
        return None
    return {
        "revenue_krw": value * UNIT_MULTIPLIERS[unit],
        "raw": raw,
        "unit": unit,
        "key_point": clean_key_point(parsed.get("key_point")),
        "method": "llm",
    }


def clean_key_point(value: object) -> str:
    """핵심 포인트를 한 줄 50자 이하로 정리한다 (줄바꿈, 투자의견, 목표주가 표현 제거)."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"(목표\s?주가|투자\s?의견|매수|매도|Buy|BUY|Hold|HOLD)[^,·]*", "", text).strip(" ,·")
    return text[: data_loader.KEY_POINT_MAX_LEN]


# =============================================================================
# 4. 검증
# =============================================================================
def validate_estimate(estimate: dict, text: str, consensus_krw: float | None) -> str | None:
    """뽑은 추정치를 검증한다. 통과하면 None, 아니면 실패 이유 한 줄.

    - 숫자 원문(raw)이 PDF 텍스트에 그대로 있어야 한다 (LLM이 만든 숫자를 막는다)
    - 분기 매출 1조~1,000조 원
    - 컨센서스가 있으면 0.6~1.6배 (단위, 분기를 잘못 읽은 경우를 막는다)
    """
    raw_digits = estimate["raw"].replace(",", "")
    if raw_digits not in text.replace(",", ""):
        return f"숫자 {estimate['raw']}가 PDF 본문에 없음"
    value = estimate["revenue_krw"]
    if not REVENUE_RANGE_KRW[0] <= value <= REVENUE_RANGE_KRW[1]:
        return f"매출 {value / 1e12:,.1f}조 원: 범위 밖 (단위 {estimate['unit']} 확인)"
    if consensus_krw:
        ratio = value / consensus_krw
        if not CONSENSUS_BAND[0] <= ratio <= CONSENSUS_BAND[1]:
            return f"컨센서스 대비 {ratio:.2f}배: 분기나 단위 오인 가능"
    return None


# =============================================================================
# 5. 묶어서 실행
# =============================================================================
def collect(
    data_dir: Path,
    item_code: str = "000660",
    pages: int = 1,
    since: str | None = None,
    session=None,
    now: datetime | None = None,
) -> dict:
    """새 리포트만 골라 reports.csv에 더하고 수집 기록을 남긴다.

    Args:
        data_dir: data 폴더 (reports.csv, actuals.csv, consensus.csv, reports_collect_log.csv).
        item_code: 종목 코드 (SK하이닉스 000660). 다른 수출 기업도 코드만 바꾸면 된다.
        pages: 목록 몇 쪽까지 볼지 (한 쪽 약 30건).
        since: 이 날짜(YYYY-MM-DD) 이전 발간분은 건너뛴다. None이면 제한 없음.

    Returns:
        {"added": int, "skipped": int, "failed": int, "log": DataFrame(이번 실행 기록)}.
        reports.csv는 새 행이 있을 때만 다시 쓰고, 쓰기 전에 load_reports로 전체를 검증한다.
    """
    data_dir = Path(data_dir)
    session = session or _session()
    now = now or datetime.now()
    reports_path = data_dir / "reports.csv"
    reports = data_loader.load_reports(str(reports_path))
    actuals = data_loader.load_actuals(str(data_dir / "actuals.csv"))
    try:
        consensus = data_loader.load_consensus(str(data_dir / "consensus.csv"))
    except FileNotFoundError:
        consensus = None
    existing = {(row.broker, row.published_date) for row in reports.itertuples()}
    known_urls = set(reports["source_url"])

    log: list[dict] = []
    new_rows: list[dict] = []

    def record(item: ReportItem, quarter: str, status: str, reason: str) -> None:
        log.append({
            "collected_at": now.strftime("%Y-%m-%d %H:%M"), "published_date": item.published_date,
            "broker": item.broker, "quarter": quarter, "status": status, "reason": reason,
            "source_url": item.read_url,
        })

    try:
        items = fetch_report_list(item_code, pages=pages, session=session)
    except Exception as exc:  # 네트워크, 차단: 기록만 남기고 reports.csv는 그대로 둔다
        log.append({"collected_at": now.strftime("%Y-%m-%d %H:%M"), "published_date": "", "broker": "",
                    "quarter": "", "status": STATUS_FAILED, "reason": f"목록 읽기 실패: {type(exc).__name__}",
                    "source_url": NAVER_LIST_URL})
        items = []
    if not items and not log:
        log.append({"collected_at": now.strftime("%Y-%m-%d %H:%M"), "published_date": "", "broker": "",
                    "quarter": "", "status": STATUS_FAILED, "reason": "목록 0건 (페이지 구조 변경 확인)",
                    "source_url": NAVER_LIST_URL})

    for item in items:
        if since and item.published_date < since:
            continue
        quarter = target_quarter_for(item.published_date, actuals)
        if (item.broker, item.published_date) in existing or item.read_url in known_urls:
            continue  # 이미 있는 리포트 (사람이 넣었든 자동이든): 기록도 남기지 않는다
        if item.pdf_url is None:
            record(item, quarter, STATUS_SKIPPED, "PDF 첨부 없음")
            continue
        text = _download_pdf_text(item.pdf_url, session)
        if not text:
            record(item, quarter, STATUS_FAILED, "PDF 내려받기 또는 읽기 실패")
            continue
        estimate = extract_by_llm(text, quarter) or extract_by_table(text, quarter)
        if estimate is None:
            record(item, quarter, STATUS_FAILED, f"{quarter} 매출 추정을 찾지 못함 (팀 수기 입력 필요)")
            continue
        consensus_value = _latest_consensus(consensus, quarter, item.published_date)
        problem = validate_estimate(estimate, text, consensus_value)
        if problem:
            record(item, quarter, STATUS_FAILED, problem)
            continue
        key_point = estimate.get("key_point") or f"{quarter} 매출 {estimate['revenue_krw'] / 1e12:,.1f}조 원 전망 (요약 필요)"
        new_rows.append({
            "quarter": quarter, "broker": item.broker, "published_date": item.published_date,
            "report_revenue_krw": f"{estimate['revenue_krw']:.0f}", "key_point": clean_key_point(key_point),
            "source_url": item.read_url, "recorded_by": AUTO_RECORDED_BY, "checked_by": AUTO_CHECKED_BY,
        })
        existing.add((item.broker, item.published_date))
        record(item, quarter, STATUS_ADDED, f"{estimate['method']} · {estimate['raw']} {estimate['unit']}")

    if new_rows:
        _append_reports(reports_path, new_rows)
    run_log = pd.DataFrame(log, columns=list(LOG_COLUMNS))
    _append_log(data_dir / "reports_collect_log.csv", run_log)
    counts = run_log["status"].value_counts().to_dict()
    return {
        "added": int(counts.get(STATUS_ADDED, 0)),
        "skipped": int(counts.get(STATUS_SKIPPED, 0)),
        "failed": int(counts.get(STATUS_FAILED, 0)),
        "log": run_log,
    }


def _session():
    import requests

    return requests.Session()


def _download_pdf_text(url: str, session) -> str:
    try:
        response = session.get(url, headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT_SEC)
        response.raise_for_status()
    except Exception as exc:
        logger.warning("PDF 내려받기 실패: %s", type(exc).__name__)
        return ""
    if len(response.content) > PDF_MAX_BYTES:
        return ""
    return pdf_to_text(response.content)


def _latest_consensus(consensus: pd.DataFrame | None, quarter: str, as_of: str) -> float | None:
    if consensus is None:
        return None
    rows = consensus.loc[(consensus["quarter"] == quarter) & (consensus["consensus_date"] <= as_of)]
    if len(rows) == 0:
        rows = consensus.loc[consensus["quarter"] == quarter]  # 발간 뒤 값이라도 단위 확인용으로는 쓸 수 있다
    if len(rows) == 0:
        return None
    return float(rows.sort_values("consensus_date")["consensus_revenue_krw"].iloc[-1])


def _append_reports(path: Path, rows: list[dict]) -> None:
    """기존 파일 뒤에 새 행을 붙이고, 임시 파일로 전체를 검증한 뒤 바꿔 넣는다."""
    current = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    merged = pd.concat([current, pd.DataFrame(rows, columns=current.columns)], ignore_index=True)
    merged = merged.sort_values(["quarter", "published_date", "broker"], kind="stable")
    temp = path.with_suffix(".tmp.csv")
    merged.to_csv(temp, index=False, encoding="utf-8")
    try:
        data_loader.load_reports(str(temp))  # 계약 위반이면 ValueError: 원래 파일은 그대로
    except ValueError:
        temp.unlink(missing_ok=True)
        raise
    temp.replace(path)


def _append_log(path: Path, run_log: pd.DataFrame) -> None:
    if len(run_log) == 0:
        return
    if path.exists():
        previous = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        run_log = pd.concat([previous, run_log.astype(str)], ignore_index=True)
    run_log.tail(2000).to_csv(path, index=False, encoding="utf-8")
