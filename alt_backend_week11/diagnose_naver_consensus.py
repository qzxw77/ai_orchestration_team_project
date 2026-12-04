"""일회성 Playwright 진단: 네이버 증권 분기 매출 컨센서스 표를 읽는다."""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from hynix_nowcast import consensus_fetcher

PAGE_URL = consensus_fetcher.PAGE_URL
OBSERVED_IFRAME_URL = consensus_fetcher.IFRAME_URL
IFRAME_SELECTOR = 'iframe[title="컨센서스"]'
TABLE_NAME = consensus_fetcher.TABLE_NAME
DIAGNOSTIC_DIR = Path(__file__).resolve().parent / "diagnostics"
PERIOD_PATTERN = re.compile(r"^(?P<year>\d{4})\.(?P<month>\d{2})\((?P<marker>[AE])\)$")
QUARTER_PATTERN = re.compile(r"^(?P<year>\d{4})Q(?P<quarter>[1-4])$")
SENSITIVE_TEXT_PATTERN = re.compile(
    r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*|"
    r"\b(?:sk-ant-|sk-)[A-Za-z0-9_-]{8,}|"
    r"((?:token|auth|secret|signature|cookie|session|csrf|password|credential|nonce)"
    r"\s*[:=]\s*)[^\s&\"'<>]+"
)
BLOCKED_PATTERN = re.compile(
    r"captcha|capcha|캡차|자동\s*입력\s*방지|비정상적인 접근|접근이 제한|요청이 차단|access denied",
    re.IGNORECASE,
)


class DiagnosticFailure(Exception):
    def __init__(self, stage: str, message: str, status: str = "error"):
        super().__init__(message)
        self.stage = stage
        self.status = status


def _record_lifecycle_event(
    state: dict,
    event: str,
    *,
    resource: str | None = None,
    reason: str | None = None,
) -> None:
    record = {
        "execution_id": state["execution_id"],
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "stage": state["get_stage"](),
        "during_cleanup": state["cleanup_started"],
    }
    if resource:
        record["resource"] = resource
    if reason:
        record["reason"] = reason
    state["events"].append(record)


def _attach_lifecycle_event(resource, event_name: str, state: dict, event: str) -> None:
    resource.on(
        event_name,
        lambda *_args: _record_lifecycle_event(state, event),
    )


def _safe_close_resources(
    page,
    context,
    browser,
    state: dict,
    *,
    reason: str,
) -> list[dict]:
    state["cleanup_started"] = True
    _record_lifecycle_event(state, "cleanup_started", reason=reason)
    errors = []
    for resource_name, resource in (
        ("page", page),
        ("context", context),
        ("browser", browser),
    ):
        if resource is None:
            continue
        _record_lifecycle_event(
            state,
            "explicit_close_started",
            resource=resource_name,
            reason=reason,
        )
        try:
            resource.close()
        except (PlaywrightError, OSError) as exc:
            errors.append(
                {"resource": resource_name, "exception_type": type(exc).__name__}
            )
    state["cleanup_errors"].extend(errors)
    return errors


def _normalize_text(value: str) -> str:
    return " ".join(value.split())


def _safe_url(value: str) -> str:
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


def _safe_text(value: str, limit: int = 1000) -> str:
    text = SENSITIVE_TEXT_PATTERN.sub(
        lambda match: (
            (match.group(1) or match.group(2) or "") + "[REDACTED]"
        ),
        value,
    )
    text = re.sub(
        r"https?://[^\s\"'<>]+",
        lambda match: _safe_url(match.group(0)),
        text,
    )
    return text[:limit]


def _safe_html(value: str) -> str:
    html = _safe_text(value, limit=len(value) + 1)
    return re.sub(
        r"(?is)(<input\b[^>]*\bvalue\s*=\s*)([\"']).*?\2",
        r'\1"[REDACTED]"',
        html,
    )


def _quarter_parts(target_quarter: str) -> tuple[int, int]:
    match = QUARTER_PATTERN.fullmatch(target_quarter)
    if not match:
        raise ValueError("분기는 YYYYQn 형식이어야 합니다. 예: 2026Q4")
    return int(match.group("year")), int(match.group("quarter"))


def _read_consensus_table(table) -> tuple[list[str], list[dict], str]:
    raw_rows = [
        row.locator("th, td").all_inner_texts()
        for row in table.locator("tr").all()
    ]
    try:
        headers, rows, unit = consensus_fetcher._parse_table_rows(raw_rows)
    except consensus_fetcher._FetchFailure as exc:
        raise DiagnosticFailure("read_table", exc.message) from exc
    return headers, [
        {
            **row,
            "revenue_text": row["revenue_value"],
            "accounting_text": row["accounting_basis_source_text"],
            "cells": row["raw_row"],
        }
        for row in rows
    ], unit


def _lookup_quarter(
    target_quarter: str,
    rows: list[dict],
    *,
    stock_code: str,
    unit: str,
    iframe_url: str,
    collected_at: str | None = None,
) -> dict:
    collected_at = collected_at or datetime.now(timezone.utc).isoformat()
    try:
        extracted = consensus_fetcher._extract_target_row(
            target_quarter,
            rows,
            source_unit=unit,
            collected_at=collected_at,
        )
    except consensus_fetcher._FetchFailure as exc:
        raise DiagnosticFailure("lookup_quarter", exc.message) from exc
    if extracted["status"] == "not_found":
        return {"status": "not_found", "target_quarter": target_quarter, "record": None}
    year, quarter = _quarter_parts(target_quarter)
    target_month = quarter * 3
    row = next(
        row
        for row in rows
        if row["year"] == year and row["month"] == target_month
    )
    evidence = {
        "period_label": row["period_label"],
        "revenue_header_value": row["revenue_text"],
        "accounting_basis_value": row["accounting_text"],
        "raw_row": row["cells"],
    }
    return {
        "status": "ok",
        "target_quarter": target_quarter,
        "record": {
            "stock_code": stock_code,
            "target_quarter": target_quarter,
            "data_type": extracted["data_type"],
            "revenue_value": extracted["revenue_value"],
            "revenue_decimal": extracted["revenue_decimal"],
            "revenue_unit": extracted["revenue_unit"],
            "source_unit": extracted["source_unit"],
            "estimate_marker": extracted["estimate_marker"],
            "is_estimate": extracted["is_estimate"],
            "accounting_basis": extracted["accounting_basis"],
            "accounting_basis_source_text": row["accounting_text"],
            "source_as_of": extracted["source_as_of"],
            "source_as_of_note": "분기 컨센서스 표 행에 자료 기준일이 없어 None",
            "collected_at": extracted["collected_at"],
            "source_page": PAGE_URL,
            "iframe_url": iframe_url,
        },
        "browser_row": evidence,
    }


