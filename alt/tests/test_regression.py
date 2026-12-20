"""버그 수정·리팩토링 회귀 테스트 (커밋별 순차 확장).

    RG01~RG07  LLM 호출 방어: 음수·NaN·무한대·비숫자 retry-after 헤더 및 None text 블록·빈 content 예외 비전파
    RG08~RG15  데이터 적재·전처리 경계: 빈 줄 포함 CSV 행 번호 일치, 손상·비유한 FnGuide 엑셀 오류 변환,
               select_consensus 비유한 금액·NaN URL 방어, select_reports broker 열 누락 KeyError,
               aggregate_quarterly lag_months 정수 검증 및 정적 규칙
    RG16~RG21  예측·이상치·실적·리포트 점검 경계: 첫 달 0 수출 분기 ZeroDivisionError 방어,
               detect_anomaly threshold bool·비숫자 TypeError 및 비유한 ValueError,
               compare_actual 범위 역전(lower > upper) no_forecast,
               check_report_estimates 0.5배·2.0배 부동소수점 경계 통과 및 정적 규칙
    RG22~RG32  백엔드 수치 경계·업로드·화면 안정화: export_conversion estimate=0/bool/inf 방어,
               -0.0% 표기 정규화 및 inf/bool '-' 처리, refresh_data 수출 시작월 상한 보정,
               read_uploaded_csv 스트림 되감기·bool size 거부, 0바이트 저장 CSV 안전 읽기,
               track_summary 정렬 무관 구간, reports_display_table/reports_highlights 경계,
               app.py 컨센서스 기록 expander 제목 None 방어 및 정적 규칙

추후 커밋(리팩토링) 검증도 이 파일의 회귀 테스트와 전체 pytest로 함께 확인한다.
"""

import ast
import io
import json
import math
import types
import zipfile
from datetime import date, datetime
from pathlib import Path

import anthropic
import pandas as pd
import pytest

import backend
from hynix_nowcast import data_loader, forecaster, llm_module, preprocess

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


# =============================================================================
# 2. 데이터 적재·전처리 경계 회귀 테스트 (RG08~RG15)
# =============================================================================
CONSENSUS_HEADER = "quarter,consensus_date,consensus_revenue_krw,source,source_url,recorded_by,checked_by\n"
REPORTS_HEADER = "quarter,broker,published_date,report_revenue_krw,key_point,source_url,recorded_by,checked_by\n"


def _write_excel_with_rows(path: Path, rows: list[list[object]]) -> str:
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    sheet = book.active
    for _ in range(12):
        sheet.append(["설정", None, None, None, None])
    sheet.append(["아이템명"] + ["매출액(억원)"] * 4)
    sheet.append(["집계주기", "FQ1", "FQ2", "FQ3", "FQ4"])
    for row in rows:
        sheet.append(row)
    book.save(path)
    return str(path)


def test_rg08_team_csv_blank_lines_keep_actual_line_numbers(tmp_path):
    """중간에 빈 줄이 있어도 load_consensus, load_reports의 오류 행 번호가 실제 파일 줄 번호와 일치한다."""
    # 1행 헤더, 2행 정상, 3행 빈 줄, 4행 정상, 5행 빈 줄, 6행 오류
    consensus_text = (
        CONSENSUS_HEADER
        + "2026Q4,2026-11-20,113000000000000,FnGuide,,user_a,user_b\n"
        + "\n"
        + "2026Q4,2026-11-21,114000000000000,FnGuide,,user_a,user_b\n"
        + "\n"
        + "2026Q5,2026-11-22,115000000000000,FnGuide,,user_a,user_b\n"
    )
    consensus_path = tmp_path / "consensus.csv"
    consensus_path.write_text(consensus_text, encoding="utf-8")
    with pytest.raises(ValueError) as cons_exc:
        data_loader.load_consensus(str(consensus_path))
    assert "6행 quarter '2026Q5'" in str(cons_exc.value)

    # 1행 헤더, 2행 빈 줄, 3행 빈 줄, 4행 오류
    reports_text = (
        REPORTS_HEADER
        + "\n"
        + "\n"
        + "2026Q4,A증권,2026-11-27,120.3,요약,https://example.com/a,user_a,user_b\n"
    )
    reports_path = tmp_path / "reports.csv"
    reports_path.write_text(reports_text, encoding="utf-8")
    with pytest.raises(ValueError) as rep_exc:
        data_loader.load_reports(str(reports_path))
    assert "4행 report_revenue_krw '120.3'" in str(rep_exc.value)


