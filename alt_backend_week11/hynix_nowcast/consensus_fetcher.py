"""사용자가 요청한 네이버 SK하이닉스 분기 매출 E/A 자료 수집."""

import json
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4


PAGE_URL = "https://stock.naver.com/domestic/stock/000660/info/consensus"
IFRAME_URL = (
    "https://navercomp.wisereport.co.kr/v3/company/c1050001.aspx"
    "?cmp_cd=000660&theme=light&cn="
)
TABLE_NAME = "컨센서스 목록"
STOCK_CODE = "000660"
DEFAULT_TIMEOUT_MS = 10_000
NAVIGATION_TIMEOUT_MS = 20_000
TABLE_UPDATE_TIMEOUT_MS = 15_000
DIAGNOSTICS_DIR = Path(__file__).resolve().parents[1] / "diagnostics"
_LOGGER = logging.getLogger(__name__)

_QUARTER_PATTERN = re.compile(r"^(?P<year>\d{4})Q(?P<quarter>[1-4])$")
_PERIOD_PATTERN = re.compile(
    r"^(?P<year>\d{4})\.(?P<month>0[369]|12)\((?P<marker>[AE])\)$"
)
_AMOUNT_PATTERN = re.compile(
    r"^(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?$"
)
_BLOCKED_PATTERN = re.compile(
    r"captcha|capcha|캡차|자동\s*입력\s*방지|비정상적인 접근|접근이 제한|요청이 차단|access denied",
    re.IGNORECASE,
)
_SOURCE_UNITS = {"억원": "KRW_100M"}
_ACCOUNTING_BASES = {
    "IFRS연결": "consolidated",
    "IFRS별도": "separate",
}