def _block_reason(text: str) -> str | None:
    match = BLOCKED_PATTERN.search(text)
    return match.group(0) if match else None


def _attach_events(page, page_label: str, events: dict) -> None:
    relevant_types = {"document", "xhr", "fetch"}

    def request_handler(request):
        parsed = urlsplit(request.url)
        if (
            request.resource_type == "document"
            and parsed.hostname in {"stock.naver.com", "navercomp.wisereport.co.kr"}
        ):
            events["document_requests"].append(
                {"page": page_label, "url": _safe_url(request.url)}
            )

    def response_handler(response):
        request = response.request
        parsed = urlsplit(response.url)
        if (
            request.resource_type == "document"
            and parsed.hostname in {"stock.naver.com", "navercomp.wisereport.co.kr"}
        ):
            events["document_responses"].append(
                {
                    "page": page_label,
                    "url": _safe_url(response.url),
                    "status": response.status,
                }
            )

    def failed_handler(request):
        parsed = urlsplit(request.url)
        if (
            request.resource_type in relevant_types
            and parsed.hostname
            in {
                "stock.naver.com",
                "navercomp.wisereport.co.kr",
                "financial-vn.pstatic.net",
            }
            and len(events["requestfailed"]) < 40
        ):
            failure = getattr(request, "failure", None)
            events["requestfailed"].append(
                {
                    "page": page_label,
                    "resource_type": request.resource_type,
                    "url": _safe_url(request.url),
                    "failure": _safe_text(str(failure or "unknown"), 300),
                }
            )

    def pageerror_handler(error):
        if len(events["page_errors"]) < 30:
            events["page_errors"].append(
                {"page": page_label, "message": _safe_text(str(error), 500)}
            )

    def console_handler(message):
        if message.type == "error" and len(events["console_errors"]) < 30:
            location = message.location
            events["console_errors"].append(
                {
                    "page": page_label,
                    "message": _safe_text(message.text, 500),
                    "location": {
                        "url": _safe_url(location["url"]) if location.get("url") else "",
                        "line": location.get("lineNumber"),
                        "column": location.get("columnNumber"),
                    },
                }
            )

    page.on("request", request_handler)
    page.on("response", response_handler)
    page.on("requestfailed", failed_handler)
    page.on("pageerror", pageerror_handler)
    page.on("console", console_handler)


def _frame_text(frame, max_length: int = 800) -> str:
    try:
        return _safe_text(frame.locator("body").inner_text(timeout=3_000), max_length)
    except (PlaywrightError, OSError) as exc:
        return f"[body unavailable: {type(exc).__name__}]"


def _page_frame_report(page) -> dict:
    frame_reports = []
    target_frame_report = None
    for frame in page.frames:
        parsed = urlsplit(frame.url)
        report = {
            "name": _safe_text(frame.name, 100),
            "url": _safe_url(frame.url),
            "is_main_frame": frame == page.main_frame,
            "child_frames": [
                {"name": _safe_text(child.name, 100), "url": _safe_url(child.url)}
                for child in frame.child_frames
            ],
        }
        if parsed.hostname == "navercomp.wisereport.co.kr":
            try:
                report["document_title"] = _safe_text(frame.title(), 200)
            except PlaywrightError as exc:
                report["document_title_error"] = type(exc).__name__
            report["body_text"] = _frame_text(frame)
            target_frame_report = report
        frame_reports.append(report)
    return {
        "page_title": _safe_text(page.title(), 200),
        "frames": frame_reports,
        "consensus_frame": target_frame_report,
    }


def _iframe_dom_report(page) -> tuple[list[dict], object | None, object | None, str | None]:
    locator = page.locator("iframe")
    dom_iframes = []
    target_locator = None
    target_frame = None
    target_src = None
    for index in range(locator.count()):
        element = locator.nth(index)
        title = element.get_attribute("title") or ""
        src = element.get_attribute("src") or ""
        handle = element.element_handle()
        connected_frame = handle.content_frame() if handle else None
        report = {
            "title": _safe_text(title, 100),
            "src": _safe_url(src) if src else "",
            "frame_connected": bool(
                connected_frame and any(frame == connected_frame for frame in page.frames)
            ),
            "frame_url": _safe_url(connected_frame.url) if connected_frame else "",
        }
        dom_iframes.append(report)
        if title == "컨센서스":
            target_locator = element
            target_frame = connected_frame
            target_src = src or None
    return dom_iframes, target_locator, target_frame, target_src


def _table_dom_summary(root) -> dict:
    tables = root.get_by_role("table").all()
    summaries = []
    for table in tables:
        row_texts = []
        for row in table.locator("tr").all()[:3]:
            row_texts.append(
                [_normalize_text(text) for text in row.locator("th, td").all_inner_texts()]
            )
        flattened = [cell for row in row_texts for cell in row]
        if any("재무연월" in cell for cell in flattened):
            summaries.append(
                {
                    "accessible_name": _safe_text(table.get_attribute("aria-label") or "", 100),
                    "header_rows": row_texts,
                    "row_count": table.locator("tr").count(),
                }
            )
    return {
        "accessible_table_count": root.get_by_role("table", name=TABLE_NAME).count(),
        "quarter_link_count": root.get_by_role(
            "link", name="분기", exact=True
        ).count(),
        "consensus_table_headers": summaries,
    }