@pytest.mark.parametrize(
    "case_name",
    ["empty", "plain_text", "bad_zip", "zip_without_xlsx_entries", "broken_xml_xlsx"],
)
def test_rg09_load_fnguide_excel_corrupted_files_raise_format_error(tmp_path, case_name):
    """손상되거나 엑셀이 아닌 파일은 ValueError('FnGuide 엑셀 형식 오류:')로 변환해 알린다."""
    if case_name == "empty":
        payload = b""
    elif case_name == "plain_text":
        payload = b"not an excel file\n1,2,3\n"
    elif case_name == "bad_zip":
        payload = b"PK\x03\x04corruptedbytes"
    elif case_name == "zip_without_xlsx_entries":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("dummy.txt", "hello")
        payload = buf.getvalue()
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("[Content_Types].xml", "<broken")
        payload = buf.getvalue()

    path = tmp_path / f"{case_name}.xlsx"
    path.write_bytes(payload)
    with pytest.raises(ValueError, match=r"^FnGuide 엑셀 형식 오류:"):
        data_loader.load_fnguide_excel(str(path))


@pytest.mark.parametrize("bad_value", ["inf", "-inf", "Infinity", True, False])
def test_rg10_load_fnguide_excel_rejects_non_finite_and_bool(tmp_path, bad_value):
    """FnGuide 엑셀 숫자 열에 무한대 문자열이나 bool이 있으면 'FnGuide 엑셀 형식 오류:'를 낸다."""
    path = _write_excel_with_rows(
        tmp_path / "bad_val.xlsx",
        [[datetime(2025, 10, 28), bad_value, 290000.0, 310000.0, 330000.0]],
    )
    with pytest.raises(ValueError, match=r"^FnGuide 엑셀 형식 오류: FQ1 열에 숫자가 아닌 칸"):
        data_loader.load_fnguide_excel(path)


@pytest.mark.parametrize("bad_revenue", [math.nan, math.inf, -math.inf, None, True, "not_a_number"])
def test_rg11_select_consensus_non_finite_clears_all_value_fields(bad_revenue):
    """금액이 유한 숫자가 아니면 status='no_consensus'이고 나머지 값 키가 모두 None이다."""
    frame = pd.DataFrame(
        [
            {
                "quarter": "2026Q4",
                "consensus_date": "2026-11-28",
                "consensus_revenue_krw": bad_revenue,
                "source": "FnGuide",
                "source_url": "https://comp.fnguide.com/",
                "recorded_by": "a",
                "checked_by": "b",
            }
        ]
    )
    result = preprocess.select_consensus(frame, "2026Q4", "2026-12-03")
    assert result == {
        "quarter": "2026Q4",
        "status": preprocess.CONSENSUS_STATUS_NONE,
        "consensus_revenue_krw": None,
        "consensus_date": None,
        "source": None,
        "source_url": None,
    }


@pytest.mark.parametrize("blank_url", [math.nan, None, "", "   "])
def test_rg12_select_consensus_nan_url_returns_none(blank_url):
    """source_url이 NaN·None·공백이면 'nan' 문자열이 아니라 None을 돌려준다."""
    frame = pd.DataFrame(
        [
            {
                "quarter": "2026Q4",
                "consensus_date": "2026-11-28",
                "consensus_revenue_krw": 115e12,
                "source": "FnGuide",
                "source_url": blank_url,
                "recorded_by": "a",
                "checked_by": "b",
            }
        ]
    )
    result = preprocess.select_consensus(frame, "2026Q4", "2026-12-03")
    assert result["status"] == preprocess.CONSENSUS_STATUS_OK
    assert result["source_url"] is None