class _FetchFailure(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _mark_stage(trace: dict, stage: str) -> None:
    now = monotonic()
    current_stage = trace.get("stage")
    started_at = trace.get("stage_started_at")
    if current_stage and started_at is not None:
        trace["completed_stages"].append(
            {
                "stage": current_stage,
                "elapsed_ms": round((now - started_at) * 1000),
            }
        )
    trace["stage"] = stage
    trace["stage_started_at"] = now


def _mark_failure(trace: dict, exception_type: str) -> None:
    if "failure_stage" not in trace:
        started_at = trace.get("stage_started_at")
        trace["failure_stage"] = trace.get("stage")
        trace["failure_stage_elapsed_ms"] = (
            round((monotonic() - started_at) * 1000)
            if started_at is not None
            else None
        )
    trace["exception_type"] = exception_type


def _record_lifecycle_event(
    trace: dict,
    event: str,
    *,
    resource: str | None = None,
    reason: str | None = None,
) -> None:
    record = {
        "execution_id": trace["execution_id"],
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "stage": trace.get("stage"),
        "during_cleanup": trace.get("cleanup_started", False),
    }
    if resource:
        record["resource"] = resource
    if reason:
        record["reason"] = reason
    trace["lifecycle_events"].append(record)
    _LOGGER.info(
        "Playwright lifecycle event execution=%s event=%s resource=%s stage=%s cleanup=%s",
        record["execution_id"],
        event,
        resource or "-",
        record["stage"],
        record["during_cleanup"],
    )


def _safe_url(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value)
    if not parsed.scheme or not parsed.netloc:
        return value[:500]
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    query = urlencode(
        [
            (
                key,
                item
                if key.lower() in {"cmp_cd", "theme"} or (key.lower() == "cn" and not item)
                else "[REDACTED]",
            )
            for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        ]
    )
    return urlunsplit((parsed.scheme, host, parsed.path, query, ""))


def _trace_summary(
    trace: dict,
    page,
    *,
    exception_type: str | None = None,
) -> dict:
    now = monotonic()
    stages = list(trace["completed_stages"])
    current_stage = trace.get("stage")
    stage_started_at = trace.get("stage_started_at")
    if current_stage and stage_started_at is not None:
        stages.append(
            {
                "stage": current_stage,
                "elapsed_ms": round((now - stage_started_at) * 1000),
            }
        )
    return {
        "failure_stage": trace.get("failure_stage") if exception_type else None,
        "current_stage": current_stage,
        "elapsed_ms": round((now - trace["started_at"]) * 1000),
        "stage_elapsed_ms": (
            trace.get("failure_stage_elapsed_ms")
            if exception_type
            else (
                round((now - stage_started_at) * 1000)
                if stage_started_at is not None
                else None
            )
        ),
        "final_url": _safe_url(page.url) if page is not None else None,
        "document_status": trace.get("document_status"),
        "exception_type": exception_type,
        "stage_timings": stages,
        "execution_id": trace["execution_id"],
        "lifecycle_events": list(trace["lifecycle_events"]),
        "cleanup_errors": list(trace.get("cleanup_errors", [])),
    }


def _close_resources(
    page,
    context,
    browser,
    trace: dict,
    *,
    playwright_error,
    reason: str,
) -> list[dict]:
    trace["cleanup_started"] = True
    _mark_stage(trace, "cleanup_resources")
    _record_lifecycle_event(trace, "cleanup_started", reason=reason)
    cleanup_errors = []
    for resource_name, resource in (
        ("page", page),
        ("context", context),
        ("browser", browser),
    ):
        if resource is None:
            continue
        _record_lifecycle_event(
            trace,
            "explicit_close_started",
            resource=resource_name,
            reason=reason,
        )
        try:
            resource.close()
        except (playwright_error, OSError) as exc:
            cleanup_errors.append(
                {
                    "resource": resource_name,
                    "exception_type": type(exc).__name__,
                }
            )
    trace["cleanup_errors"].extend(cleanup_errors)
    return cleanup_errors


def _prepare_failure_directory(
    trace: dict,
    *,
    name_prefix: str = "fetch_failure",
) -> Path | None:
    if trace.get("diagnostics_directory"):
        return Path(trace["diagnostics_directory"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    output_dir = DIAGNOSTICS_DIR / f"{name_prefix}_{stamp}"
    try:
        output_dir.mkdir(parents=True, exist_ok=False)
    except OSError:
        trace["artifact_error"] = "OSError"
        _LOGGER.warning(
            "Naver consensus diagnostic directory could not be created at stage %s",
            trace.get("stage"),
        )
        return None
    trace["diagnostics_directory"] = str(output_dir)
    return output_dir


def _capture_failure_screenshot(trace: dict, page, playwright_error) -> None:
    output_dir = _prepare_failure_directory(trace)
    if output_dir is None or page is None:
        return
    try:
        page.screenshot(
            path=str(output_dir / "failure.png"),
            full_page=True,
            timeout=5_000,
        )
        trace["screenshot"] = str(output_dir / "failure.png")
    except (playwright_error, OSError) as exc:
        trace["screenshot_error_type"] = type(exc).__name__


def _persist_run_diagnostics(
    trace: dict,
    page,
    *,
    exception_type: str | None = None,
) -> dict:
    details = _trace_summary(trace, page, exception_type=exception_type)
    if trace.get("artifact_error"):
        details["artifact_error"] = trace["artifact_error"]
    if trace.get("screenshot"):
        details["screenshot"] = trace["screenshot"]
    if trace.get("screenshot_error_type"):
        details["screenshot_error_type"] = trace["screenshot_error_type"]
    output_dir = _prepare_failure_directory(
        trace,
        name_prefix="fetch_failure" if exception_type else "fetch_run",
    )
    if output_dir is None:
        return details
    log_path = output_dir / (
        "fetch-failure.json" if exception_type else "fetch-lifecycle.json"
    )
    try:
        log_path.write_text(
            json.dumps(details, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        details["log_path"] = str(log_path)
    except OSError as exc:
        details["artifact_error"] = type(exc).__name__
        _LOGGER.warning(
            "Naver consensus diagnostic log could not be written at stage %s",
            details["failure_stage"],
        )
    return details


def _quarter_parts(target_quarter: str) -> tuple[int, int]:
    if not isinstance(target_quarter, str):
        raise ValueError("대상 분기는 YYYYQn 형식이어야 합니다.")
    match = _QUARTER_PATTERN.fullmatch(target_quarter)
    if match is None:
        raise ValueError("대상 분기는 YYYYQn 형식이어야 합니다.")
    return int(match.group("year")), int(match.group("quarter"))


def _normalize_text(value: str) -> str:
    return " ".join(value.split())


def _parse_table_rows(raw_rows: list[list[str]]) -> tuple[list[str], list[dict], str]:
    header_index = None
    headers = None
    for index, row in enumerate(raw_rows):
        cells = [_normalize_text(cell) for cell in row]
        if (
            cells
            and cells[0] == "재무연월"
            and any(cell.startswith("매출액") for cell in cells)
        ):
            header_index = index
            headers = cells
            break
    if headers is None or header_index is None:
        raise _FetchFailure(
            "validation_error",
            "네이버 표에서 재무연월·매출액 헤더를 확인할 수 없습니다.",
        )

    revenue_columns = [
        (index, value)
        for index, value in enumerate(headers)
        if value.startswith("매출액")
    ]
    if len(revenue_columns) != 1:
        raise _FetchFailure(
            "validation_error",
            "매출액 열 제목을 하나로 특정할 수 없습니다.",
        )
    revenue_index, revenue_header = revenue_columns[0]
    unit_match = re.search(r"\(([^()]+)\)", revenue_header)
    if unit_match is None:
        raise _FetchFailure("validation_error", "매출액 단위를 확인할 수 없습니다.")
    source_unit = unit_match.group(1).strip()
    if source_unit not in _SOURCE_UNITS:
        raise _FetchFailure(
            "validation_error",
            "현재 지원하는 매출액 단위가 아닙니다.",
        )

    period_index = headers.index("재무연월")
    accounting_columns = [
        index for index, value in enumerate(headers) if value == "주재무제표"
    ]
    if len(accounting_columns) != 1:
        raise _FetchFailure(
            "validation_error",
            "회계 기준 열을 하나로 특정할 수 없습니다.",
        )
    accounting_index = accounting_columns[0]

    rows = []
    for raw_row in raw_rows[header_index + 1 :]:
        cells = [_normalize_text(cell) for cell in raw_row]
        if len(cells) <= max(period_index, revenue_index, accounting_index):
            continue
        period_match = _PERIOD_PATTERN.fullmatch(cells[period_index])
        if period_match is None:
            continue
        rows.append(
            {
                "period_label": cells[period_index],
                "year": int(period_match.group("year")),
                "month": int(period_match.group("month")),
                "marker": period_match.group("marker"),
                "revenue_value": cells[revenue_index],
                "accounting_basis_source_text": cells[accounting_index],
                "raw_row": cells,
            }
        )
    if not rows:
        raise _FetchFailure(
            "validation_error",
            "분기 매출 기간 행을 확인할 수 없습니다.",
        )
    return headers, rows, source_unit


def _is_quarterly_view(rows: list[dict]) -> bool:
    return any(row["month"] in {3, 6, 9} for row in rows)


def _extract_target_row(
    target_quarter: str,
    rows: list[dict],
    *,
    source_unit: str,
    collected_at: str,
) -> dict:
    year, quarter = _quarter_parts(target_quarter)
    target_month = quarter * 3
    matches = [
        row
        for row in rows
        if row["year"] == year and row["month"] == target_month
    ]
    if not matches:
        return {
            "status": "not_found",
            "message": "선택한 분기의 매출 행이 표에 없습니다.",
            "stock_code": STOCK_CODE,
            "target_quarter": target_quarter,
            "source_as_of": None,
            "collected_at": collected_at,
        }
    if len(matches) != 1:
        raise _FetchFailure(
            "validation_error",
            "선택한 분기에 해당하는 표 행이 하나가 아닙니다.",
        )

    row = matches[0]
    revenue_value = row["revenue_value"]
    if not _AMOUNT_PATTERN.fullmatch(revenue_value):
        raise _FetchFailure(
            "validation_error",
            "선택한 분기의 매출액 형식이 올바르지 않습니다.",
        )
    try:
        amount = Decimal(revenue_value.replace(",", ""))
    except InvalidOperation as exc:
        raise _FetchFailure(
            "validation_error",
            "선택한 분기의 매출액을 Decimal로 읽을 수 없습니다.",
        ) from exc
    if not amount.is_finite() or amount <= 0:
        raise _FetchFailure(
            "validation_error",
            "선택한 분기의 매출액이 유효한 양수가 아닙니다.",
        )

    accounting_text = row["accounting_basis_source_text"]
    accounting_basis = _ACCOUNTING_BASES.get(accounting_text)
    if accounting_basis is None:
        raise _FetchFailure(
            "validation_error",
            "지원하는 회계 기준(IFRS연결/IFRS별도)을 확인할 수 없습니다.",
        )
    estimate_marker = row["marker"]
    data_type = "consensus" if estimate_marker == "E" else "actual"
    is_estimate = data_type == "consensus"
    message = (
        "네이버 분기 컨센서스를 불러왔습니다. 저장 전 미리보기를 확인해 주세요."
        if is_estimate
        else "네이버 분기 확정 실적을 불러왔습니다. 저장 전 미리보기를 확인해 주세요."
    )
    return {
        "status": "ok",
        "message": message,
        "stock_code": STOCK_CODE,
        "target_quarter": target_quarter,
        "period_label": row["period_label"],
        "revenue_value": revenue_value,
        "revenue_decimal": format(amount, "f"),
        "revenue_unit": _SOURCE_UNITS[source_unit],
        "source_unit": source_unit,
        "estimate_marker": estimate_marker,
        "data_type": data_type,
        "is_estimate": is_estimate,
        "accounting_basis": accounting_basis,
        "accounting_basis_source_text": accounting_text,
        "source_as_of": None,
        "collected_at": collected_at,
        "source_name": "네이버 증권",
        "source_url": PAGE_URL,
        "iframe_url": IFRAME_URL,
    }


_INSPECT_DOM_SCRIPT = r"""
() => {
  const headingElements = Array.from(document.querySelectorAll(
    "h1, h2, h3, h4, h5, h6, [role='heading']"
  ));
  const sectionHeadingFor = target => {
    const preceding = headingElements.filter(heading =>
      heading.innerText &&
      (heading.compareDocumentPosition(target) & Node.DOCUMENT_POSITION_FOLLOWING)
    ).map(heading => {
      const tagLevel = /^H([1-6])$/.exec(heading.tagName);
      return {
        text: (heading.innerText || "").trim().replace(/\s+/g, " "),
        level: tagLevel
          ? Number(tagLevel[1])
          : Number(heading.getAttribute("aria-level") || 99)
      };
    }).filter(heading => heading.text);
    if (!preceding.length) return null;
    const minimumLevel = Math.min(...preceding.map(heading => heading.level));
    const candidates = preceding.filter(heading => heading.level === minimumLevel);
    return candidates[candidates.length - 1];
  };
  const allTables = Array.from(document.querySelectorAll("table"));
  const tables = allTables.map((table, domIndex) => {
    const rows = Array.from(table.querySelectorAll("tr"));
    const header = rows.map(row =>
      Array.from(row.querySelectorAll("th, td"))
        .map(cell => (cell.innerText || "").trim().replace(/\s+/g, " "))
    ).find(cells =>
      cells.length &&
      cells[0] === "재무연월" &&
      cells.some(cell => cell.startsWith("매출액"))
    );
    return header ? {
      dom_index: domIndex,
      id: table.id || "",
      headers: header,
      section_heading: sectionHeadingFor(table)
    } : null;
  }).filter(Boolean);
  const controls = Array.from(document.querySelectorAll("a"))
    .filter(anchor => (anchor.innerText || "").trim() === "분기")
    .map(anchor => {
      const ancestors = [];
      let node = anchor.parentElement;
      let depth = 1;
      while (node && depth <= 8) {
        const matchingTables = allTables
          .map((table, domIndex) => {
            const hasRevenuePeriodHeader = tables.some(item => item.dom_index === domIndex);
            return hasRevenuePeriodHeader && node.contains(table) ? domIndex : null;
          })
          .filter(index => index !== null);
        ancestors.push({depth, matching_tables: matchingTables});
        node = node.parentElement;
        depth += 1;
      }
      const item = anchor.closest("li");
      return {
        id: item ? item.id : "",
        section_heading: sectionHeadingFor(anchor),
        ancestors
      };
    });
  return {tables, controls};
}
"""


def _select_control(dom_info: dict) -> tuple[int, int]:
    tables = dom_info.get("tables", [])
    controls = dom_info.get("controls", [])
    if len(tables) != 1 or not tables[0].get("section_heading"):
        raise _FetchFailure(
            "validation_error",
            "재무연월·매출액 표와 그 섹션 제목을 하나로 특정할 수 없습니다.",
        )
    target_table = tables[0]
    target_section = target_table["section_heading"]
    candidates = []
    for index, control in enumerate(controls):
        if control.get("section_heading") != target_section:
            continue
        for ancestor in control.get("ancestors", []):
            matching_tables = ancestor.get("matching_tables", [])
            if matching_tables:
                if matching_tables == [target_table["dom_index"]]:
                    candidates.append((index, ancestor["depth"]))
                break
    if not candidates:
        raise _FetchFailure(
            "validation_error",
            "매출액 표와 연결된 분기 선택 요소를 찾지 못했습니다.",
        )
    nearest_depth = min(depth for _, depth in candidates)
    nearest = [index for index, depth in candidates if depth == nearest_depth]
    if len(nearest) != 1:
        raise _FetchFailure(
            "validation_error",
            "매출액 표와 연결된 분기 선택 요소가 하나로 특정되지 않습니다.",
        )
    return nearest[0], target_table["dom_index"]


def _table_snapshot(table) -> list[list[str]]:
    return [
        [
            _normalize_text(value)
            for value in row.locator("th, td").all_inner_texts()
        ]
        for row in table.locator("tr").all()
    ]


_WAIT_FOR_QUARTER_TABLE_SCRIPT = r"""
([initialText, expectedSection, expectedHeaders]) => {
  const normalize = value => (value || "").trim().replace(/\s+/g, " ");
  const headingElements = Array.from(document.querySelectorAll(
    "h1, h2, h3, h4, h5, h6, [role='heading']"
  ));
  const sectionHeadingFor = target => {
    const preceding = headingElements.filter(heading =>
      heading.innerText &&
      (heading.compareDocumentPosition(target) & Node.DOCUMENT_POSITION_FOLLOWING)
    ).map(heading => {
      const tagLevel = /^H([1-6])$/.exec(heading.tagName);
      return {
        text: normalize(heading.innerText),
        level: tagLevel
          ? Number(tagLevel[1])
          : Number(heading.getAttribute("aria-level") || 99)
      };
    }).filter(heading => heading.text);
    if (!preceding.length) return null;
    const minimumLevel = Math.min(...preceding.map(heading => heading.level));
    const candidates = preceding.filter(heading => heading.level === minimumLevel);
    return candidates[candidates.length - 1];
  };
  const tables = Array.from(document.querySelectorAll("table")).filter(table => {
    const rows = Array.from(table.querySelectorAll("tr"));
    const header = rows.map(row =>
      Array.from(row.querySelectorAll("th, td"))
        .map(cell => normalize(cell.innerText))
    ).find(cells =>
      cells.length &&
      cells[0] === "재무연월" &&
      cells.some(cell => cell.startsWith("매출액"))
    );
    const section = sectionHeadingFor(table);
    return header
      && JSON.stringify(header) === JSON.stringify(expectedHeaders)
      && section
      && section.text === expectedSection.text
      && section.level === expectedSection.level;
  });
  if (tables.length !== 1) return false;

  const table = tables[0];
  const text = normalize(table.innerText);
  const hasQuarterRows = Array.from(table.querySelectorAll("tr")).some(row => {
    const firstCell = row.querySelector("th, td");
    return firstCell && /^\d{4}\.(?:03|06|09)\([AE]\)$/.test(
      normalize(firstCell.innerText)
    );
  });
  return text !== normalize(initialText) && hasQuarterRows;
}
"""


def _has_ae_explanation(page) -> bool:
    body_text = page.locator("body").inner_text()
    return bool(
        re.search(r"\(A\)\s*는\s*실적", body_text)
        and re.search(r"\(E\)\s*는\s*컨센서스", body_text)
    )


def _read_quarter_table(page, on_stage=None) -> dict:
    if on_stage:
        on_stage("select_quarter")
    dom_info = page.evaluate(_INSPECT_DOM_SCRIPT)
    quarter_controls = page.get_by_role("link", name="분기", exact=True)
    if len(dom_info.get("controls", [])) != quarter_controls.count():
        raise _FetchFailure(
            "validation_error",
            "분기 선택 요소의 DOM 구조를 일관되게 확인할 수 없습니다.",
        )
    selected_index, table_index = _select_control(dom_info)
    initial_descriptor = dom_info["tables"][0]
    table = page.locator("table").nth(table_index)
    headers_before, rows_before, _ = _parse_table_rows(_table_snapshot(table))
    initial_text = table.inner_text()
    initially_quarterly = _is_quarterly_view(rows_before)
    association_depth = next(
        ancestor["depth"]
        for ancestor in dom_info["controls"][selected_index]["ancestors"]
        if ancestor["matching_tables"] == [table_index]
    )

    if initially_quarterly:
        if on_stage:
            on_stage("verify_quarter_table")
        headers, rows, source_unit = _parse_table_rows(_table_snapshot(table))
        if not _has_ae_explanation(page):
            raise _FetchFailure(
                "validation_error",
                "분기 표에서 (A)/(E) 원문 설명을 확인하지 못했습니다.",
            )
        return {
            "table": table,
            "headers_before": headers_before,
            "rows_before": rows_before,
            "initial_table_dom_index": table_index,
            "selected_control_index": selected_index,
            "association_depth": association_depth,
            "clicked": False,
            "headers": headers,
            "rows": rows,
            "source_unit": source_unit,
        }

    if on_stage:
        on_stage("click_quarter")
    quarter_controls.nth(selected_index).click()
    if on_stage:
        on_stage("wait_for_quarter_table")
    page.wait_for_function(
        _WAIT_FOR_QUARTER_TABLE_SCRIPT,
        arg=[
            initial_text,
            initial_descriptor["section_heading"],
            headers_before,
        ],
        timeout=TABLE_UPDATE_TIMEOUT_MS,
    )

    if on_stage:
        on_stage("verify_quarter_table")
    updated_info = page.evaluate(_INSPECT_DOM_SCRIPT)
    matching_tables = [
        item
        for item in updated_info.get("tables", [])
        if item.get("section_heading") == initial_descriptor["section_heading"]
        and item.get("headers") == headers_before
    ]
    if len(matching_tables) != 1:
        raise _FetchFailure(
            "validation_error",
            "분기 전환 후 매출액 표를 다시 특정할 수 없습니다.",
        )
    updated_table = matching_tables[0]
    table = page.locator("table").nth(updated_table["dom_index"])
    headers, rows, source_unit = _parse_table_rows(_table_snapshot(table))
    if headers != headers_before or not _is_quarterly_view(rows):
        raise _FetchFailure(
            "validation_error",
            "표 갱신 후 분기 매출 행을 확인할 수 없습니다.",
        )
    if not _has_ae_explanation(page):
        raise _FetchFailure(
            "validation_error",
            "분기 표에서 (A)/(E) 원문 설명을 확인하지 못했습니다.",
        )
    return {
        "table": table,
        "headers_before": headers_before,
        "rows_before": rows_before,
        "initial_table_dom_index": table_index,
        "selected_control_index": selected_index,
        "association_depth": association_depth,
        "clicked": True,
        "headers": headers,
        "rows": rows,
        "source_unit": source_unit,
    }


def _collect_from_page(
    page,
    target_quarter: str,
    playwright_error,
    timeout_error,
    trace: dict,
) -> dict:
    _mark_stage(trace, "navigate_document")
    try:
        response = page.goto(
            IFRAME_URL,
            wait_until="domcontentloaded",
            timeout=NAVIGATION_TIMEOUT_MS,
        )
    except timeout_error as exc:
        trace["exception_type"] = type(exc).__name__
        raise _FetchFailure("timeout", "네이버 페이지 연결 시간이 초과되었습니다.") from exc
    except playwright_error as exc:
        trace["exception_type"] = type(exc).__name__
        raise _FetchFailure("network_error", "네이버 페이지에 연결할 수 없습니다.") from exc

    if response is None:
        raise _FetchFailure("network_error", "네이버 페이지 응답을 받지 못했습니다.")
    trace["document_status"] = response.status
    if response.status in {401, 403, 429}:
        raise _FetchFailure(
            "blocked",
            "네이버 페이지 접근이 제한되었습니다. 우회하지 않고 중단했습니다.",
        )
    if response.status >= 400:
        raise _FetchFailure("network_error", "네이버 페이지 요청이 실패했습니다.")

    _mark_stage(trace, "inspect_document")
    body = page.locator("body").inner_text(timeout=5_000)
    if _BLOCKED_PATTERN.search(body):
        raise _FetchFailure(
            "blocked",
            "네이버 페이지에서 접근 제한 또는 캡차가 감지되어 중단했습니다.",
        )

    _mark_stage(trace, "wait_for_table")
    table_role = page.get_by_role("table", name=TABLE_NAME)
    try:
        table_role.first.wait_for(state="visible", timeout=DEFAULT_TIMEOUT_MS)
    except timeout_error as exc:
        trace["exception_type"] = type(exc).__name__
        raise _FetchFailure("timeout", "네이버 컨센서스 표 로딩 시간이 초과되었습니다.") from exc
    if table_role.count() != 1:
        raise _FetchFailure(
            "validation_error",
            "네이버 컨센서스 표를 하나로 특정할 수 없습니다.",
        )

    try:
        quarter_table = _read_quarter_table(
            page,
            on_stage=lambda stage: _mark_stage(trace, stage),
        )
    except timeout_error as exc:
        trace["exception_type"] = type(exc).__name__
        raise _FetchFailure(
            "timeout",
            "분기 선택 뒤 표 내용이 갱신되지 않았습니다.",
        ) from exc

    _mark_stage(trace, "extract_target_row")
    return _extract_target_row(
        target_quarter,
        quarter_table["rows"],
        source_unit=quarter_table["source_unit"],
        collected_at=datetime.now(timezone.utc).isoformat(),
    )


def _load_playwright_api():
    from playwright.sync_api import Error, TimeoutError, sync_playwright

    return Error, TimeoutError, sync_playwright


def _failure(status: str, message: str) -> dict:
    return {"status": status, "message": message}


def _playwright_error_result(exc) -> tuple[str, str]:
    if type(exc).__name__ in {"TargetClosedError", "BrowserClosedError"}:
        return (
            "browser_disconnected",
            "수집 중 브라우저 연결이 종료되었습니다. 저장된 자료는 유지했습니다.",
        )
    return (
        "environment_error",
        "브라우저에서 네이버 자료를 읽지 못했습니다.",
    )


def fetch_naver_consensus(target_quarter: str) -> dict:
    """고정한 네이버 화면에서 SK하이닉스 분기 매출 추정치를 한 번 수집한다."""
    try:
        _quarter_parts(target_quarter)
    except ValueError as exc:
        return _failure("validation_error", str(exc))

    try:
        playwright_error, timeout_error, sync_playwright = _load_playwright_api()
    except ImportError:
        return _failure(
            "environment_error",
            "웹 수집 기능이 설치되지 않았습니다. 선택 설치 안내를 확인해 주세요.",
        )

    browser = None
    context = None
    page = None
    result = None
    trace = {
        "execution_id": uuid4().hex,
        "started_at": monotonic(),
        "completed_stages": [],
        "lifecycle_events": [],
        "cleanup_errors": [],
        "document_status": None,
    }
    _mark_stage(trace, "launch_browser")
    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(
                    channel="chrome",
                    headless=False,
                )
                browser.on(
                    "disconnected",
                    lambda *_args: _record_lifecycle_event(
                        trace, "browser_disconnected"
                    ),
                )
                _mark_stage(trace, "create_context")
                context = browser.new_context()
                context.on(
                    "close",
                    lambda *_args: _record_lifecycle_event(trace, "context_close"),
                )
                _mark_stage(trace, "create_page")
                page = context.new_page()
                page.on(
                    "close",
                    lambda *_args: _record_lifecycle_event(trace, "page_close"),
                )
                page.on(
                    "crash",
                    lambda *_args: _record_lifecycle_event(trace, "page_crash"),
                )
                page.set_default_timeout(DEFAULT_TIMEOUT_MS)

                def record_document_response(response):
                    if (
                        response.request.resource_type == "document"
                        and (urlsplit(response.url).hostname or "")
                        in {"navercomp.wisereport.co.kr", "stock.naver.com"}
                    ):
                        trace["document_status"] = response.status

                page.on(
                    "response",
                    record_document_response,
                )
            except (playwright_error, OSError) as exc:
                _mark_failure(trace, type(exc).__name__)
                result = _failure(
                    "environment_error",
                    "시스템 Chrome을 실행할 수 없습니다. Chrome 설치 상태를 확인해 주세요.",
                )
            else:
                try:
                    result = _collect_from_page(
                        page,
                        target_quarter,
                        playwright_error,
                        timeout_error,
                        trace,
                    )
                except _FetchFailure as exc:
                    exception_type = trace.get("exception_type", type(exc).__name__)
                    _mark_failure(trace, exception_type)
                    if exception_type in {"TargetClosedError", "BrowserClosedError"}:
                        status, message = (
                            "browser_disconnected",
                            "수집 중 브라우저 연결이 종료되었습니다. 저장된 자료는 유지했습니다.",
                        )
                    else:
                        status, message = exc.status, exc.message
                    result = _failure(status, message)
                except timeout_error as exc:
                    _mark_failure(trace, type(exc).__name__)
                    result = _failure("timeout", "네이버 자료 로딩 시간이 초과되었습니다.")
                except playwright_error as exc:
                    _mark_failure(trace, type(exc).__name__)
                    status, message = _playwright_error_result(exc)
                    result = _failure(status, message)
            finally:
                success_statuses = {"ok", "not_found", "not_estimate"}
                if result is not None and result.get("status") not in success_statuses:
                    _capture_failure_screenshot(trace, page, playwright_error)
                close_errors = _close_resources(
                    page,
                    context,
                    browser,
                    trace,
                    playwright_error=playwright_error,
                    reason=(
                        "completed"
                        if result is not None
                        and result.get("status") in success_statuses
                        else "failed"
                    ),
                )
                if close_errors and result is not None and result.get("status") in success_statuses:
                    _mark_failure(trace, close_errors[0]["exception_type"])
                    result = _failure(
                        "environment_error",
                        "수집 후 브라우저 자원을 정상 종료하지 못했습니다.",
                    )
                    _capture_failure_screenshot(trace, page, playwright_error)
    except (playwright_error, OSError) as exc:
        if result is None or result.get("status") in {"ok", "not_found", "not_estimate"}:
            _mark_failure(trace, type(exc).__name__)
            status, message = _playwright_error_result(exc)
            result = _failure(status, message)
            _capture_failure_screenshot(trace, page, playwright_error)
        else:
            trace["cleanup_errors"].append(
                {"resource": "sync_playwright", "exception_type": type(exc).__name__}
            )

    if result is None:
        _mark_failure(trace, "RuntimeError")
        result = _failure(
            "environment_error",
            "브라우저 수집이 완료되지 않았습니다.",
        )
    exception_type = (
        trace.get("exception_type")
        if result.get("status") not in {"ok", "not_found", "not_estimate"}
        else None
    )
    result["diagnostics"] = _persist_run_diagnostics(
        trace,
        page,
        exception_type=exception_type,
    )
    return result