def _inspect_quarter_controls(page) -> list[dict]:
    links = page.get_by_role("link", name="분기", exact=True)
    inspection = []
    inspect_link = """
    element => {
      const allTables = Array.from(document.querySelectorAll("table"));
      const sectionHeadingFor = target => {
        const headingElements = Array.from(document.querySelectorAll(
          "h1, h2, h3, h4, h5, h6, [role='heading']"
        )).filter(heading =>
          heading.innerText &&
          (heading.compareDocumentPosition(target) & Node.DOCUMENT_POSITION_FOLLOWING)
        );
        const headings = headingElements.map(heading => {
          const tagLevel = /^H([1-6])$/.exec(heading.tagName);
          const level = tagLevel
            ? Number(tagLevel[1])
            : Number(heading.getAttribute("aria-level") || 99);
          return {
            text: (heading.innerText || "").trim().replace(/\\s+/g, " "),
            level,
            tag: heading.tagName.toLowerCase()
          };
        }).filter(heading => heading.text);
        const minimumLevel = Math.min(...headings.map(heading => heading.level));
        const candidates = headings.filter(heading => heading.level === minimumLevel);
        return candidates.length ? candidates[candidates.length - 1] : null;
      };
      const result = {
        text: (element.innerText || "").trim(),
        href: element.href || "",
        ariaControls: element.getAttribute("aria-controls") || "",
        className: typeof element.className === "string" ? element.className : "",
        section_heading: sectionHeadingFor(element),
        ancestors: []
      };
      let node = element.parentElement;
      let depth = 1;
      while (node && depth <= 8) {
        const matchingTables = Array.from(node.querySelectorAll("table"))
          .map(table => {
            const rows = Array.from(table.querySelectorAll("tr"));
            const header = rows.map(row =>
              Array.from(row.querySelectorAll("th, td"))
                .map(cell => (cell.innerText || "").trim().replace(/\\s+/g, " "))
            ).find(cells =>
              cells.length > 0 &&
              cells[0] === "재무연월" &&
              cells.some(cell => cell.startsWith("매출액"))
            );
            if (!header) return null;
            const tableAncestors = [];
            let tableNode = table;
            let tableDepth = 0;
            while (tableNode && tableDepth <= 6) {
              tableAncestors.push({
                depth: tableDepth,
                tag: tableNode.tagName.toLowerCase(),
                id: tableNode.id || "",
                className: typeof tableNode.className === "string"
                  ? tableNode.className : "",
                heading_texts: Array.from(
                  tableNode.querySelectorAll(
                    "h1, h2, h3, h4, h5, h6, [role='heading']"
                  )
                ).map(heading =>
                  (heading.innerText || "").trim().replace(/\\s+/g, " ")
                ).filter(Boolean)
              });
              tableNode = tableNode.parentElement;
              tableDepth += 1;
            }
            return {
              dom_index: allTables.indexOf(table),
              id: table.id || "",
              className: typeof table.className === "string" ? table.className : "",
              headers: header,
              row_count: rows.length,
              section_heading: sectionHeadingFor(table),
              ancestors: tableAncestors
            };
          })
          .filter(Boolean);
        const headingTexts = Array.from(
          node.querySelectorAll("h1, h2, h3, h4, h5, h6, [role='heading']")
        ).map(heading => (heading.innerText || "").trim().replace(/\\s+/g, " "))
          .filter(Boolean);
        result.ancestors.push({
          depth,
          tag: node.tagName.toLowerCase(),
          id: node.id || "",
          className: typeof node.className === "string" ? node.className : "",
          role: node.getAttribute("role") || "",
          context_text: (node.innerText || "").trim().replace(/\\s+/g, " ").slice(0, 240),
          heading_texts: headingTexts,
          matching_tables: matchingTables
        });
        node = node.parentElement;
        depth += 1;
      }
      return result;
    }
    """
    for index in range(links.count()):
        raw = links.nth(index).evaluate(inspect_link)
        ancestors = []
        for ancestor in raw["ancestors"]:
            ancestors.append(
                {
                    **ancestor,
                    "id": _safe_text(ancestor["id"], 100),
                    "className": _safe_text(ancestor["className"], 180),
                    "context_text": _safe_text(ancestor["context_text"], 240),
                    "heading_texts": [
                        _safe_text(text, 120)
                        for text in ancestor["heading_texts"]
                    ],
                    "matching_tables": [
                        {
                            **table,
                            "id": _safe_text(table["id"], 100),
                            "className": _safe_text(table["className"], 180),
                            "ancestors": [
                                {
                                    **table_ancestor,
                                    "id": _safe_text(table_ancestor["id"], 100),
                                    "className": _safe_text(
                                        table_ancestor["className"], 180
                                    ),
                                    "heading_texts": [
                                        _safe_text(text, 120)
                                        for text in table_ancestor["heading_texts"]
                                    ],
                                }
                                for table_ancestor in table["ancestors"]
                            ],
                        }
                        for table in ancestor["matching_tables"]
                    ],
                }
            )
        inspection.append(
            {
                "index": index,
                "text": _safe_text(raw["text"], 80),
                "href": _safe_url(raw["href"]) if raw["href"] else "",
                "aria_controls": _safe_text(raw["ariaControls"], 120),
                "className": _safe_text(raw["className"], 180),
                "section_heading": (
                    {
                        **raw["section_heading"],
                        "text": _safe_text(
                            raw["section_heading"]["text"], 120
                        ),
                    }
                    if raw["section_heading"]
                    else None
                ),
                "ancestors": ancestors,
            }
        )
    return inspection


def _has_blocked_response(events: dict, page_label: str) -> bool:
    return any(
        entry["page"] == page_label and entry["status"] in {401, 403, 429}
        for entry in events["document_responses"]
    )