@pytest.mark.parametrize("quarter, as_of", [("2026Q4", "2026-12-03"), ("2026-Q4", "2026-12-03"), ("2026Q4", "20261203")])
def test_rg13_select_reports_missing_broker_raises_key_error(quarter, as_of):
    """broker 열이 빠진 표는 분기·날짜 인자가 틀리거나 0행이어도 KeyError를 숨기지 않는다."""
    frame = pd.DataFrame(
        {
            "quarter": pd.Series(dtype=str),
            "published_date": pd.Series(dtype=str),
            "report_revenue_krw": pd.Series(dtype="float64"),
        }
    )
    with pytest.raises(KeyError, match="broker"):
        preprocess.select_reports(frame, quarter, as_of)


@pytest.mark.parametrize("bad_lag", [-1, True, False, 1.5, "1"])
def test_rg14_aggregate_quarterly_rejects_invalid_lag_months(bad_lag):
    """aggregate_quarterly의 lag_months는 음수·bool·실수·문자열을 거부한다."""
    exports = pd.DataFrame(
        [
            {"ym": "2026-01", "region": "이천시", "hs_code": "854232", "export_usd": 100.0, "collected_at": "2026-02-01"},
            {"ym": "2026-01", "region": "청주시", "hs_code": "854232", "export_usd": 200.0, "collected_at": "2026-02-01"},
        ]
    )
    fx = pd.DataFrame([{"date": "2026-01-15", "usdkrw": 1400.0}])
    with pytest.raises(ValueError, match=r"^lag_months는 0 이상이어야 합니다"):
        preprocess.aggregate_quarterly(exports, fx, lag_months=bad_lag)