def _save_failure_artifacts(page, frame, events: dict, frame_report: dict, iframe_dom: list) -> dict:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_dir = DIAGNOSTIC_DIR / f"consensus_{stamp}"
    output_dir.mkdir(parents=True, exist_ok=False)
    artifacts = {"directory": str(output_dir), "errors": []}

    try:
        page.screenshot(path=str(output_dir / "main-page.png"), full_page=True, timeout=10_000)
        artifacts["main_screenshot"] = str(output_dir / "main-page.png")
    except PlaywrightError as exc:
        artifacts["errors"].append(f"main screenshot: {type(exc).__name__}")

    iframe = page.locator(IFRAME_SELECTOR)
    try:
        if iframe.count():
            iframe.screenshot(path=str(output_dir / "consensus-iframe.png"), timeout=5_000)
            artifacts["iframe_screenshot"] = str(output_dir / "consensus-iframe.png")
    except PlaywrightError as exc:
        artifacts["errors"].append(f"iframe screenshot: {type(exc).__name__}")

    if frame is not None:
        try:
            html = _safe_html(frame.content())
            html_path = output_dir / "consensus-frame.html"
            html_path.write_text(html, encoding="utf-8")
            artifacts["iframe_dom_html"] = str(html_path)
        except (PlaywrightError, OSError) as exc:
            artifacts["errors"].append(f"iframe DOM: {type(exc).__name__}")

    artifacts["frame_report"] = frame_report
    artifacts["iframe_dom"] = iframe_dom
    artifacts["events"] = events
    return artifacts


def _check_blocked(page, page_label: str, response, events: dict) -> None:
    if response is not None and response.status in {401, 403, 429}:
        raise DiagnosticFailure(
            f"{page_label}_navigation",
            f"HTTP {response.status}; 제한을 우회하지 않고 중단합니다.",
            "blocked",
        )
    if _has_blocked_response(events, page_label):
        raise DiagnosticFailure(
            f"{page_label}_navigation",
            "문서 응답에서 HTTP 401/403/429를 확인해 중단합니다.",
            "blocked",
        )
    body = page.locator("body").inner_text(timeout=5_000)
    if block_reason := _block_reason(body):
        raise DiagnosticFailure(
            f"{page_label}_navigation",
            f"페이지에 접근 제한 또는 캡차 징후({block_reason})가 있어 중단합니다.",
            "blocked",
        )


def _extract_from_frame(
    page,
    frame,
    target_quarter: str,
    iframe_url: str,
) -> dict:
    stage = "wait_for_consensus_table"
    table_role = frame.get_by_role("table", name=TABLE_NAME)
    try:
        table_role.wait_for(state="visible")
    except PlaywrightTimeoutError as exc:
        raise DiagnosticFailure(
            stage,
            "실제 컨센서스 Frame에서 table[name='컨센서스 목록'] 대기가 시간 초과되었습니다.",
        ) from exc
    if table_role.count() != 1:
        raise DiagnosticFailure(stage, "컨센서스 표를 하나로 특정할 수 없습니다.")

    _table_dom_summary(frame)
    body_text = frame.locator("body").inner_text()
    if block_reason := _block_reason(body_text):
        raise DiagnosticFailure(
            stage,
            f"iframe에 접근 제한 또는 캡차 징후({block_reason})가 있어 중단합니다.",
            "blocked",
        )

    stage = "select_quarter_view"
    try:
        selected_index, table_index = consensus_fetcher._select_control(
            frame.evaluate(consensus_fetcher._INSPECT_DOM_SCRIPT)
        )
    except consensus_fetcher._FetchFailure as exc:
        raise DiagnosticFailure(stage, exc.message) from exc
    quarter_tab = frame.get_by_role("link", name="분기", exact=True).nth(selected_index)
    table = frame.locator("table").nth(table_index)
    try:
        table.wait_for(state="visible")
    except PlaywrightTimeoutError as exc:
        raise DiagnosticFailure(stage, "매출액 표가 표시되지 않습니다.") from exc
    quarter_tab.click()

    stage = "wait_for_quarter_rows"
    table.locator("tr").filter(
        has_text=re.compile(r"\d{4}\.(?:03|06|09)\([AE]\)")
    ).first.wait_for(state="visible")

    stage = "verify_quarter_legend"
    body_text = frame.locator("body").inner_text()
    if not (
        re.search(r"\(A\)\s*는\s*실적", body_text)
        and re.search(r"\(E\)\s*는\s*컨센서스", body_text)
    ):
        raise DiagnosticFailure(stage, "분기 표에서 (A)/(E) 원문 설명을 확인하지 못했습니다.")

    stage = "read_quarter_table"
    headers, rows, unit = _read_consensus_table(table)
    if not any(row["month"] in {3, 6, 9} for row in rows):
        raise DiagnosticFailure(
            "verify_quarter_view",
            "표에 3·6·9월 행이 없어 분기 보기 전환을 확인하지 못했습니다.",
        )

    collected_at = datetime.now(timezone.utc).isoformat()
    result = _lookup_quarter(
        target_quarter,
        rows,
        stock_code="000660",
        unit=unit,
        iframe_url=iframe_url,
        collected_at=collected_at,
    )
    browser_row = result.get("browser_row")
    record = result.get("record")
    if record is not None:
        raw_amount = browser_row["revenue_header_value"]
        header_text = next(header for header in headers if header.startswith("매출액"))
        match_checks = {
            "quarter_label_matches_requested": browser_row["period_label"]
            == f"{target_quarter[:4]}.{int(target_quarter[-1]) * 3:02d}(E)",
            "revenue_header_identifies_unit": f"({unit})" in header_text,
            "raw_amount_matches_browser_cell": record["revenue_value"] == raw_amount,
            "decimal_matches_browser_amount": Decimal(record["revenue_decimal"])
            == Decimal(raw_amount.replace(",", "")),
            "estimate_marker_is_E": record["estimate_marker"] == "E",
            "accounting_basis_matches_browser_cell": (
                record["accounting_basis_source_text"]
                == browser_row["accounting_basis_value"]
            ),
            "quarter_view_has_non_december_rows": any(
                row["month"] in {3, 6, 9} for row in rows
            ),
        }
        if not all(match_checks.values()):
            raise DiagnosticFailure(
                "compare_extracted_value",
                "추출 결과와 브라우저 표의 대조 항목이 일치하지 않습니다.",
            )
    else:
        match_checks = {
            "quarter_view_has_non_december_rows": any(
                row["month"] in {3, 6, 9} for row in rows
            )
        }

    actual_row = next((row for row in rows if row["marker"] == "A"), None)
    actual_check = None
    if actual_row is not None:
        actual_quarter = f"{actual_row['year']}Q{actual_row['month'] // 3}"
        actual_check = _lookup_quarter(
            actual_quarter,
            rows,
            stock_code="000660",
            unit=unit,
            iframe_url=iframe_url,
        )
    absent_check = _lookup_quarter(
        "9999Q1",
        rows,
        stock_code="000660",
        unit=unit,
        iframe_url=iframe_url,
    )
    return {
        **result,
        "quarterly_table_title": TABLE_NAME,
        "quarterly_table_headers": headers,
        "source_as_of": None,
        "collected_at": collected_at,
        "browser_row_match_checks": match_checks,
        "actual_row_test": {
            "source_period_label": actual_row["period_label"] if actual_row else None,
            "result_status": actual_check["status"] if actual_check else "not_run",
            "not_returned_as_consensus": (
                (
                    actual_check["status"] == "ok"
                    and actual_check["record"]["data_type"] == "actual"
                )
                if actual_check
                else None
            ),
        },
        "absent_quarter_test": {
            "target_quarter": "9999Q1",
            "result_status": absent_check["status"],
            "returns_no_record": absent_check["record"] is None,
        },
        "table_wait_scope": "actual Frame object from iframe element_handle.content_frame()",
        "iframe_url": _safe_url(iframe_url),
    }


def _direct_navigation(context, iframe_url: str, events: dict) -> dict:
    page = context.new_page()
    _attach_events(page, "direct_iframe", events)
    response = page.goto(iframe_url, wait_until="domcontentloaded", timeout=20_000)
    final_url = page.url
    body_text = page.locator("body").inner_text(timeout=5_000)
    if response is not None and response.status in {401, 403, 429}:
        return {
            "status": "blocked",
            "response_status": response.status,
            "final_url": _safe_url(final_url),
            "body_excerpt": _safe_text(body_text, 800),
        }
    if _block_reason(body_text):
        return {
            "status": "blocked",
            "response_status": response.status if response else None,
            "final_url": _safe_url(final_url),
            "body_excerpt": _safe_text(body_text, 800),
        }
    return {
        "status": "loaded",
        "response_status": response.status if response else None,
        "final_url": _safe_url(final_url),
        "body_excerpt": _safe_text(body_text, 800),
        "dom": _table_dom_summary(page),
    }


def run_direct_only_diagnostic() -> dict:
    events = {
        "document_requests": [],
        "document_responses": [],
        "requestfailed": [],
        "page_errors": [],
        "console_errors": [],
    }
    browser = None
    context = None
    browser_closed = False
    page = None
    output = {}
    response_status = None
    current_stage = "launch_chrome"

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=False)
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(10_000)
            _attach_events(page, "direct_iframe", events)
            current_stage = "navigate_direct_iframe_once"
            try:
                response = page.goto(
                    OBSERVED_IFRAME_URL,
                    wait_until="domcontentloaded",
                    timeout=20_000,
                )
                response_status = response.status if response else None
                _check_blocked(page, "direct_iframe", response, events)

                current_stage = "check_consensus_table_and_quarter_selector"
                try:
                    page.get_by_role("table", name=TABLE_NAME).wait_for(
                        state="visible", timeout=10_000
                    )
                except PlaywrightTimeoutError:
                    pass
                dom = _table_dom_summary(page)
                output = {
                    "status": (
                        "loaded"
                        if dom["accessible_table_count"] > 0
                        else "loaded_no_consensus_table"
                    ),
                    "response_status": response_status,
                    "final_url": _safe_url(page.url),
                    "table_present": dom["accessible_table_count"] > 0,
                    "quarter_selection_available": dom["quarter_link_count"] > 0,
                    "dom": dom,
                    "events": events,
                }
                if dom["accessible_table_count"] == 0:
                    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                    output_dir = DIAGNOSTIC_DIR / f"direct_{stamp}"
                    output_dir.mkdir(parents=True, exist_ok=False)
                    screenshot_path = output_dir / "direct-page.png"
                    try:
                        page.screenshot(
                            path=str(screenshot_path), full_page=True, timeout=10_000
                        )
                        output["screenshot"] = str(screenshot_path)
                    except PlaywrightError as screenshot_error:
                        output["screenshot_error"] = type(screenshot_error).__name__
            except (DiagnosticFailure, PlaywrightError) as exc:
                failure_status = exc.status if isinstance(exc, DiagnosticFailure) else "error"
                output = {
                    "status": failure_status,
                    "failure_stage": (
                        exc.stage if isinstance(exc, DiagnosticFailure) else current_stage
                    ),
                    "error": _safe_text(str(exc), 1000),
                    "response_status": response_status,
                    "final_url": _safe_url(page.url) if page else "",
                    "events": events,
                }
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                output_dir = DIAGNOSTIC_DIR / f"direct_{stamp}"
                output_dir.mkdir(parents=True, exist_ok=False)
                screenshot_path = output_dir / "direct-page.png"
                try:
                    page.screenshot(path=str(screenshot_path), full_page=True, timeout=10_000)
                    output["screenshot"] = str(screenshot_path)
                except PlaywrightError as screenshot_error:
                    output["screenshot_error"] = type(screenshot_error).__name__
            finally:
                browser.close()
                browser_closed = True
    except PlaywrightError as exc:
        output = {
            "status": "error",
            "failure_stage": current_stage,
            "error": _safe_text(str(exc), 1000),
            "events": events,
        }
        if browser is not None and not browser_closed:
            browser.close()
            browser_closed = True

    output["browser_closed"] = browser_closed
    return output