def test_rg15_data_and_preprocess_keep_static_rules():
    """data_loader.py와 preprocess.py는 except Exception 및 모듈 간 import를 사용하지 않는다."""
    pkg_dir = Path(data_loader.__file__).resolve().parent
    for name in ("data_loader.py", "preprocess.py"):
        tree = ast.parse((pkg_dir / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                handler_name = "(bare)" if node.type is None else getattr(node.type, "id", "")
                assert handler_name not in {"Exception", "BaseException", "(bare)"}, f"{name}:{node.lineno}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert "hynix_nowcast" not in node.module
            elif isinstance(node, ast.Import):
                assert all("hynix_nowcast" not in alias.name for alias in node.names)


# =============================================================================
# 3. 예측·이상치·실적·리포트 점검 경계 회귀 테스트 (RG16~RG21)
# =============================================================================
def _sample_anomaly_exports(target_ym: str = "2026-10") -> pd.DataFrame:
    """detect_anomaly가 z-score를 계산할 수 있는 25개월 정상 월별 수출 표를 만든다."""
    rows = []
    # 2024-10 ~ 2026-10 (25개월): 직전 12개월 YoY가 서로 달라 std > 0
    for offset in range(-24, 1):
        ym = forecaster._shift_ym(target_ym, offset)
        base = 100.0 if offset < -12 else 110.0 + (offset + 12) * 3.0
        for region in forecaster.ALLOWED_REGIONS:
            rows.append({"ym": ym, "region": region, "export_usd": base})
    return pd.DataFrame(rows)


def test_rg16_fill_factor_zero_initial_months_returns_none():
    """분기 전체 수출은 양수지만 앞 months_available개월 합이 0이면 _fill_factor는 0.0 대신 None을 반환한다."""
    monthly = forecaster._complete_monthly_exports(
        pd.DataFrame(
            [
                {"ym": "2026-01", "region": "이천시", "export_usd": 0.0},
                {"ym": "2026-01", "region": "청주시", "export_usd": 0.0},
                {"ym": "2026-02", "region": "이천시", "export_usd": 0.0},
                {"ym": "2026-02", "region": "청주시", "export_usd": 0.0},
                {"ym": "2026-03", "region": "이천시", "export_usd": 500.0},
                {"ym": "2026-03", "region": "청주시", "export_usd": 500.0},
            ]
        )
    )
    assert forecaster._fill_factor(monthly, "2026Q1", 1) is None
    assert forecaster._fill_factor(monthly, "2026Q1", 2) is None


def test_rg17_estimate_revenue_zero_first_month_past_quarter_no_zero_division():
    """과거 분기 중 첫 달 수출이 0인 분기가 섞여 있어도 1개월 시점 estimate_revenue가 ZeroDivisionError 없이 완료된다."""
    fx = 1000.0
    export_q = 1_000_000_000.0
    ratios = [2.0, 2.1, 2.0, 2.2, 2.6, 2.4, 2.9, 2.7]
    quarters = [f"{2025 + i // 4}Q{i % 4 + 1}" for i in range(len(ratios) + 1)]
    quarterly = pd.DataFrame(
        {
            "quarter": quarters,
            "export_usd": [export_q] * len(ratios) + [export_q / 3],
            "months_available": [3] * len(ratios) + [1],
            "fx_avg": [fx] * len(quarters),
        }
    )
    actuals = pd.DataFrame(
        {
            "quarter": quarters[:-1],
            "revenue_krw": [r * fx * export_q for r in ratios],
            "announced_date": ["2025-01-01"] * len(ratios),
        }
    )
    # 2026Q1은 첫 달 수출이 0이고 나머지 두 달에 수출이 몰린 경우 -> 채점 시 건너뛰어 3개 분기로 past_error 계산
    monthly_rows = []
    for quarter in quarters:
        year, q_num = int(quarter[:4]), int(quarter[-1])
        shares = [0.0, 0.5, 0.5] if quarter == "2026Q1" else [0.3, 0.35, 0.35]
        n_months = 1 if quarter == "2027Q1" else 3
        for offset in range(n_months):
            ym = f"{year}-{(q_num - 1) * 3 + offset + 1:02d}"
            for region in forecaster.ALLOWED_REGIONS:
                monthly_rows.append({"ym": ym, "region": region, "export_usd": export_q * shares[offset] / 2})
    monthly = pd.DataFrame(monthly_rows)

    result = forecaster.estimate_revenue(quarterly, actuals, "2027Q1", ratio_rule="auto", exports_df=monthly)
    assert result["status"] == forecaster.FORECAST_STATUS_OK
    assert result["band_method"] == forecaster.BAND_METHOD_PAST_ERROR
    assert result["band_error_count"] == 3
    assert result["lower_krw"] <= result["estimate_krw"] <= result["upper_krw"]

    # 두 개 과거 분기의 첫 달 수출이 0이면 남은 채점 분기가 2개(< 3)라 ratio_range로 안전하게 대체된다
    monthly_two_zero = monthly.copy()
    monthly_two_zero.loc[monthly_two_zero["ym"] == "2026-04", "export_usd"] = 0.0
    fallback = forecaster.estimate_revenue(quarterly, actuals, "2027Q1", ratio_rule="auto", exports_df=monthly_two_zero)
    assert fallback["status"] == forecaster.FORECAST_STATUS_OK
    assert fallback["band_method"] == forecaster.BAND_METHOD_RATIO_RANGE
    assert fallback["band_error_count"] == 2


@pytest.mark.parametrize("bad_threshold", [True, False, "2.0", None])
def test_rg18_detect_anomaly_bool_or_non_number_threshold_raises_type_error(bad_threshold):
    """detect_anomaly의 threshold에 bool 또는 비숫자를 넘기면 데이터 유무와 무관하게 TypeError를 낸다."""
    valid_df = _sample_anomaly_exports("2026-10")
    empty_df = valid_df.iloc[0:0]
    with pytest.raises(TypeError):
        forecaster.detect_anomaly(valid_df, "2026-10", threshold=bad_threshold)
    with pytest.raises(TypeError):
        forecaster.detect_anomaly(empty_df, "2026-10", threshold=bad_threshold)


@pytest.mark.parametrize("non_finite", [math.nan, math.inf, -math.inf])
def test_rg18b_detect_anomaly_non_finite_threshold_raises_value_error(non_finite):
    """detect_anomaly의 threshold가 NaN이나 무한대이면 조용히 False를 내지 않고 ValueError를 낸다."""
    valid_df = _sample_anomaly_exports("2026-10")
    with pytest.raises(ValueError):
        forecaster.detect_anomaly(valid_df, "2026-10", threshold=non_finite)
    normal = forecaster.detect_anomaly(valid_df, "2026-10", threshold=2.0)
    assert type(normal["is_anomaly"]) is bool


@pytest.mark.parametrize(
    "lower, estimate, upper",
    [
        (130e12, 120e12, 110e12),  # lower > upper (범위 역전)
        (125e12, 120e12, 140e12),  # estimate < lower
        (90e12, 120e12, 110e12),   # estimate > upper
    ],
)
def test_rg19_compare_actual_invalid_band_returns_no_forecast(lower, estimate, upper):
    """compare_actual은 lower <= estimate <= upper를 어기는 forecast를 compare_consensus와 같이 no_forecast로 처리한다."""
    bad_forecast = {
        "quarter": "2026Q4",
        "status": "ok",
        "estimate_krw": estimate,
        "lower_krw": lower,
        "upper_krw": upper,
    }
    actual = {"quarter": "2026Q4", "revenue_krw": 120e12}
    result = forecaster.compare_actual(bad_forecast, actual)
    assert result == {
        "status": forecaster.ACTUAL_STATUS_NO_FORECAST,
        "actual_krw": None,
        "error_pct": None,
        "position": None,
    }


@pytest.mark.parametrize(
    "estimate, previous, expected_empty",
    [
        (50e12, 100e12, True),                      # 정확히 0.5배
        (200e12, 100e12, True),                     # 정확히 2.0배
        (0.3 * 1e12, 2 * (0.1 + 0.2) * 1e12, True), # 부동소수점 0.4999999999999999 -> 반올림 시 0.5배 통과
        (2 * (0.1 + 0.2) * 1e12, 0.3 * 1e12, True), # 부동소수점 2.0000000000000004 -> 반올림 시 2.0배 통과
        (49.9e12, 100e12, False),                   # 0.5배 미만 경고
        (200.1e12, 100e12, False),                  # 2.0배 초과 경고
    ],
)
def test_rg20_check_report_estimates_exact_ratio_boundaries(estimate, previous, expected_empty):
    """check_report_estimates는 0.5배·2.0배 경계에서 부동소수점 오차로 오탐하지 않고 정확히 통과시킨다."""
    flags = forecaster.check_report_estimates([estimate], previous_actual_krw=previous)
    assert (flags == [[]]) is expected_empty


def test_rg21_forecaster_keeps_static_rules():
    """forecaster.py는 except Exception 및 모듈 간 import를 사용하지 않는다."""
    tree = ast.parse(Path(forecaster.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            handler_name = "(bare)" if node.type is None else getattr(node.type, "id", "")
            assert handler_name not in {"Exception", "BaseException", "(bare)"}, f"forecaster.py:{node.lineno}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert "hynix_nowcast" not in node.module
        elif isinstance(node, ast.Import):
            assert all("hynix_nowcast" not in alias.name for alias in node.names)


# =============================================================================
# 4. 백엔드 수치 경계·업로드·화면 안정화 회귀 테스트 (RG22~RG32)
# =============================================================================
def _make_forecast_result(estimate=120e12, export_usd=6e9, months=1, status="ok"):
    quarterly = pd.DataFrame(
        {"quarter": ["2026Q4"], "export_usd": [export_usd], "months_available": [months], "fx_avg": [1400.0]}
    )
    return {
        "status": status,
        "as_of": "2026-12-03",
        "forecast": {"quarter": "2026Q4", "status": status, "estimate_krw": estimate, "months_available": months},
        "quarterly": quarterly,
    }


@pytest.mark.parametrize(
    "estimate, export_usd, months",
    [
        (0, 6e9, 1),
        (-10e12, 6e9, 1),
        (math.nan, 6e9, 1),
        (math.inf, 6e9, 1),
        (True, 6e9, 1),
        (120e12, 6e9, True),
        (120e12, math.inf, 1),
    ],
)
def test_rg22_export_conversion_rejects_zero_bool_non_finite_without_zero_division(tmp_path, estimate, export_usd, months):
    """estimate=0·음수·NaN·inf·bool 등은 available=False를 반환해 run_reports에서 ZeroDivisionError가 나지 않는다."""
    fc_res = _make_forecast_result(estimate=estimate, export_usd=export_usd, months=months)
    export = backend.export_conversion(fc_res)
    assert export["available"] is False and export["krw_per_export_usd"] is None

    (tmp_path / "reports.csv").write_text(
        REPORTS_HEADER + "2026Q4,A증권,2026-11-27,120300000000000,요약,https://example.com/a,user_a,user_b\n",
        encoding="utf-8",
    )
    view = backend.run_reports("2026Q4", "2026-12-03", tmp_path, forecast_result=fc_res)
    assert view["export"]["available"] is False and view["export"]["mean_export_usd"] is None


@pytest.mark.parametrize("raw_pct, expected", [(-0.04, "+0.0%"), (-0.0, "+0.0%"), (0.0, "+0.0%"), (-0.06, "-0.1%")])
def test_rg23_pct_text_normalizes_negative_zero(raw_pct, expected):
    """_pct_text는 -0.04% 등 반올림 결과가 -0.0%인 값을 llm_module과 동일하게 '+0.0%'로 정규화한다."""
    assert backend._pct_text(raw_pct) == expected


@pytest.mark.parametrize("bad_value", [math.inf, -math.inf, math.nan, True, False, pd.Series([True]).iloc[0], "100", None])
def test_rg24_display_formatters_and_tables_handle_inf_and_bool(bad_value):
    """표시 포매터와 표 변환 함수는 inf·NaN·bool(numpy.bool_ 포함) 입력에 '-' 반환 또는 제외로 안전하게 동작한다."""
    assert backend._number_text(bad_value, 1) == "-"
    assert backend._krw_text(bad_value) == "-"
    assert backend.trillion_text(bad_value) == "-"
    assert backend._pct_text(bad_value) == "-"
    assert backend._range_text(bad_value, 100e12) == "-"
    assert backend._range_text(100e12, bad_value) == "-"
    assert backend.export_text(bad_value) == "-"

    history = pd.DataFrame(
        [
            {
                "quarter": "2026Q4",
                "as_of": "2026-12-03",
                "estimate_krw": bad_value,
                "lower_krw": bad_value,
                "upper_krw": bad_value,
                "qoq_change_pct": bad_value,
                "ratio_used": bad_value,
                "months_available": 1,
                "status": "ok",
            }
        ]
    )
    shown_hist = backend.history_display_table(history)
    assert shown_hist.loc[0, "알트 예상 매출(조 원)"] == "-"
    assert shown_hist.loc[0, "지난 분기 대비"] == "-"
    assert shown_hist.loc[0, "상태"] == "예측 완료"

    reports_view = {
        "table": pd.DataFrame(
            [{"broker": "A증권", "published_date": "2026-11-27", "report_revenue_krw": bad_value}]
        )
    }
    comp = backend.revenue_comparison_table(reports_view, None, None)
    assert len(comp) == 0


def test_rg25_refresh_data_clamps_exports_start_to_today(tmp_path, monkeypatch):
    """수출 수집 시작 달이 today보다 뒤여도 fx와 같이 today 월로 보정해 시작월 역전 ValueError를 막는다."""
    called = {}

    def fake_fx(start, end):
        called["fx"] = (start, end)
        raise RuntimeError("테스트")

    def fake_exports(start, end):
        called["exports"] = (start, end)
        raise RuntimeError("테스트")

    monkeypatch.setattr(data_loader, "fetch_fx_rates", fake_fx)
    monkeypatch.setattr(data_loader, "fetch_regional_exports", fake_exports)

    result = backend.refresh_data(tmp_path, today=date(2026, 6, 15), full=True, start_ym="2026-10")
    assert called["fx"] == ("2026-06-15", "2026-06-15")
    assert called["exports"] == ("2026-06", "2026-06")
    assert result["exports_period"] == "2026-06~2026-06"


def test_rg26_read_uploaded_csv_rewinds_stream_and_ignores_bool_size():
    """이미 읽혀 포인터가 끝으로 간 스트림도 seek(0) 후 정상 읽기하며, bool size 속성은 무시한다."""
    payload = "priodTitle,sggNm,expUsdAmt\n2026.10,경기도 이천시,100\n".encode("utf-8")

    class _Stream(io.BytesIO):
        size = True  # bool은 int 하위 클래스지만 파일 크기로 인정하지 않는다

    stream = _Stream(payload)
    stream.read()  # 포인터를 끝으로 이동
    assert backend._upload_size_bytes(stream) == len(payload)
    table = backend.read_uploaded_csv(stream)
    assert len(table) == 1 and table.loc[0, "priodTitle"] == "2026.10"


def test_rg27_read_exports_handles_zero_byte_csv_safely(tmp_path):
    """저장된 exports.csv 등이 0바이트 빈 파일이어도 EmptyDataError 없이 타입이 맞는 0행 표를 반환한다."""
    (tmp_path / "exports.csv").write_bytes(b"")
    exports = backend.read_exports(tmp_path)
    assert len(exports) == 0
    assert list(exports.columns) == list(preprocess.EXPORTS_COLUMNS)
    assert exports["export_usd"].dtype == "float64"

    (tmp_path / "forecasts.csv").write_bytes(b"")
    forecasts = backend._read_forecasts(tmp_path / "forecasts.csv")
    assert len(forecasts) == 0 and list(forecasts.columns) == list(backend.FORECASTS_COLUMNS)


def test_rg28_track_summary_quarters_uses_min_max_even_if_unsorted():
    """track_summary는 입력 표가 분기순으로 정렬되지 않아도 quarters를 min~max 순서로 계산한다."""
    unsorted = pd.DataFrame(
        [
            {"quarter": "2026Q2", "hit": True, "surprise": "부합"},
            {"quarter": "2023Q1", "hit": False, "surprise": "상회"},
            {"quarter": "2024Q3", "hit": True, "surprise": "부합"},
        ]
    )
    summary = backend.track_summary(unsorted)
    assert summary["scored"] == 3
    assert summary["quarters"] == "2023Q1~2026Q2"


def test_rg29_reports_display_table_guards_bad_factor_and_mismatched_checks():
    """reports_display_table은 bool/inf 환산 계수와 길이가 맞지 않는 checks를 안전하게 무시한다."""
    table = pd.DataFrame(
        [
            {
                "quarter": "2026Q4",
                "broker": "A증권",
                "published_date": "2026-11-27",
                "report_revenue_krw": 120e12,
                "key_point": "요약 A",
                "source_url": "https://example.com/a",
                "recorded_by": "u1",
                "checked_by": "u2",
            },
            {
                "quarter": "2026Q4",
                "broker": "B증권",
                "published_date": "2026-11-20",
                "report_revenue_krw": 125e12,
                "key_point": "요약 B",
                "source_url": "https://example.com/b",
                "recorded_by": "u1",
                "checked_by": "u2",
            },
        ]
    )
    for bad_factor in (True, math.inf, math.nan, 0, -100):
        shown = backend.reports_display_table(table, krw_per_export_usd=bad_factor)
        assert "필요한 수출(억 달러)" not in shown.columns
    shown_mismatch = backend.reports_display_table(table, checks=[["직전 분기 실적의 2.50배"]])
    assert backend.REPORTS_NOTE_COLUMN not in shown_mismatch.columns and len(shown_mismatch) == 2


def test_rg30_reports_highlights_zero_mean_gap_text():
    """발간일 증권가 예상 평균 대비 평균 차이가 정확히 0이면 '낮은 쪽'이 아니라 '증권가 예상 평균과 같은 수준'으로 표기한다."""
    table = pd.DataFrame(
        [
            {
                "quarter": "2026Q4",
                "broker": "A증권",
                "published_date": "2026-11-20",
                "report_revenue_krw": 120e12,
                "key_point": "요약",
                "source_url": "https://example.com/a",
                "recorded_by": "u1",
                "checked_by": "u2",
            }
        ]
    )
    reports_view = {
        "quarter": "2026Q4",
        "table": table,
        "summary": {"status": "ok", "count": 1, "mean_krw": 120e12, "min_krw": 120e12, "max_krw": 120e12, "latest_date": "2026-11-20"},
        "unchecked": 0,
    }
    consensus_view = {
        "history": pd.DataFrame([{"consensus_date": "2026-11-20", "consensus_revenue_krw": 120e12}]),
        "consensus": {"status": "ok", "consensus_date": "2026-11-20", "consensus_revenue_krw": 120e12},
    }
    items = backend.reports_highlights(reports_view, consensus_view, None)
    assert any("평균 +0.0% → 증권사 최신 예상이 증권가 예상 평균과 같은 수준" in item for item in items)
    assert not any("낮은 쪽" in item for item in items)


def test_rg31_app_consensus_records_label_guards_none_window():
    """app.py의 _consensus_records_label은 window가 None이거나 기간이 없어도 'None~None'을 출력하지 않는다."""
    app_path = Path(backend.__file__).resolve().parent / "app.py"
    app_source = app_path.read_text(encoding="utf-8")
    tree = ast.parse(app_source)
    helper_node = next(
        (node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_consensus_records_label"),
        None,
    )
    assert helper_node is not None, "app.py에 _consensus_records_label 함수가 있어야 합니다"
    ns: dict = {}
    exec(compile(ast.Module(body=[helper_node], type_ignores=[]), "app.py", "exec"), ns)
    label_fn = ns["_consensus_records_label"]

    assert label_fn(None) == "증권가 예상 일별 기록 (기간 정보 없음)"
    assert label_fn({"start": None, "end": None}) == "증권가 예상 일별 기록 (기간 정보 없음)"
    assert label_fn({"start": "2026-10-28", "end": None}) == "증권가 예상 일별 기록 (기간 정보 없음)"
    assert label_fn({"start": "2026-10-28", "end": "2026-10-20"}) == "증권가 예상 일별 기록 (아직 직전 분기 실적 발표 전)"
    # 물결표는 마크다운 취소선이 되지 않게 이스케이프해 둔다 (raw string으로 비교)
    assert label_fn({"start": "2026-10-28", "end": "2026-12-04"}) == r"증권가 예상 일별 기록 (2026-10-28\~2026-12-04)"
    assert "st.expander(_consensus_records_label(window))" in app_source


def test_rg32_backend_and_app_keep_static_rules():
    """backend.py와 app.py는 except Exception 미사용, app.py는 pandas·use_container_width 미사용 규칙을 지킨다.

    예외: app.py 실행 순서 구역을 감싼 최상위 try 한 곳 (보안 체크리스트 7-a, 판정은 test_app_screens.py AP04와 같음).
    """
    from test_app_screens import _run_order_guard_handlers

    alt_dir = Path(backend.__file__).resolve().parent
    allowed = _run_order_guard_handlers(alt_dir / "app.py")
    assert len(allowed) == 1, allowed
    for name in ("backend.py", "app.py"):
        text = (alt_dir / name).read_text(encoding="utf-8")
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and f"{name}:{node.lineno}" not in allowed:
                handler_name = "(bare)" if node.type is None else getattr(node.type, "id", "")
                assert handler_name not in {"Exception", "BaseException", "(bare)"}, f"{name}:{node.lineno}"
            if name == "app.py":
                if isinstance(node, ast.Import):
                    assert all(alias.name != "pandas" for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    assert node.module != "pandas"
        if name == "app.py":
            assert "use_container_width" not in text