def run_direct_quarter_diagnostic(target_quarter: str) -> dict:
    _quarter_parts(target_quarter)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_dir = DIAGNOSTIC_DIR / f"quarter_{target_quarter}_{stamp}"
    output_dir.mkdir(parents=True, exist_ok=False)
    json_path = output_dir / "diagnostics.json"
    events = {
        "document_requests": [],
        "document_responses": [],
        "requestfailed": [],
        "page_errors": [],
        "console_errors": [],
    }
    browser = None
    browser_closed = False
    page = None
    table = None
    controls = []
    table_summary = {}
    current_stage = "launch_chrome"
    response_status = None
    output = {}
    lifecycle_state = {
        "execution_id": uuid4().hex,
        "events": [],
        "cleanup_started": False,
        "cleanup_errors": [],
        "get_stage": lambda: current_stage,
    }

    def update_transition_stage(stage: str) -> None:
        nonlocal current_stage
        current_stage = {
            "select_quarter": "select_associated_quarter_control",
            "click_quarter": "select_associated_quarter_control",
            "wait_for_quarter_table": "wait_for_quarter_table_update",
            "verify_quarter_table": "read_quarter_table",
        }[stage]

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=False)
            _attach_lifecycle_event(
                browser, "disconnected", lifecycle_state, "browser_disconnected"
            )
            current_stage = "create_context"
            context = browser.new_context()
            _attach_lifecycle_event(
                context, "close", lifecycle_state, "context_close"
            )
            current_stage = "create_page"
            page = context.new_page()
            _attach_lifecycle_event(page, "close", lifecycle_state, "page_close")
            _attach_lifecycle_event(page, "crash", lifecycle_state, "page_crash")
            page.set_default_timeout(10_000)
            _attach_events(page, "direct_iframe", events)
            try:
                current_stage = "navigate_direct_iframe_once"
                response = page.goto(
                    OBSERVED_IFRAME_URL,
                    wait_until="domcontentloaded",
                    timeout=20_000,
                )
                response_status = response.status if response else None
                _check_blocked(page, "direct_iframe", response, events)

                current_stage = "identify_revenue_table"
                accessible_tables = page.get_by_role("table", name=TABLE_NAME)
                if accessible_tables.count() != 1:
                    raise DiagnosticFailure(
                        current_stage,
                        "접근성 이름과 매출액 헤더로 식별되는 표가 하나가 아닙니다.",
                    )

                table_summary = _table_dom_summary(page)
                controls = _inspect_quarter_controls(page)
                try:
                    quarter_table = consensus_fetcher._read_quarter_table(
                        page,
                        on_stage=update_transition_stage,
                    )
                except consensus_fetcher._FetchFailure as exc:
                    raise DiagnosticFailure(current_stage, exc.message) from exc
                except PlaywrightTimeoutError as exc:
                    _check_blocked(page, "direct_iframe", None, events)
                    raise DiagnosticFailure(
                        current_stage,
                        "분기 선택 뒤 표 내용이 바뀌고 03·06·09월 행이 나타나는 것을 확인하지 못했습니다.",
                    ) from exc
                _check_blocked(page, "direct_iframe", None, events)

                selected_index = quarter_table["selected_control_index"]
                table_index = quarter_table["initial_table_dom_index"]
                association_depth = quarter_table["association_depth"]
                table = quarter_table["table"]
                headers_before = quarter_table["headers_before"]
                rows_before = quarter_table["rows_before"]
                before_has_quarter_rows = any(
                    row["month"] in {3, 6, 9} for row in rows_before
                )
                headers = quarter_table["headers"]
                rows = quarter_table["rows"]
                unit = quarter_table["source_unit"]
                after_has_quarter_rows = any(
                    row["month"] in {3, 6, 9} for row in rows
                )
                if not after_has_quarter_rows:
                    raise DiagnosticFailure(
                        current_stage,
                        "표 내용은 바뀌었지만 분기 표의 비12월 행을 확인하지 못했습니다.",
                    )
                if headers != headers_before:
                    raise DiagnosticFailure(
                        current_stage,
                        "분기 전환 전후의 매출액 표 헤더가 달라 표 대응을 검증할 수 없습니다.",
                    )

                current_stage = "extract_requested_quarter"
                collected_at = datetime.now(timezone.utc).isoformat()
                lookup = _lookup_quarter(
                    target_quarter,
                    rows,
                    stock_code="000660",
                    unit=unit,
                    iframe_url=OBSERVED_IFRAME_URL,
                    collected_at=collected_at,
                )
                browser_row = lookup.get("browser_row")
                row_observation = None
                row_locator = None
                row_checks = {}
                if browser_row is not None:
                    parsed_amount = Decimal(
                        browser_row["revenue_header_value"].replace(",", "")
                    )
                    if not parsed_amount.is_finite():
                        raise DiagnosticFailure(
                            current_stage,
                            "지정 분기의 매출액이 유한한 Decimal 값이 아닙니다.",
                        )
                    period_match = PERIOD_PATTERN.fullmatch(
                        browser_row["period_label"]
                    )
                    if period_match is None:
                        raise DiagnosticFailure(
                            current_stage,
                            "지정 분기의 원문 기간 표시를 해석할 수 없습니다.",
                        )
                    marker = period_match.group("marker")
                    basis_text = browser_row["accounting_basis_value"]
                    row_observation = {
                        "stock_code": "000660",
                        "target_quarter": target_quarter,
                        "source_period_label": browser_row["period_label"],
                        "revenue_value": browser_row["revenue_header_value"],
                        "revenue_decimal": format(parsed_amount, "f"),
                        "revenue_unit": unit,
                        "estimate_marker": marker,
                        "is_estimate": marker == "E",
                        "accounting_basis": {
                            "IFRS연결": "consolidated",
                            "IFRS별도": "separate",
                        }.get(basis_text, "unknown"),
                        "accounting_basis_source_text": basis_text,
                        "source_as_of": None,
                        "collected_at": collected_at,
                    }
                    expected_month = _quarter_parts(target_quarter)[1] * 3
                    row_checks = {
                        "period_matches_requested_quarter": (
                            int(period_match.group("year")) == _quarter_parts(target_quarter)[0]
                            and int(period_match.group("month")) == expected_month
                        ),
                        "revenue_value_comes_from_revenue_header": any(
                            header.startswith("매출액") and f"({unit})" in header
                            for header in headers
                        ),
                        "decimal_matches_raw_revenue": (
                            Decimal(row_observation["revenue_decimal"])
                            == Decimal(
                                row_observation["revenue_value"].replace(",", "")
                            )
                        ),
                        "accounting_basis_matches_raw_cell": (
                            row_observation["accounting_basis_source_text"]
                            == browser_row["accounting_basis_value"]
                        ),
                        "actual_row_not_returned_as_consensus": (
                            marker != "A"
                            or (
                                lookup.get("record") is not None
                                and lookup["record"].get("data_type") == "actual"
                                and lookup["record"].get("estimate_marker") == "A"
                            )
                        ),
                    }
                    matching_rows = table.locator("tr").filter(
                        has_text=browser_row["period_label"]
                    )
                    if matching_rows.count() != 1:
                        raise DiagnosticFailure(
                            current_stage,
                            "추출한 기간 표시와 일치하는 원문 행을 하나로 특정하지 못했습니다.",
                        )
                    row_locator = matching_rows.first
                    rendered_cells = [
                        _normalize_text(cell)
                        for cell in row_locator.locator("th, td").all_inner_texts()
                    ]
                    row_checks["rendered_row_matches_parsed_cells"] = (
                        rendered_cells == browser_row["raw_row"]
                    )
                    if not all(row_checks.values()):
                        raise DiagnosticFailure(
                            current_stage,
                            "DOM 원문 행과 추출값의 대조에 실패했습니다.",
                        )

                current_stage = "capture_table_evidence"
                table.screenshot(
                    path=str(output_dir / "quarter-table.png"),
                    timeout=10_000,
                )
                if row_locator is not None:
                    row_locator.screenshot(
                        path=str(output_dir / "target-row.png"),
                        timeout=10_000,
                    )

                output = {
                    "status": lookup["status"],
                    "stock_code": "000660",
                    "target_quarter": target_quarter,
                    "quarter_control_count": len(controls),
                    "quarter_controls": controls,
                    "selected_quarter_control": {
                        "index": selected_index,
                        "associated_table_dom_index": table_index,
                        "ancestor_depth": association_depth,
                        "selected_once": quarter_table["clicked"],
                    },
                    "table_transition": {
                        "table_title": TABLE_NAME,
                        "headers_before": headers_before,
                        "period_labels_before": [
                            row["period_label"] for row in rows_before
                        ],
                        "initial_has_non_december_rows": before_has_quarter_rows,
                        "headers_after": headers,
                        "period_labels_after": [row["period_label"] for row in rows],
                        "updated_content_verified": quarter_table["clicked"],
                        "already_quarterly_before_click": not quarter_table["clicked"],
                        "quarter_view_verified_by_non_december_rows": after_has_quarter_rows,
                    },
                    "row_observation": row_observation,
                    "consensus_record": lookup.get("record"),
                    "comparison_checks": row_checks,
                    "source_as_of": None,
                    "collected_at": collected_at,
                    "response_status": response_status,
                    "final_url": _safe_url(page.url),
                    "events": events,
                    "execution_id": lifecycle_state["execution_id"],
                    "screenshots": {
                        "quarter_table": str(output_dir / "quarter-table.png"),
                        "target_row": (
                            str(output_dir / "target-row.png")
                            if row_locator is not None
                            else None
                        ),
                    },
                }
            except (DiagnosticFailure, PlaywrightError, InvalidOperation, OSError) as exc:
                failure_status = exc.status if isinstance(exc, DiagnosticFailure) else "error"
                output = {
                    "status": failure_status,
                    "failure_stage": (
                        exc.stage if isinstance(exc, DiagnosticFailure) else current_stage
                    ),
                    "error": _safe_text(str(exc), 1000),
                    "stock_code": "000660",
                    "target_quarter": target_quarter,
                    "table_dom_summary": table_summary,
                    "quarter_controls": controls,
                    "response_status": response_status,
                    "final_url": _safe_url(page.url) if page else "",
                    "events": events,
                    "execution_id": lifecycle_state["execution_id"],
                }
                if page is not None:
                    try:
                        page.screenshot(
                            path=str(output_dir / "failure-page.png"),
                            full_page=True,
                            timeout=10_000,
                        )
                        output["failure_screenshot"] = str(
                            output_dir / "failure-page.png"
                        )
                    except (PlaywrightError, OSError) as screenshot_error:
                        output["screenshot_error"] = type(screenshot_error).__name__
            finally:
                reason = (
                    "completed"
                    if output.get("status") in {"ok", "not_found"}
                    else "failed"
                )
                current_stage = "cleanup_resources"
                cleanup_errors = _safe_close_resources(
                    page,
                    context,
                    browser,
                    lifecycle_state,
                    reason=reason,
                )
                output["cleanup_errors"] = cleanup_errors
                browser_closed = not any(
                    error["resource"] == "browser" for error in cleanup_errors
                )
    except (PlaywrightError, OSError) as exc:
        if not output:
            output = {
                "status": "error",
                "failure_stage": current_stage,
                "error": _safe_text(str(exc), 1000),
                "stock_code": "000660",
                "target_quarter": target_quarter,
                "events": events,
                "execution_id": lifecycle_state["execution_id"],
            }
        if not lifecycle_state["cleanup_started"]:
            current_stage = "cleanup_resources"
            cleanup_errors = _safe_close_resources(
                page,
                context,
                browser,
                lifecycle_state,
                reason="failed",
            )
            output["cleanup_errors"] = cleanup_errors
            browser_closed = not any(
                error["resource"] == "browser" for error in cleanup_errors
            )

    output["browser_closed"] = browser_closed
    output["execution_id"] = lifecycle_state["execution_id"]
    output["lifecycle_events"] = lifecycle_state["events"]
    output["cleanup_errors"] = lifecycle_state["cleanup_errors"]
    output["diagnostics_directory"] = str(output_dir)
    output["diagnostics_json"] = str(json_path)
    serialized = json.dumps(output, ensure_ascii=False, indent=2)
    json_path.write_text(serialized, encoding="utf-8")
    with json_path.open("r", encoding="utf-8") as diagnostic_file:
        reloaded = json.load(diagnostic_file)
    json_roundtrip = {
        "verified": reloaded == output,
        "utf8_text_preserved": (
            json.dumps(reloaded, ensure_ascii=False, indent=2) == serialized
        ),
        "korean_header_preserved": (
            any(
                "재무연월" in header
                for header in reloaded.get("table_transition", {}).get("headers_after", [])
            )
            if reloaded.get("table_transition")
            else None
        ),
        "revenue_value_preserved": (
            reloaded.get("row_observation") == output.get("row_observation")
        ),
    }
    if not (
        json_roundtrip["verified"]
        and json_roundtrip["utf8_text_preserved"]
        and json_roundtrip["revenue_value_preserved"]
    ):
        raise AssertionError("UTF-8 JSON 재읽기 대조가 일치하지 않습니다.")
    output["utf8_json_roundtrip"] = json_roundtrip
    json_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with json_path.open("r", encoding="utf-8") as diagnostic_file:
        final_reloaded = json.load(diagnostic_file)
    if final_reloaded != output:
        raise AssertionError("최종 UTF-8 JSON이 저장한 진단 결과와 다릅니다.")
    return output


def run_diagnostic(target_quarter: str) -> dict:
    _quarter_parts(target_quarter)
    events = {
        "document_requests": [],
        "document_responses": [],
        "requestfailed": [],
        "page_errors": [],
        "console_errors": [],
    }
    browser = None
    browser_closed = False
    output = {}
    diagnostics = None

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=False)
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(15_000)
            _attach_events(page, "original_page", events)
            current_stage = "open_consensus_page"
            iframe_dom = []
            frame = None
            try:
                main_response = page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=20_000)
                _check_blocked(page, "original_page", main_response, events)

                current_stage = "inspect_frames_and_iframe_dom"
                page.locator(IFRAME_SELECTOR).wait_for(state="attached", timeout=10_000)
                iframe_dom, iframe, frame, observed_src = _iframe_dom_report(page)
                if iframe is None:
                    raise DiagnosticFailure(
                        current_stage,
                        "관찰된 컨센서스 iframe 요소가 메인 DOM에 없습니다.",
                    )
                if observed_src:
                    parsed_src = urlsplit(observed_src)
                    if (
                        parsed_src.hostname != "navercomp.wisereport.co.kr"
                        or parsed_src.path != "/v3/company/c1050001.aspx"
                    ):
                        raise DiagnosticFailure(
                            current_stage,
                            "현재 DOM의 iframe 주소가 앞서 관찰된 문서 주소와 달라 직접 이동하지 않습니다.",
                        )
                current_stage = "wait_for_consensus_iframe_document"
                iframe.scroll_into_view_if_needed()
                if frame is None:
                    raise DiagnosticFailure(
                        current_stage,
                        "iframe element와 실제 Frame 객체를 연결하지 못했습니다.",
                    )
                _check_blocked(frame, "original_page", None, events)

                current_stage = "wait_for_consensus_table"
                result = _extract_from_frame(
                    page, frame, target_quarter, OBSERVED_IFRAME_URL
                )
                output = {
                    "status": result["status"],
                    "original_route": result,
                    "direct_navigation": "not_attempted_original_route_succeeded",
                    "iframe_dom": iframe_dom,
                    "frame_report": _page_frame_report(page),
                    "document_requests": events["document_requests"],
                    "document_responses": events["document_responses"],
                    "requestfailed": events["requestfailed"],
                    "page_errors": events["page_errors"],
                    "console_errors": events["console_errors"],
                }
            except (DiagnosticFailure, PlaywrightError, AssertionError) as exc:
                failure_stage = exc.stage if isinstance(exc, DiagnosticFailure) else current_stage
                failure_status = exc.status if isinstance(exc, DiagnosticFailure) else "error"
                failure_message = _safe_text(str(exc), 1000)
                if failure_status != "blocked" and _has_blocked_response(events, "original_page"):
                    failure_status = "blocked"
                    failure_message = "iframe 문서 응답에서 HTTP 401/403/429를 확인해 중단합니다."

                frame_report = _page_frame_report(page)
                artifact_result = _save_failure_artifacts(
                    page, frame, events, frame_report, iframe_dom
                )
                direct_result = {"status": "not_attempted"}
                if failure_status != "blocked":
                    try:
                        direct_result = _direct_navigation(
                            context, OBSERVED_IFRAME_URL, events
                        )
                        if direct_result.get("status") == "blocked":
                            failure_status = "blocked"
                    except PlaywrightError as direct_exc:
                        direct_result = {
                            "status": "error",
                            "failure_stage": "direct_iframe_navigation",
                            "error": _safe_text(str(direct_exc), 1000),
                        }

                output = {
                    "status": failure_status,
                    "original_route": {
                        "failure_stage": failure_stage,
                        "error": failure_message,
                        "table_wait_scope": (
                            "actual Frame object from iframe element_handle.content_frame()"
                            if frame is not None
                            else "not reached: no connected consensus Frame"
                        ),
                        "iframe_dom": iframe_dom,
                        "frame_report": frame_report,
                    },
                    "direct_navigation": direct_result,
                    "events": events,
                    "failure_artifacts": artifact_result,
                }
            finally:
                browser_closed = True
                browser.close()
    except PlaywrightError as exc:
        output = {
            "status": "error",
            "failure_stage": "launch_or_close_chrome",
            "error": _safe_text(str(exc), 1000),
            "events": events,
        }
        if browser is not None and not browser_closed:
            browser.close()
            browser_closed = True

    output["browser_closed"] = browser_closed
    if output.get("failure_artifacts"):
        artifact_dir = Path(output["failure_artifacts"]["directory"])
        summary_path = artifact_dir / "diagnostics.json"
        summary_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        output["failure_artifacts"]["summary_json"] = str(summary_path)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(
        description="네이버 증권 SK하이닉스 분기 매출 컨센서스 브라우저 진단"
    )
    parser.add_argument("--quarter", help="대상 분기 (예: 2026Q4)")
    parser.add_argument(
        "--direct-only",
        action="store_true",
        help="관찰된 컨센서스 iframe 주소로 한 번만 직접 이동",
    )
    args = parser.parse_args()

    if args.direct_only and args.quarter:
        try:
            result = run_direct_quarter_diagnostic(args.quarter)
        except ValueError as exc:
            result = {"status": "invalid_argument", "error": str(exc), "browser_closed": True}
    elif args.direct_only:
        result = run_direct_only_diagnostic()
    elif args.quarter:
        try:
            result = run_diagnostic(args.quarter)
        except ValueError as exc:
            result = {"status": "invalid_argument", "error": str(exc), "browser_closed": True}
    else:
        parser.error("--direct-only 또는 --quarter를 지정해야 합니다.")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {
        "ok",
        "not_found",
        "loaded",
    } else 1


if __name__ == "__main__":
    sys.exit(main())
