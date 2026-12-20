"""알트(ALT) 기업 매출 분석 종합 서비스(첫 사례 SK하이닉스): 백엔드 통합 파일 (10주차의 main.py에서 이름만 바꿈).

    python backend.py                    수출, 환율을 API로 갱신(이어 받기)한 뒤 자료가 있는 가장 최근 분기를 예측
    python backend.py --check-api        요청 2번으로 키와 응답 형식만 확인 (저장 안 함)
    python backend.py --quarter 2026Q3   대상 분기 지정
    python backend.py --no-refresh       API를 부르지 않고 data/에 저장된 자료로만 예측
    python backend.py --full-refresh     저장된 자료와 상관없이 처음부터 다시 수집
    python backend.py --full-refresh --start 2021-01   2021-01부터 다시 수집 (검증 기간 2023Q1~ 전체 사후 검증용)
    python backend.py --check-reports    data/reports.csv 검사 (커밋 전. 형식 오류면 종료 코드 1, 확인할 점은 경고로 출력)

필요한 것: .env의 CUSTOMS_API_KEY, ECOS_API_KEY, data/actuals.csv. 실제 LLM은 USE_MOCK=false와 ANTHROPIC_API_KEY가 있어야 쓴다 (기본은 mock).
아래 단계 함수는 화면에 출력하지 않고 결과만 돌려주므로 Streamlit app.py가 `import backend`로 그대로 불러 쓴다.
    refresh_data, check_api, run_forecast, read_exports, read_uploaded_csv, import_exports,
    exports_chart_table, list_target_quarters, default_target_quarter, quarter_reflected_months_text
    quarter_text, quarterly_display_table, history_display_table, exports_display_table (표시용 표: 억 달러, 조 원 단위 문자열)
    run_consensus, quarter_track_table, track_summary, consensus_window, consensus_window_history,
    consensus_timeline_table, timeline_chart_meta, consensus_display_table (컨센서스 비교: data/consensus.csv 읽기만 함)
    run_reports, reports_checks, export_conversion, export_text, reports_display_table, revenue_comparison_table,
    reports_highlights, check_reports (리포트 종합: 팀이 정리해 올린 data/reports.csv 읽기만 함)
계산과 CSV는 원, 달러 단위 숫자 그대로 두고, 단위 변환과 자릿수 표시는 표시용 표와 출력에서만 한다.
"""

import argparse
import hashlib
import logging
import math
import numbers
import os
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from hynix_nowcast import data_loader, forecaster, llm_module, preprocess

DEFAULT_DATA_DIR = Path(os.getenv("ALT_DATA_DIR") or Path(__file__).resolve().parent / "data")
# actuals.csv가 2021Q1부터라 그 전 수출, 환율은 계산에 쓰이지 않는다. 더 앞 분기를 볼 때만 앞당긴다
COLLECT_START_YM = "2021-01"
COLLECT_START_DATE = "2021-01-01"
# 저장된 자료가 있으면 마지막 달의 몇 개월 전부터 다시 받는다 (관세청이 매월 15일경 전월까지 자료를 정정함)
REFRESH_OVERLAP_MONTHS = 3
DEFAULT_ANOMALY_THRESHOLD = 2.0
CHART_MONTHS = 25
USD_PER_100M = 1e8
KRW_PER_TRILLION = 1e12
DISCLAIMER = "이 결과는 공개 통계로 계산한 참고용 추정치이며 투자 권유가 아닙니다."
# 화면 표시 상수 (app.py가 문자열을 직접 쓰지 않고 이 상수를 참조한다)
KIND_CONSENSUS = "증권가 예상 평균"
KIND_BROKER = "개별 증권사"
KIND_ALT = "알트 예상 매출"
VERDICT_LABELS = {
    forecaster.VERDICT_ABOVE: "예상보다 높음",
    forecaster.VERDICT_IN_LINE: "예상 수준",
    forecaster.VERDICT_BELOW: "예상보다 낮음",
    forecaster.VERDICT_UNKNOWN: "비교 불가",
}
HISTORY_STATUS_LABELS = {
    forecaster.FORECAST_STATUS_OK: "예측 완료",
    forecaster.FORECAST_STATUS_INSUFFICIENT: "과거 실적 부족",
    forecaster.FORECAST_STATUS_NO_DATA: "수출 자료 없음",
}
REPORTS_NOTE_COLUMN = "유의 사항"
REPORTS_CHECKED_COLUMN = "확인"
CONSENSUS_SOURCE_LABEL = "FnGuide"
WIDE_BAND_PCTP = forecaster.WIDE_BAND_PCTP
# 업로드 용량 상한 (13주차 보안 감사 5번). 관세청 시군구별 원자료는 한 달에 수천 행이라 넉넉하다
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_UPLOAD_ROWS = 100_000

EXPORTS_KEY_COLUMNS = list(preprocess.EXPORTS_KEY_COLUMNS)
FORECASTS_COLUMNS = (
    "quarter", "as_of", "estimate_krw", "lower_krw", "upper_krw",
    "qoq_change_pct", "ratio_used", "months_available", "status",
)
FORECASTS_FLOAT_COLUMNS = ("estimate_krw", "lower_krw", "upper_krw", "qoq_change_pct", "ratio_used")
# 숫자로 읽히면 "854232"와 854232가 다른 키가 되므로 문자열로 읽는다
STRING_COLUMNS = ("ym", "region", "hs_code", "date", "quarter", "as_of", "collected_at", "announced_date")


# =============================================================================
# 단계 함수 (화면 출력 없음)
# =============================================================================
def refresh_data(
    data_dir: Path = DEFAULT_DATA_DIR, today: date | None = None, full: bool = False, start_ym: str | None = None
) -> dict:
    """[데이터 갱신] ECOS 환율과 관세청 수출을 받아 저장 표와 합치고 data/에 저장한다.

    저장된 자료가 있으면 이어서 받는다: 수출은 마지막 달의 REFRESH_OVERLAP_MONTHS개월 전부터, 환율은 마지막 날부터.
    첫 실행이나 full=True면 COLLECT_START_YM, COLLECT_START_DATE부터 받는다 (start_ym을 주면 그 달 1일부터).
    관세청 원자료는 정제 전에 data/raw_exports_last.csv로 저장해, 정제가 실패해도 받은 값을 열어 볼 수 있다.
    한쪽이 RuntimeError(키 없음, API 실패)로 실패하면 warnings에 남기고 다른 쪽을 계속한다.

    Args:
        data_dir: data 폴더 경로.
        today: 수집 끝 날짜. None이면 오늘.
        full: True면 저장된 자료와 상관없이 처음부터 다시 받는다.
        start_ym: 수집 시작 달 "YYYY-MM". None이면 COLLECT_START_YM. 검증 기간(2023Q1~)을 모두 추정하려면 "2021-01"
            (기준 분기 4개와 범위용 과거 오차 3개 이상이 필요하다).

    Returns:
        dict
            exports, fx (DataFrame): 갱신 후 표 (실패한 쪽은 저장돼 있던 표)
            exports_added, fx_added (int | None): 늘어난 행 수 (실패한 쪽은 None)
            exports_period, fx_period (str): 요청한 기간
            api_calls (dict[str, int]): 이번에 보낸 요청 수 {"관세청": n, "ECOS": m}
            warnings (list[str]): 화면에 보여 줄 경고 문장

    Raises:
        ValueError: 관세청 응답의 열이나 값 형식이 예상과 달라 정제할 수 없을 때. 수출은 저장하지 않는다(환율은 저장됨).
    """
    today = today or date.today()
    collect_ym = start_ym or COLLECT_START_YM
    if not data_loader.YM_PATTERN.fullmatch(collect_ym):
        raise ValueError(f"수집 시작 달 형식 오류: {collect_ym!r} (YYYY-MM)")
    collect_date = f"{collect_ym}-01"
    paths = _paths(data_dir)
    warnings: list[str] = []
    calls_before = dict(data_loader.API_CALLS)

    fx = _read_table(paths["fx"], data_loader.FX_COLUMNS, float_columns=("usdkrw",))
    fx_start = collect_date if full or len(fx) == 0 else max(collect_date, fx["date"].max())
    fx_start = min(fx_start, today.strftime("%Y-%m-%d"))
    fx_period = f"{fx_start}~{today:%Y-%m-%d}"
    fx_added = None
    try:
        new_fx = data_loader.fetch_fx_rates(fx_start, today.strftime("%Y-%m-%d"))
    except RuntimeError as exc:
        warnings.append(f"[환율] 수집 실패, 저장된 데이터로 진행합니다 ({exc})")
    else:
        before = len(fx)
        fx = preprocess.upsert_records(fx, new_fx, ["date"])
        _write_table(fx, paths["fx"])
        fx_added = len(fx) - before

    exports = read_exports(data_dir)
    exports_start = collect_ym
    if not full and len(exports) > 0:
        exports_start = max(collect_ym, _shift_ym(exports["ym"].max(), -REFRESH_OVERLAP_MONTHS))
    exports_start = min(exports_start, today.strftime("%Y-%m"))
    exports_period = f"{exports_start}~{today:%Y-%m}"
    exports_added = None
    try:
        raw_exports = data_loader.fetch_regional_exports(exports_start, today.strftime("%Y-%m"))
    except RuntimeError as exc:
        warnings.append(f"[수출] 수집 실패, 저장된 데이터로 진행합니다 ({exc})")
    else:
        _write_table(raw_exports, paths["raw_exports"])
        try:
            new_exports = preprocess.clean_exports(raw_exports)
        except ValueError as exc:
            raise ValueError(f"{exc} / 받은 원자료: {paths['raw_exports']}") from None
        before = len(exports)
        exports = preprocess.upsert_records(exports, new_exports, EXPORTS_KEY_COLUMNS)
        _write_table(exports, paths["exports"])
        exports_added = len(exports) - before

    return {
        "exports": exports,
        "fx": fx,
        "exports_added": exports_added,
        "fx_added": fx_added,
        "exports_period": exports_period,
        "fx_period": fx_period,
        "api_calls": {name: data_loader.API_CALLS[name] - calls_before[name] for name in calls_before},
        "warnings": warnings,
    }


def check_api(today: date | None = None) -> dict:
    """[API 점검] 요청 2번으로 키와 응답 형식만 확인한다. 아무것도 저장하지 않는다.

    관세청은 경기도(이천시) 한 시도의 최근 공표 2개월, ECOS는 최근 14일만 받는다.
    관세청 원자료를 clean_exports에 넣어 정제가 되는지도 함께 본다.

    Args:
        today: 기준일. None이면 오늘.

    Returns:
        dict
            customs_raw, customs_clean (DataFrame | None): 관세청 원자료와 정제 결과
            customs_error, fx_error (str | None): 실패 메시지
            fx (DataFrame | None): 환율
            api_calls (dict[str, int]): 보낸 요청 수
    """
    today = today or date.today()
    calls_before = dict(data_loader.API_CALLS)
    current_ym = today.strftime("%Y-%m")
    result: dict = {"customs_raw": None, "customs_clean": None, "customs_error": None, "fx": None, "fx_error": None}
    try:
        result["customs_raw"] = data_loader.fetch_regional_exports(
            _shift_ym(current_ym, -3), _shift_ym(current_ym, -2), regions=("이천시",)
        )
        result["customs_clean"] = preprocess.clean_exports(result["customs_raw"])
    except (RuntimeError, ValueError) as exc:
        result["customs_error"] = str(exc)
    try:
        start = date.fromordinal(today.toordinal() - 14)
        result["fx"] = data_loader.fetch_fx_rates(f"{start:%Y-%m-%d}", f"{today:%Y-%m-%d}")
    except (RuntimeError, ValueError) as exc:
        result["fx_error"] = str(exc)
    result["api_calls"] = {name: data_loader.API_CALLS[name] - calls_before[name] for name in calls_before}
    return result


def run_forecast(
    target_quarter: str,
    data_dir: Path = DEFAULT_DATA_DIR,
    today: date | None = None,
    threshold: float = DEFAULT_ANOMALY_THRESHOLD,
) -> dict:
    """[예측 실행] 저장된 자료로 대상 분기 매출을 추정하고 근거, 브리프를 만든 뒤 예측 이력에 저장한다.

    forecast의 status가 "no_data"면 이상치, 가이던스, 이력 저장 없이 안내 문장만 만든다.
    컨콜 텍스트는 data/transcripts/<직전 분기>.txt를 읽고, 없으면 가이던스는 empty_input(판단불가)이 된다.

    Args:
        target_quarter: 대상 분기 "YYYYQn".
        data_dir: data 폴더 경로.
        today: 예측 실행일(as_of). None이면 오늘.
        threshold: 이상치 판정 z-score 기준.

    Returns:
        dict
            target_quarter (str), as_of (str "YYYY-MM-DD"), status (str: forecast의 status)
            forecast, anomaly, guidance, consistency (dict, no_data면 anomaly 이하 None)
            brief (str), facts (dict[str, str]: 화면 표시용 숫자 문자열), anomaly_ym (str | None)
            transcript_file (str | None: 읽은 컨콜 파일 이름)
            llm (dict: llm_module.generate_brief_detail 결과. llm_status, llm_message, retryable, used_fallback, usage)
            exports, quarterly, actuals, history (DataFrame: 대상 분기의 예측 이력)

    Raises:
        ValueError: 분기 형식 오류, actuals.csv 형식 오류, 컨콜 파일 인코딩 오류.
        FileNotFoundError: data/actuals.csv가 없을 때.
    """
    _validate_quarter(target_quarter)
    as_of = (today or date.today()).strftime("%Y-%m-%d")
    paths = _paths(data_dir)

    actuals = data_loader.load_actuals(str(paths["actuals"]))
    exports = read_exports(data_dir)
    fx = _read_table(paths["fx"], data_loader.FX_COLUMNS, float_columns=("usdkrw",))
    quarterly = preprocess.aggregate_quarterly(exports, fx)
    forecast = forecaster.estimate_revenue(quarterly, actuals, target_quarter, exports_df=exports)

    result = {
        "target_quarter": target_quarter,
        "as_of": as_of,
        "status": forecast["status"],
        "forecast": forecast,
        "anomaly": None,
        "guidance": None,
        "consistency": None,
        "brief": "",
        "facts": llm_module.build_brief_facts(forecast, {}, {}),
        "anomaly_ym": None,
        "transcript_file": None,
        "llm": None,
        "exports": exports,
        "quarterly": quarterly,
        "actuals": actuals,
        "history": _quarter_history(_read_forecasts(paths["forecasts"]), target_quarter),
    }
    if forecast["status"] == forecaster.FORECAST_STATUS_NO_DATA:
        result["llm"] = llm_module.generate_brief_detail(forecast, {}, {})  # LLM 없이 안내 문장을 돌려준다
        result["brief"] = result["llm"]["brief"]
        return result

    anomaly_ym = _latest_complete_ym(exports, target_quarter) or _quarter_months(target_quarter)[-1]
    anomaly = forecaster.detect_anomaly(exports, anomaly_ym, threshold)
    transcript_path = paths["transcripts"] / f"{_previous_quarter(target_quarter)}.txt"
    transcript_text = _read_transcript(transcript_path)
    guidance = llm_module.extract_guidance(transcript_text)
    consistency = forecaster.compare_guidance(forecast, guidance)
    brief_detail = llm_module.generate_brief_detail(forecast, anomaly, consistency)

    result.update(
        anomaly=anomaly,
        guidance=guidance,
        consistency=consistency,
        brief=brief_detail["brief"],
        llm=brief_detail,
        facts=llm_module.build_brief_facts(forecast, anomaly, consistency),
        anomaly_ym=anomaly_ym,
        transcript_file=transcript_path.name if transcript_text.strip() else None,
        history=_quarter_history(_save_forecast(paths["forecasts"], forecast, as_of), target_quarter),
    )
    return result


def read_exports(data_dir: Path = DEFAULT_DATA_DIR) -> pd.DataFrame:
    """저장된 exports 표(data/exports.csv)를 읽는다.

    Returns:
        exports 표. 파일이 없으면(첫 실행) dtype을 지정한 0행 표.
    """
    return _read_table(_paths(data_dir)["exports"], preprocess.EXPORTS_COLUMNS, float_columns=("export_usd",))


def read_uploaded_csv(source: object) -> pd.DataFrame:
    """올린 CSV(경로 또는 st.file_uploader 파일 객체)를 모든 열 문자열로 읽는다.

    UTF-8(BOM 포함)로 읽을 수 없으면 처음으로 되돌아가 cp949(엑셀 기본 CSV)로 다시 읽는다.

    Returns:
        모든 값이 문자열인 원자료 표 (빈칸은 "").

    Raises:
        ValueError: 원인만 담은 한국어 메시지로 바꿔 낸다(고치는 방법은 화면이 붙인다. 원래 예외는 __cause__).
            "빈 파일: ..." 내용이 없는 파일
            "인코딩 오류: ..." UTF-8, cp949 모두로 읽을 수 없는 파일 (UTF-16 등)
            "CSV 형식 오류: ..." 쉼표 구분이 맞지 않는 파일
            "용량 초과: ..." MAX_UPLOAD_BYTES(5MB)보다 크거나 MAX_UPLOAD_ROWS(10만 행)보다 행이 많은 파일
    """
    size = _upload_size_bytes(source)
    if size is not None and size > MAX_UPLOAD_BYTES:
        raise ValueError(
            f"용량 초과: {size / 1024 / 1024:.1f}MB (상한 {MAX_UPLOAD_BYTES // 1024 // 1024}MB)"
        )
    # 상한보다 1행만 더 읽어 초과 여부를 판단한다 (큰 파일을 끝까지 메모리에 올리지 않는다)
    read_options = {"dtype": str, "keep_default_na": False, "nrows": MAX_UPLOAD_ROWS + 1}
    can_seek = hasattr(source, "seek") and (not hasattr(source, "seekable") or source.seekable())
    try:
        try:
            if can_seek:
                source.seek(0)
            table = pd.read_csv(source, encoding="utf-8-sig", **read_options)
        except UnicodeDecodeError:
            if can_seek:
                source.seek(0)
            table = pd.read_csv(source, encoding="cp949", **read_options)
    except pd.errors.EmptyDataError as exc:
        raise ValueError("빈 파일: 파일에 내용이 없습니다.") from exc
    except UnicodeDecodeError as exc:
        raise ValueError("인코딩 오류: UTF-8과 cp949(엑셀 기본 CSV)로 모두 읽을 수 없습니다 (UTF-16 등).") from exc
    except pd.errors.ParserError as exc:
        raise ValueError(_csv_parser_error_message(exc)) from exc
    if len(table) > MAX_UPLOAD_ROWS:
        raise ValueError(f"용량 초과: 데이터 행 상한 {MAX_UPLOAD_ROWS:,}행 초과")
    return table


# pandas 읽기 오류 원문 예: "Error tokenizing data. C error: Expected 2 fields in line 3, saw 4"
_PARSER_FIELD_COUNT = re.compile(r"Expected (\d+) fields in line (\d+), saw (\d+)")


def _csv_parser_error_message(exc: Exception) -> str:
    """pandas 읽기 오류를 화면에 보일 한국어 원인 한 줄로 바꾼다 (보안 체크리스트 N3).

    라이브러리 원문(영어, 내부 파서 이름)은 화면에 보이지 않는다. 원래 예외는 호출부가 __cause__로 남긴다.
    칸 수가 맞지 않는 오류면 고칠 곳을 찾을 수 있게 줄 번호와 칸 수만 옮겨 적는다.

    Returns:
        "CSV 형식 오류: ..."로 시작하는 문장.
    """
    match = _PARSER_FIELD_COUNT.search(str(exc))
    if match:
        expected, line, seen = match.groups()
        return (
            f"CSV 형식 오류: {line}번째 줄의 칸 수({seen}개)가 첫 줄 열 수({expected}개)와 다릅니다 "
            "(값 안의 쉼표는 큰따옴표로 감싸야 함)."
        )
    return "CSV 형식 오류: 쉼표로 구분된 표로 읽을 수 없습니다 (닫히지 않은 큰따옴표 등)."


def _upload_size_bytes(source: object) -> int | None:
    """올린 파일의 바이트 크기. st.file_uploader 파일은 size, 파일 객체는 seek/tell, 경로는 파일 크기로 잰다.

    Returns:
        바이트 수. 잴 수 없으면 None (행 수 상한으로만 막는다).
    """
    size = getattr(source, "size", None)
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        return size
    if hasattr(source, "seek") and hasattr(source, "tell") and (not hasattr(source, "seekable") or source.seekable()):
        position = source.tell()
        source.seek(0, os.SEEK_END)
        end = source.tell()
        source.seek(position)
        return end
    if isinstance(source, (str, Path)) and Path(source).is_file():
        return Path(source).stat().st_size
    return None


def import_exports(raw_df: pd.DataFrame, data_dir: Path = DEFAULT_DATA_DIR, today: date | None = None) -> dict:
    """[CSV로 갱신] 올린 수출 원자료(K-stat 등)를 정제해 저장된 exports 표와 합치고 저장한다.

    collected_at 열이 없으면 정제 후 올린 날짜로 채운다(오류 메시지에는 올린 열만 나온다).

    Args:
        raw_df: read_uploaded_csv 결과. 바꾸지 않는다.
        data_dir: data 폴더 경로.
        today: collected_at으로 쓸 날짜. None이면 오늘.

    Returns:
        dict
            exports (DataFrame): 저장한 exports 표
            raw_rows, clean_rows (int): 올린 행 수, 정제 후 남은 행 수
            added (int): 저장 표에서 늘어난 행 수
            updated (int): 이번 업로드의 정제된 키 중 기존 저장 표와 겹쳐 교체한 행 수

    Raises:
        ValueError: "필수 열 누락: ..." (clean_exports). 저장하지 않는다.
    """
    # collected_at은 정제한 뒤에 채운다. 정제 전에 열을 붙이면 '필수 열 누락' 메시지의 '이 파일에서 읽은 열'에
    # 사용자가 올리지 않은 collected_at이 섞여 나온다. 열이 없을 때 clean_exports는 모든 행을 같은 수집일로 보므로
    # 정제 결과(중복 처리 포함)는 정제 전에 채우던 때와 같다.
    new_exports = preprocess.clean_exports(raw_df)
    if data_loader.COLLECTED_AT_COLUMN not in {str(column).strip() for column in raw_df.columns}:
        new_exports[data_loader.COLLECTED_AT_COLUMN] = (today or date.today()).strftime("%Y-%m-%d")
    stored = read_exports(data_dir)
    stored_keys = stored[EXPORTS_KEY_COLUMNS].drop_duplicates()
    new_keys = new_exports[EXPORTS_KEY_COLUMNS].drop_duplicates()
    updated = len(new_keys.merge(stored_keys, on=EXPORTS_KEY_COLUMNS, how="inner"))
    exports = preprocess.upsert_records(stored, new_exports, EXPORTS_KEY_COLUMNS)
    _write_table(exports, _paths(data_dir)["exports"])
    return {
        "exports": exports,
        "raw_rows": len(raw_df),
        "clean_rows": len(new_exports),
        "added": len(exports) - len(stored),
        "updated": updated,
    }


def exports_chart_table(exports: pd.DataFrame, last_months: int = CHART_MONTHS) -> pd.DataFrame:
    """이천, 청주 월별 수출 차트용 표를 만든다.

    Returns:
        index가 ym, 열이 지역, 값이 억 달러인 표 (최근 last_months개월). 자료가 없으면 0행.
    """
    target = exports.loc[exports["region"].isin(preprocess.ALLOWED_REGIONS)]
    table = target.pivot_table(index="ym", columns="region", values="export_usd", aggfunc="sum")
    return (table / USD_PER_100M).sort_index().tail(last_months)


def exports_chart_long(exports: pd.DataFrame, last_months: int = CHART_MONTHS) -> pd.DataFrame:
    """Altair 차트용으로 이천시·청주시 월별 수출을 긴 표로 만든다.

    Returns:
        열이 ym, region, export_100m_usd인 표. 행은 최근 last_months개월과 허용 지역만 포함한다.
    """
    target = exports.loc[
        exports["region"].isin(preprocess.ALLOWED_REGIONS),
        ["ym", "region", "export_usd"],
    ]
    grouped = (
        target.groupby(["ym", "region"], as_index=False)["export_usd"]
        .sum()
        .assign(export_100m_usd=lambda frame: frame["export_usd"] / USD_PER_100M)
    )
    recent_months = sorted(grouped["ym"].dropna().unique())[-last_months:]
    return grouped.loc[
        grouped["ym"].isin(recent_months),
        ["ym", "region", "export_100m_usd"],
    ].sort_values(["ym", "region"]).reset_index(drop=True)


# list_target_quarters와 default_target_quarter가 같은 Rerun에서 estimate_revenue를 두 번 돌리지 않도록
# 입력 파일 내용 해시와 함수 기준으로 예측 가능 분기 목록을 공유한다
_FORECASTABLE_CACHE: dict[str, tuple[tuple[object, ...], list[str]]] = {}


def _file_digest(path: Path) -> str | None:
    """파일 내용 해시를 돌려준다. 파일이 없으면 None."""
    if not path.is_file():
        return None
    return hashlib.blake2b(path.read_bytes(), digest_size=16).hexdigest()


def _forecastable_quarters(data_dir: Path = DEFAULT_DATA_DIR) -> list[str] | None:
    """매출 예측이 가능한 분기(estimate_revenue status == 'ok')를 최근 순으로 돌려준다.

    list_target_quarters와 default_target_quarter가 같은 판정을 공유해 Rerun마다 한 번만 계산한다.
    actuals.csv를 읽을 수 없으면(없거나 형식 오류) None을 돌려줘 호출부가 전체 목록으로 안전 폴백한다.
    """
    paths = _paths(data_dir)
    cache_key = str(Path(data_dir).resolve())
    fingerprint = (
        _file_digest(paths["exports"]),
        _file_digest(paths["fx"]),
        _file_digest(paths["actuals"]),
        id(data_loader.load_actuals),
        id(forecaster.estimate_revenue),
    )
    cached = _FORECASTABLE_CACHE.get(cache_key)
    if cached is not None and cached[0] == fingerprint:
        return list(cached[1])

    try:
        actuals = data_loader.load_actuals(str(paths["actuals"]))
    except (FileNotFoundError, ValueError):
        return None
    exports = read_exports(data_dir)
    if len(exports) == 0:
        result: list[str] = []
    else:
        fx = _read_table(paths["fx"], data_loader.FX_COLUMNS, float_columns=("usdkrw",))
        quarterly = preprocess.aggregate_quarterly(exports, fx)
        candidates = sorted({str(quarter) for quarter in quarterly["quarter"].dropna()}, reverse=True)
        result = [
            quarter
            for quarter in candidates
            if forecaster.estimate_revenue(quarterly, actuals, quarter, exports_df=exports)["status"]
            == forecaster.FORECAST_STATUS_OK
        ]
    _FORECASTABLE_CACHE[cache_key] = (fingerprint, result)
    return list(result)


def list_target_quarters(
    data_dir: Path = DEFAULT_DATA_DIR, today: date | None = None, forecastable_only: bool = True
) -> list[str]:
    """대상 분기 선택 목록을 만든다.

    기본값(forecastable_only=True): 두 지역 수출, 환율, 과거 4개 분기 실적을 모두 충족해
    estimate_revenue status가 ok인 분기만 최근 순으로 돌려준다.
    예측 가능한 분기가 0개이거나 actuals.csv를 읽을 수 없으면 전체 목록(수출 자료 분기 + 진행 중인 분기)으로 폴백한다.

    Returns:
        "YYYYQn" 목록 (최근 분기부터).
    """
    if forecastable_only:
        forecastable = _forecastable_quarters(data_dir)
        if forecastable:
            return forecastable
    quarters = {_quarter_of(ym) for ym in read_exports(data_dir)["ym"].dropna()}
    quarters.add(_quarter_of((today or date.today()).strftime("%Y-%m")))
    return sorted(quarters, reverse=True)


def quarter_reflected_months_text(exports: pd.DataFrame, quarter: str) -> str:
    """대상 분기에서 두 지역 수출이 모두 집계된 달을 짧은 한글 기간 문구로 돌려준다.

    예: '10월 반영', '10~11월 반영', '10~12월 반영', 비연속 달은 '10, 12월 반영'.
    집계된 달이 없거나 분기 형식이 틀리면 '-'.
    """
    if not isinstance(quarter, str) or not isinstance(exports, pd.DataFrame) or len(exports) == 0:
        return "-"
    if not {"ym", "region"} <= set(exports.columns):
        return "-"
    try:
        _validate_quarter(quarter)
    except ValueError:
        return "-"
    quarter_months = set(_quarter_months(quarter))
    reflected = [ym for ym in _complete_months(exports) if ym in quarter_months]
    if not reflected:
        return "-"
    month_nums = [int(ym[5:7]) for ym in reflected]
    if len(month_nums) == 1:
        return f"{month_nums[0]}월 반영"
    if month_nums[-1] - month_nums[0] + 1 == len(month_nums):
        return f"{month_nums[0]}~{month_nums[-1]}월 반영"
    return f"{', '.join(str(month) for month in month_nums)}월 반영"


def _single_quarter_text(text: str) -> str:
    if len(text) == 6 and text[:4].isascii() and text[:4].isdigit() and text[4] == "Q" and text[5] in "1234":
        return f"{text[:4]}년 {text[5]}분기"
    return text


def quarter_text(quarter: object) -> str:
    """'YYYYQn'을 'YYYY년 N분기'로, 'YYYYQn~YYYYQn' 구간을 'YYYY년 N분기~YYYY년 N분기'로 바꾼다.

    형식이 다르면 문자열 그대로, None(또는 NaN)은 '-'를 돌려준다 (예외 없음).
    """
    if quarter is None or (isinstance(quarter, float) and math.isnan(quarter)):
        return "-"
    text = str(quarter)
    if "~" in text:
        start, _, end = text.partition("~")
        return f"{_single_quarter_text(start.strip())}~{_single_quarter_text(end.strip())}"
    return _single_quarter_text(text)


def quarterly_display_table(quarterly: pd.DataFrame) -> pd.DataFrame:
    """분기 집계 표를 읽기 쉬운 단위의 문자열 표로 바꾼다 (화면 표시용, 계산과 저장에는 쓰지 않는다).

    Returns:
        열이 분기, 수출(억 달러), 반영된 수출 개월, 평균 환율(원)인 새 DataFrame. 값이 없으면 "-".
    """
    return pd.DataFrame(
        {
            "분기": quarterly["quarter"].map(quarter_text),
            "수출(억 달러)": quarterly["export_usd"].map(lambda value: _number_text(value / USD_PER_100M, 1)),
            "반영된 수출 개월": quarterly["months_available"],
            "평균 환율(원)": quarterly["fx_avg"].map(lambda value: _number_text(value, 2)),
        }
    )


def history_display_table(history: pd.DataFrame) -> pd.DataFrame:
    """예측 이력 표를 읽기 쉬운 단위의 문자열 표로 바꾼다 (화면 표시용, forecasts.csv는 원 단위 그대로).

    Returns:
        열이 분기, 실행일, 알트 예상 매출(조 원), 하한(조 원), 상한(조 원), 지난 분기 대비,
        수출 대비 매출 배수, 반영된 수출 개월, 상태인 새 DataFrame.
    """
    def trillion(value: object) -> str:
        number = _finite_float(value)
        return _number_text(number / KRW_PER_TRILLION, 1) if number is not None else "-"

    def status_text(value: object) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return "-"
        text = str(value)
        return HISTORY_STATUS_LABELS.get(text, text)

    return pd.DataFrame(
        {
            "분기": history["quarter"].map(quarter_text),
            "실행일": history["as_of"],
            "알트 예상 매출(조 원)": history["estimate_krw"].map(trillion),
            "하한(조 원)": history["lower_krw"].map(trillion),
            "상한(조 원)": history["upper_krw"].map(trillion),
            "지난 분기 대비": history["qoq_change_pct"].map(_pct_text),
            "수출 대비 매출 배수": history["ratio_used"].map(lambda value: _number_text(value, 2)),
            "반영된 수출 개월": history["months_available"],
            "상태": history["status"].map(status_text),
        }
    )


def exports_display_table(exports: pd.DataFrame) -> pd.DataFrame:
    """exports 표를 읽기 쉬운 단위의 문자열 표로 바꾼다 (화면 표시용).

    Returns:
        열이 월, 지역, 수출(억 달러), 수집일인 새 DataFrame.
    """
    return pd.DataFrame(
        {
            "월": exports["ym"],
            "지역": exports["region"],
            "수출(억 달러)": exports["export_usd"].map(lambda value: _number_text(value / USD_PER_100M, 2)),
            "수집일": exports["collected_at"].fillna("-"),
        }
    )


def default_target_quarter(data_dir: Path = DEFAULT_DATA_DIR, today: date | None = None) -> str:
    """기본 대상 분기를 고른다: 예측 가능한 가장 최근 분기.

    예측 가능한 분기가 없거나 actuals.csv를 읽을 수 없으면 두 지역 수출이 모두 있는 가장 최근 달의 분기로 폴백한다.
    진행 중인 분기는 첫 달 자료가 공표되는 15일 무렵까지 자료가 0개월이라 바로 고르면 no_data가 된다.

    Returns:
        "YYYYQn". 저장된 자료가 없으면 진행 중인 분기.
    """
    forecastable = _forecastable_quarters(data_dir)
    if forecastable:
        return forecastable[0]
    complete = _complete_months(read_exports(data_dir))
    if complete:
        return _quarter_of(complete[-1])
    return _quarter_of((today or date.today()).strftime("%Y-%m"))


# =============================================================================
# 컨센서스 비교 (E구역)
# =============================================================================
# 검증 기준 문서의 평가 시점 t3 = 분기 종료 다음 달 16일. 컨센서스는 그 전날까지의 마지막 값(직전 영업일)을 쓴다
T3_DAY = 16
POSTHOC_NOTE = "실적 발표 뒤 다시 계산"


def run_consensus(forecast: dict, as_of: str, data_dir: Path = DEFAULT_DATA_DIR, actuals: pd.DataFrame | None = None) -> dict:
    """[컨센서스 비교] data/consensus.csv에서 대상 분기의 최신 컨센서스를 골라 알트 예상 범위와 비교한다.

    대상 분기 실적이 이미 actuals에 있으면 알트 추정과 실적도 비교한다 (이때 알트 값은 사후 재계산).

    Args:
        forecast: run_forecast 결과의 result["forecast"].
        as_of: run_forecast 결과의 result["as_of"] (예측과 같은 시점으로 비교, 그 뒤 기준일은 쓰지 않는다).
        data_dir: data 폴더 경로.
        actuals: run_forecast 결과의 result["actuals"]. None이면 실적 비교를 하지 않는다.

    Returns:
        dict
            quarter, as_of (str), timepoint (str|None: 반영 개월 수 기준 "t1", "t2", "t3")
            timepoint_by_date (str|None: 예측 실행일 기준 시점), timepoint_note (str|None: 둘이 어긋날 때 안내)
            consensus (dict: preprocess.select_consensus 결과), comparison (dict: forecaster.compare_consensus 결과)
            actual (dict: forecaster.compare_actual 결과)
            facts (dict[str, str] 11개: quarter, estimate, range, consensus, consensus_date, source, gap,
                   band_width, verdict, timepoint, actual_error. 값이 없으면 "-")
            history (DataFrame: 대상 분기의 consensus_date <= as_of 기록 전체, 기준일 오름차순.
                     화면 표시 기간은 consensus_window가 정하고, 리포트의 발간일 컨센서스는 이 전체 기록을 쓴다)

    Raises:
        FileNotFoundError: data/consensus.csv가 없을 때.
        ValueError: load_consensus 메시지 그대로.
    """
    table = _read_consensus(data_dir)
    forecast = forecast if isinstance(forecast, dict) else {}
    quarter = forecast.get("quarter")
    consensus = preprocess.select_consensus(table, quarter, as_of)
    comparison = forecaster.compare_consensus(forecast, consensus)
    actual = forecaster.compare_actual(forecast, _actual_record(actuals, quarter))
    timepoint = forecaster.timepoint_label(forecast.get("months_available"))
    by_date = timepoint_by_date(quarter, str(as_of)) if isinstance(quarter, str) else None
    history = (
        table.loc[(table["quarter"] == quarter) & (table["consensus_date"] <= str(as_of))]
        .sort_values("consensus_date", kind="stable")
        .reset_index(drop=True)
    )
    band = comparison["band_width_pctp"]
    facts = {
        "quarter": quarter if isinstance(quarter, str) else "-",
        "estimate": _krw_text(forecast.get("estimate_krw")),
        "range": _range_text(forecast.get("lower_krw"), forecast.get("upper_krw")),
        "consensus": _krw_text(consensus["consensus_revenue_krw"]),
        "consensus_date": consensus["consensus_date"] or "-",
        "source": consensus["source"] or "-",
        "gap": _pct_text(comparison["gap_pct"]),
        "band_width": "-" if band is None else f"{band:.1f}%",
        "verdict": comparison["verdict"],
        "timepoint": timepoint or "-",
        "actual_error": _pct_text(actual["error_pct"]),
    }
    return {
        "quarter": quarter,
        "as_of": as_of,
        "timepoint": timepoint,
        "timepoint_by_date": by_date,
        "timepoint_note": _timepoint_note(timepoint, by_date, forecast.get("months_available")),
        "consensus": consensus,
        "comparison": comparison,
        "actual": actual,
        "facts": facts,
        "history": history,
    }


def _consensus_source_text(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return CONSENSUS_SOURCE_LABEL
    text = str(value).strip()
    if not text or text.startswith(CONSENSUS_SOURCE_LABEL):
        return CONSENSUS_SOURCE_LABEL
    return text


def consensus_display_table(history: pd.DataFrame) -> pd.DataFrame:
    """증권가 예상 기록 표를 화면용 문자열 표로 바꾼다 (계산과 저장에 쓰지 않는다).

    Returns:
        열이 기준일, 증권가 예상 평균(조 원), 출처인 새 DataFrame. 0행이면 0행.
    """
    return pd.DataFrame(
        {
            "기준일": history["consensus_date"].astype(str),
            "증권가 예상 평균(조 원)": history["consensus_revenue_krw"].map(
                lambda value: _number_text(value / KRW_PER_TRILLION, 2)
            ),
            "출처": history["source"].map(_consensus_source_text),
        }
    )


TRACK_COLUMNS = (
    "quarter", "t3_date", "actual_trillion", "alt_trillion", "lower_trillion", "upper_trillion",
    "consensus_trillion", "verdict", "surprise", "hit", "stage", "basis_date", "timepoint",
)
STAGE_T3 = "t3"            # 실적이 나온 과거 분기: t3 시점으로 다시 계산한 값 (사후 재계산)
STAGE_CURRENT = "현재"     # 실적 발표 전 예측 대상 분기: 예측 실행일 기준 값
# 팀 검증 기준 문서의 평가 기간 (2022년은 개발 기간이라 사후 검증 요약에서 뺀다)
EVAL_START_QUARTER = "2023Q1"
EVAL_END_QUARTER = "2026Q2"


def quarter_track_table(forecast_result: dict | None, data_dir: Path = DEFAULT_DATA_DIR) -> pd.DataFrame:
    """과거 분기를 검증 기준의 t3 시점으로 다시 계산해 실적, 알트, 컨센서스, 판정, 적중을 한 표로 모은다 (사후 검증).

    t3 = 분기 종료 다음 달 16일. 알트는 3개월 수출이 모두 반영된 추정(estimate_revenue를 분기마다 다시 부름,
    대상 분기와 그 뒤 실적은 쓰지 않음), 컨센서스는 consensus_date < t3인 마지막 값이다.
    실적 서프라이즈는 forecaster.classify_surprise(±5.3%), 적중은 알트 판정과 서프라이즈 구분이 같은 경우.
    아직 실적이 없는 예측 대상 분기는 마지막 행에 as_of 이전 최신 컨센서스로 넣는다 (actual, surprise, hit 비움).
    이 행의 알트는 t3가 아니라 지금 예측값이므로 stage="현재", basis_date=as_of, timepoint는 반영 개월 수(t1~t3)다.

    Returns:
        열이 TRACK_COLUMNS인 새 DataFrame. 금액은 조 원 float(없으면 NaN), verdict와 surprise는 문자열(없으면 None),
        hit는 bool 또는 None, stage는 "t3" 또는 "현재", basis_date는 값을 고른 기준일("YYYY-MM-DD").
        예측 결과가 없으면 0행. consensus.csv가 없거나 잘못되면 컨센서스 없이 만든다.
    """
    columns = list(TRACK_COLUMNS)
    if not isinstance(forecast_result, dict) or forecast_result.get("quarterly") is None:
        return pd.DataFrame(columns=columns)
    quarterly, actuals = forecast_result["quarterly"], forecast_result["actuals"]
    try:
        consensus = _read_consensus(data_dir)
    except (FileNotFoundError, ValueError):
        consensus = None
    rows: list[dict] = []
    for record in actuals.to_dict("records"):
        quarter = record["quarter"]
        forecast = forecaster.estimate_revenue(quarterly, actuals, quarter, exports_df=forecast_result.get("exports"))
        if forecast["status"] != forecaster.FORECAST_STATUS_OK or forecast["months_available"] != 3:
            continue
        t3 = t3_date(quarter)
        consensus_krw = _quarter_consensus_krw(consensus, quarter, _shift_date(t3, -1))
        verdict = _verdict_against(forecast, consensus_krw)
        actual_krw = float(record["revenue_krw"])
        surprise = forecaster.classify_surprise(actual_krw, consensus_krw)
        hit = None
        if surprise is not None and verdict in forecaster.VERDICT_TO_SURPRISE:
            hit = forecaster.VERDICT_TO_SURPRISE[verdict] == surprise
        rows.append({**_track_row(quarter, t3, actual_krw, forecast, consensus_krw, verdict, surprise, hit),
                     "stage": STAGE_T3, "basis_date": t3, "timepoint": "t3"})
    target = forecast_result.get("forecast") or {}
    if forecast_result.get("status") == forecaster.FORECAST_STATUS_OK and target.get("quarter") not in set(actuals["quarter"]):
        consensus_krw = _quarter_consensus_krw(consensus, target["quarter"], str(forecast_result.get("as_of")))
        verdict = _verdict_against(target, consensus_krw)
        rows.append({
            **_track_row(target["quarter"], t3_date(target["quarter"]), None, target, consensus_krw, verdict, None, None),
            "stage": STAGE_CURRENT,
            "basis_date": str(forecast_result.get("as_of")),
            "timepoint": forecaster.timepoint_label(target.get("months_available")),
        })
    return pd.DataFrame(rows, columns=columns)


def track_summary(track: pd.DataFrame) -> dict:
    """사후 검증 표에서 검증 기준의 평가 기간(2023Q1~2026Q2) 분기만 골라 적중 수와 "항상 부합" 기준선 적중 수를 센다.

    보고만 한다 (합격 기준이 아니다). 평가 기간 밖 분기(2022년 개발 기간, 2026Q3 이후)는 표에는 보이지만 요약에서 뺀다.

    Returns:
        dict: scored(int: 평가 기간 중 판정과 실적 서프라이즈가 모두 있는 분기 수), alt_hits(int),
        baseline_hits(int: 서프라이즈가 부합인 분기 수), quarters(str: 실제로 센 첫~끝 분기 또는 "-"),
        eval_period(str: "2023Q1~2026Q2"), eval_total(int: 평가 기간 분기 수 14).
    """
    period = f"{EVAL_START_QUARTER}~{EVAL_END_QUARTER}"
    total = (int(EVAL_END_QUARTER[:4]) - int(EVAL_START_QUARTER[:4])) * 4 + int(EVAL_END_QUARTER[5]) - int(EVAL_START_QUARTER[5]) + 1
    in_period = (track["quarter"] >= EVAL_START_QUARTER) & (track["quarter"] <= EVAL_END_QUARTER) if len(track) else None
    scored = track.loc[in_period & track["hit"].notna()] if len(track) else track
    if len(scored) == 0:
        return {"scored": 0, "alt_hits": 0, "baseline_hits": 0, "quarters": "-", "eval_period": period, "eval_total": total}
    return {
        "scored": int(len(scored)),
        "alt_hits": int(sum(bool(value) for value in scored["hit"])),
        "baseline_hits": int((scored["surprise"] == forecaster.SURPRISE_IN_LINE).sum()),
        "quarters": f"{scored['quarter'].min()}~{scored['quarter'].max()}",
        "eval_period": period,
        "eval_total": total,
    }


_TIMEPOINT_MONTHS_LABELS = {"t1": "1개월 반영", "t2": "2개월 반영", "t3": "3개월 반영"}


def track_display_table(track: pd.DataFrame) -> pd.DataFrame:
    """과거 검증 표를 화면용 문자열 표로 바꾼다.

    Returns:
        열이 분기, 기준 시점, 실제 매출(조 원), 알트 예상(범위, 조 원), 증권가 예상(조 원),
        알트 판정, 적중인 7열 DataFrame (조 원). 서프라이즈 열은 두지 않는다.
        기준 시점은 과거 분기 "3개월 반영 YYYY-MM-DD", 대상 분기 "현재 예상 YYYY-MM-DD (N개월 반영)".
    """
    def trillion(value: object) -> str:
        return _number_text(value, 2)

    def verdict_text(value: object) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return "-"
        text = str(value)
        return VERDICT_LABELS.get(text, text)

    def hit_text(value: object) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return "-"
        return "O" if bool(value) else "X"

    return pd.DataFrame(
        {
            "분기": track["quarter"].map(quarter_text),
            "기준 시점": [
                f"3개월 반영 {basis}"
                if stage == STAGE_T3
                else f"현재 예상 {basis} ({_TIMEPOINT_MONTHS_LABELS.get(timepoint, '-')})"
                for stage, basis, timepoint in zip(track["stage"], track["basis_date"], track["timepoint"])
            ],
            "실제 매출(조 원)": track["actual_trillion"].map(trillion),
            "알트 예상(범위, 조 원)": [
                f"{trillion(alt)} ({trillion(lower)}~{trillion(upper)})"
                for alt, lower, upper in zip(track["alt_trillion"], track["lower_trillion"], track["upper_trillion"])
            ],
            "증권가 예상(조 원)": track["consensus_trillion"].map(trillion),
            "알트 판정": track["verdict"].map(verdict_text),
            "적중": track["hit"].map(hit_text),
        }
    )


TRACK_STAGE_LABELS = {
    STAGE_T3: "실적 발표 뒤 다시 계산",
    STAGE_CURRENT: "현재 예상",
}
TRACK_SERIES_LABELS = {
    "actual_trillion": "실제 매출",
    "alt_trillion": KIND_ALT,
    "consensus_trillion": KIND_CONSENSUS,
}


def track_chart_long(track: pd.DataFrame) -> pd.DataFrame:
    """과거 검증 표를 차트용 긴 표로 바꾼다 (화면 차트 전용).

    Returns:
        열이 quarter, series(TRACK_SERIES_LABELS 값), stage("t3", "현재"),
        stage_label(TRACK_STAGE_LABELS 값), trillion(float),
        lower, upper(float: 알트 행만, 나머지 NaN)인 7열 DataFrame. 값이 없는 칸은 뺀다.
    """
    rows: list[dict] = []
    for record in track.to_dict("records"):
        stage = record["stage"]
        stage_label = TRACK_STAGE_LABELS.get(stage, str(stage))
        for column, label in TRACK_SERIES_LABELS.items():
            value = record[column]
            if value is None or pd.isna(value):
                continue
            is_alt = column == "alt_trillion"
            rows.append({
                "quarter": record["quarter"],
                "series": label,
                "stage": stage,
                "stage_label": stage_label,
                "trillion": float(value),
                "lower": float(record["lower_trillion"]) if is_alt else float("nan"),
                "upper": float(record["upper_trillion"]) if is_alt else float("nan"),
            })
    return pd.DataFrame(
        rows,
        columns=["quarter", "series", "stage", "stage_label", "trillion", "lower", "upper"],
    )


WINDOW_BASIS_PREVIOUS = "직전 분기 실적 발표일"
WINDOW_BASIS_QUARTER_START = "분기 첫날"


def consensus_window(consensus_view: dict | None, forecast_result: dict | None) -> dict:
    """대상 분기가 FnGuide FQ1(다음 발표 분기)이었던 기간을 정한다 (컨센서스 추이 그래프와 기록 표의 표시 기간).

    시작 = 직전 분기 실적 발표일 (convert_fnguide.py의 매핑에서 발표 당일 FQ1이 이 분기로 넘어온다).
           actuals에 직전 분기가 없으면 분기 첫날부터 보여 주고 notes에 알린다.
    끝 = 예측 실행일과 이 분기 실적 발표 전날 중 이른 날 (발표 뒤 FQ1은 다음 분기 값이다).
    컨센서스 선은 기간 안 자료 마지막 날(last_data_date)에서 끝나고 그 뒤로 잇지 않는다.
    판정과 지표는 이 기간과 상관없이 예측 실행일 이전 최신 값으로 정한다 (run_consensus).

    Args:
        consensus_view: run_consensus 결과 (quarter, as_of, history를 쓴다).
        forecast_result: run_forecast 결과 (actuals의 announced_date를 쓴다). None이면 발표일을 모르는 것으로 본다.

    Returns:
        dict: quarter (str|None), start, end (str "YYYY-MM-DD" 또는 None), start_basis ("직전 분기 실적 발표일",
        "분기 첫날" 또는 None), announced_date (str|None: 이 분기 실적 발표일), posthoc (bool: 실적 발표 뒤에 보는 분기),
        last_data_date (str|None: 기간 안 마지막 컨센서스 기준일), points (int: 기간 안 컨센서스 행 수),
        notes (list[str]: 화면 안내). 분기나 예측 실행일 형식이 틀리면 start, end가 None.
    """
    window = {
        "quarter": None, "start": None, "end": None, "start_basis": None, "announced_date": None,
        "posthoc": False, "last_data_date": None, "points": 0, "notes": [],
    }
    if not isinstance(consensus_view, dict) or not isinstance(consensus_view.get("quarter"), str):
        return window
    quarter, as_of = consensus_view["quarter"], str(consensus_view.get("as_of"))
    window["quarter"] = quarter
    try:
        _validate_quarter(quarter)
        date.fromisoformat(as_of)
    except ValueError:
        return window
    actuals = forecast_result.get("actuals") if isinstance(forecast_result, dict) else None
    previous = _previous_quarter(quarter)
    previous_announced = _announced_date(actuals, previous)
    announced = _announced_date(actuals, quarter)
    notes: list[str] = []
    if previous_announced is None:
        start, basis = f"{_quarter_months(quarter)[0]}-01", WINDOW_BASIS_QUARTER_START
        notes.append(f"직전 분기({quarter_text(previous)}) 실적 발표일 자료 없음 → 분기 첫날부터 표시")
    else:
        start, basis = previous_announced, WINDOW_BASIS_PREVIOUS
    end = as_of if announced is None else min(as_of, _shift_date(announced, -1))
    history = consensus_view.get("history")
    rows = _rows_between(history, "consensus_date", start, end)
    last = str(rows["consensus_date"].iloc[-1]) if len(rows) else None
    posthoc = announced is not None and announced <= as_of
    if start > end:
        notes.append(f"예측 실행일({as_of})이 직전 분기 실적 발표 전 → 아직 추이 집계 시작 전")
    elif last is None:
        notes.append(f"{start}~{end} 증권가 예상 평균 자료 없음 (자료 반영 전)")
    elif last < end:
        notes.append(f"증권가 예상 자료 마지막 날 {last} → 그 뒤로 선을 잇지 않음 (이후 자료 반영 전)")
    if posthoc:
        notes.append(f"실적 발표({announced}) 전날까지 표시, 알트 값은 {POSTHOC_NOTE}한 값")
    window.update(
        start=start, end=end, start_basis=basis, announced_date=announced, posthoc=posthoc,
        last_data_date=last, points=int(len(rows)), notes=notes,
    )
    return window


def consensus_window_history(consensus_view: dict | None, forecast_result: dict | None) -> pd.DataFrame:
    """run_consensus의 history 중 consensus_window 기간 안 행만 남긴 새 표 (화면 기록 표와 추이 그래프용).

    history 자체는 바꾸지 않는다: 리포트의 발간일 컨센서스는 이 기간 밖 값(그 분기가 FQ2~FQ4일 때)도 쓴다.

    Returns:
        history와 같은 열의 새 DataFrame (기준일 오름차순, 행 번호 0부터). 기간을 정할 수 없으면 0행.
    """
    history = consensus_view.get("history") if isinstance(consensus_view, dict) else None
    window = consensus_window(consensus_view, forecast_result)
    if history is None:
        return pd.DataFrame(columns=list(data_loader.CONSENSUS_COLUMNS))
    if window["start"] is None:
        return history.iloc[0:0].copy()
    return _rows_between(history, "consensus_date", window["start"], window["end"])


def consensus_timeline_table(
    consensus_view: dict | None, reports_view: dict | None, forecast_result: dict | None
) -> pd.DataFrame:
    """대상 분기가 FQ1이었던 기간(consensus_window)의 일별 컨센서스, 증권사 리포트 추정, 알트 추정을 날짜 축 한 표로 모은다.

    - 컨센서스: 기간 안 행만. 자료 마지막 날 뒤로 값을 잇지 않는다 (마지막 값을 예측 실행일까지 늘이지 않음).
    - 증권사: reports_view["table"](증권사별 최신 1건) 중 발간일이 기간 안인 행. 기간 밖 리포트는 리포트 표에만 있다.
    - 알트 추정: 기간 시작일과 끝날 두 점(가로선). 실적이 발표된 분기는 이름에 '사후 재계산'을 붙인다.
    시그니처는 리포트 브랜치와 같다 (리포트가 없으면 reports_view=None).

    Returns:
        열이 kind(KIND_CONSENSUS, KIND_BROKER, KIND_ALT), name, date(str "YYYY-MM-DD"),
        revenue_trillion(float)인 새 DataFrame. 날짜 오름차순. 기간 안에 증권가 예상과 리포트가 모두 없으면 0행.
    """
    columns = ["kind", "name", "date", "revenue_trillion"]
    window = consensus_window(consensus_view, forecast_result)
    if window["start"] is None or window["start"] > window["end"]:
        return pd.DataFrame(columns=columns)
    rows: list[dict] = []
    for record in consensus_window_history(consensus_view, forecast_result).to_dict("records"):
        rows.append({"kind": KIND_CONSENSUS, "name": KIND_CONSENSUS, "date": str(record["consensus_date"]),
                     "revenue_trillion": float(record["consensus_revenue_krw"]) / KRW_PER_TRILLION})
    if reports_view is not None:
        reports = _rows_between(reports_view["table"], "published_date", window["start"], window["end"])
        for record in reports.to_dict("records"):
            rows.append({"kind": KIND_BROKER, "name": str(record["broker"]), "date": str(record["published_date"]),
                         "revenue_trillion": float(record["report_revenue_krw"]) / KRW_PER_TRILLION})
    if rows and isinstance(forecast_result, dict) and forecast_result.get("status") == forecaster.FORECAST_STATUS_OK:
        estimate = forecast_result["forecast"]["estimate_krw"] / KRW_PER_TRILLION
        name = f"{KIND_ALT} ({POSTHOC_NOTE})" if window["posthoc"] else KIND_ALT
        for when in (window["start"], window["end"]):
            rows.append({"kind": KIND_ALT, "name": name, "date": when, "revenue_trillion": float(estimate)})
    table = pd.DataFrame(rows, columns=columns)
    return table.sort_values(["date", "kind"], kind="stable").reset_index(drop=True)


def _safe_shift_date(iso_date: str, days: int) -> str:
    """'YYYY-MM-DD' 날짜를 days일 이동한다. 형식이 틀리면 원래 문자열을 돌려준다."""
    try:
        return _shift_date(iso_date, days)
    except ValueError:
        return iso_date


def timeline_chart_meta(timeline: pd.DataFrame, window: dict) -> dict:
    """추이 그래프를 그리는 데 필요한 기간, X축 범위, 증권사 수, 주요 증권사 라벨을 계산한다.

    app.py가 DataFrame을 직접 다루지 않고 이 함수 결과를 그대로 그릴 수 있게 한다.

    Returns:
        dict 6키:
            start, end (str): 제목에 쓰는 실제 자료 기간 (알트 가로선 제외).
            x_start, x_end (str): X축 범위 (자료 마지막 날 + 1일, 하루뿐이면 시작 하루 전부터).
            broker_count (int): 기간 안 증권사 점 수.
            major_brokers (list[dict]): 매출 예상 최고, 최저 증권사
                (name, date, revenue_trillion, label; 1곳뿐이면 1개).
        0행 표이면 window의 start, end로 채우고 broker_count 0, major_brokers [].
        window에도 날짜가 없으면 네 날짜 키 모두 "". 예외 없음.
    """
    win = window if isinstance(window, dict) else {}
    has_table = (
        isinstance(timeline, pd.DataFrame)
        and len(timeline) > 0
        and {"kind", "name", "date", "revenue_trillion"} <= set(timeline.columns)
    )

    data_dates: list[str] = []
    brokers: list[dict] = []
    if has_table:
        for kind, name, when, revenue in zip(
            timeline["kind"], timeline["name"], timeline["date"], timeline["revenue_trillion"]
        ):
            date_str = str(when).strip() if when is not None and not pd.isna(when) else ""
            if kind != KIND_ALT and date_str:
                data_dates.append(date_str)
            if kind == KIND_BROKER:
                rev = _finite_float(revenue)
                if rev is not None and date_str:
                    broker_name = str(name)
                    brokers.append({
                        "name": broker_name,
                        "date": date_str,
                        "revenue_trillion": rev,
                        "label": f"{broker_name} ({rev:.1f}조)",
                    })

    raw_start = win.get("start") or (min(data_dates) if data_dates else None)
    raw_end = (
        max(data_dates)
        if data_dates
        else (win.get("end") if not has_table else (win.get("last_data_date") or win.get("end")))
    )
    if not raw_start or not raw_end:
        fallback = str(win.get("start") or win.get("end") or "")
        start = end = x_start = x_end = fallback
    else:
        start = str(raw_start)
        end = str(raw_end)
        if end < start:
            start = min(data_dates) if data_dates else end
        x_start = _safe_shift_date(start, -1) if start == end else start
        x_end = _safe_shift_date(end, 1)

    major_brokers: list[dict] = []
    if brokers:
        highest = max(brokers, key=lambda item: item["revenue_trillion"])
        lowest = min(brokers, key=lambda item: item["revenue_trillion"])
        if highest is lowest or (highest["name"] == lowest["name"] and highest["date"] == lowest["date"]):
            major_brokers = [highest]
        else:
            major_brokers = [highest, lowest]

    return {
        "start": start,
        "end": end,
        "x_start": x_start,
        "x_end": x_end,
        "broker_count": len(brokers),
        "major_brokers": major_brokers,
    }


TIMEPOINT_ORDER = {"t1": 1, "t2": 2, "t3": 3}


def timepoint_by_date(quarter: str, as_of: str) -> str | None:
    """예측 실행일이 검증 기준의 어느 평가 시점을 지났는지 날짜로 정한다.

    t1 = 분기 둘째 달 16일, t2 = 셋째 달 16일, t3 = 분기 다음 달 16일 (수출 통계가 15일 무렵 나오는 것에 맞춤).

    Returns:
        "t1", "t2", "t3" 또는 None (t1 전이거나 형식이 틀린 입력).
    """
    try:
        _validate_quarter(quarter)
        day = date.fromisoformat(str(as_of)).isoformat()
    except ValueError:
        return None
    months = _quarter_months(quarter)
    if day >= t3_date(quarter):
        return "t3"
    if day >= f"{months[2]}-{T3_DAY:02d}":
        return "t2"
    if day >= f"{months[1]}-{T3_DAY:02d}":
        return "t1"
    return None


def _timepoint_note(by_months: str | None, by_date: str | None, months_available: object) -> str | None:
    """반영 개월 수로 정한 시점이 날짜로 정한 시점보다 이르면 수출 자료 갱신을 안내하는 문장. 맞으면 None."""
    if by_date is None or TIMEPOINT_ORDER.get(by_months or "", 0) >= TIMEPOINT_ORDER[by_date]:
        return None
    expected_months = TIMEPOINT_ORDER[by_date]
    months = months_available if isinstance(months_available, int) and not isinstance(months_available, bool) else 0
    return f"예측 실행일 기준으로는 수출 {expected_months}개월 반영 시점인데 {months}개월만 반영됨 → 수출 CSV 갱신 확인"


def trillion_text(value: object) -> str:
    """원 단위 금액을 "104.6조 원"으로 표시한다 (화면 표시용). 값이 없으면 "-"."""
    return _krw_text(value)


def t3_date(quarter: str) -> str:
    """검증 기준의 평가 시점 t3(분기 종료 다음 달 16일)를 "YYYY-MM-DD"로 돌려준다. 예: 2025Q4 -> 2026-01-16."""
    _validate_quarter(quarter)
    year, number = int(quarter[:4]), int(quarter[5])
    month = number * 3 + 1
    if month > 12:
        year, month = year + 1, 1
    return date(year, month, T3_DAY).isoformat()


def _actual_record(actuals: pd.DataFrame | None, quarter: object) -> dict | None:
    """actuals 표에서 분기 한 행을 {"quarter", "revenue_krw"}로 꺼낸다. 없으면 None."""
    if actuals is None or not isinstance(quarter, str):
        return None
    rows = actuals.loc[actuals["quarter"] == quarter]
    if len(rows) == 0:
        return None
    return {"quarter": quarter, "revenue_krw": float(rows["revenue_krw"].iloc[0])}


def _verdict_against(forecast: dict, consensus_krw: float | None) -> str:
    """compare_consensus로 판정만 꺼낸다 (컨센서스가 없으면 비교 불가)."""
    consensus = {"status": preprocess.CONSENSUS_STATUS_OK if consensus_krw is not None else preprocess.CONSENSUS_STATUS_NONE,
                 "consensus_revenue_krw": consensus_krw}
    return forecaster.compare_consensus(forecast, consensus)["verdict"]


def _track_row(
    quarter: str, t3: str, actual_krw: float | None, forecast: dict, consensus_krw: float | None,
    verdict: str, surprise: str | None, hit: bool | None,
) -> dict:
    """사후 검증 표 한 행 (조 원 단위)."""
    def trillion(value: object) -> float:
        return float("nan") if value is None else float(value) / KRW_PER_TRILLION

    return {
        "quarter": quarter,
        "t3_date": t3,
        "actual_trillion": trillion(actual_krw),
        "alt_trillion": trillion(forecast.get("estimate_krw")),
        "lower_trillion": trillion(forecast.get("lower_krw")),
        "upper_trillion": trillion(forecast.get("upper_krw")),
        "consensus_trillion": trillion(consensus_krw),
        "verdict": verdict,
        "surprise": surprise,
        "hit": hit,
    }


def _quarter_consensus_krw(consensus: pd.DataFrame | None, quarter: str, cutoff: str) -> float | None:
    """consensus 표에서 분기의 cutoff 이전(같은 날 포함) 최신 컨센서스(원)를 찾는다. 없으면 None."""
    if consensus is None:
        return None
    rows = consensus.loc[(consensus["quarter"] == quarter) & (consensus["consensus_date"] <= cutoff)]
    if len(rows) == 0:
        return None
    return float(rows.sort_values("consensus_date", kind="stable")["consensus_revenue_krw"].iloc[-1])


def _shift_date(text: str, days: int) -> str:
    """"YYYY-MM-DD"에서 days일 이동한 날짜 문자열."""
    return date.fromordinal(date.fromisoformat(text).toordinal() + days).isoformat()


def _announced_date(actuals: pd.DataFrame | None, quarter: object) -> str | None:
    """actuals 표에서 분기의 실적 발표일("YYYY-MM-DD")을 꺼낸다. 없으면 None."""
    if actuals is None or not isinstance(quarter, str) or "announced_date" not in actuals.columns:
        return None
    rows = actuals.loc[actuals["quarter"] == quarter, "announced_date"]
    if len(rows) == 0:
        return None
    text = str(rows.iloc[0]).strip()
    return text if data_loader.DATE_PATTERN.fullmatch(text) else None


def _rows_between(table: pd.DataFrame | None, column: str, start: str, end: str) -> pd.DataFrame:
    """table에서 column(날짜 문자열)이 start~end(양 끝 포함)인 행만 남긴 새 표 (column 오름차순, 행 번호 0부터)."""
    if table is None:
        return pd.DataFrame(columns=[column])
    if len(table) == 0:
        return table.iloc[0:0].copy()
    dates = table[column].astype(str)
    picked = table.loc[(dates >= start) & (dates <= end)]
    return picked.sort_values(column, kind="stable").reset_index(drop=True)


def _range_text(lower: object, upper: object) -> str:
    """하한~상한을 조 원으로 표시한다.

    Returns:
        "99.2~142.3조 원" 또는 둘 중 하나라도 없으면 "-".
    """
    values = []
    for value in (lower, upper):
        number = _finite_float(value)
        if number is None:
            return "-"
        values.append(number / KRW_PER_TRILLION)
    return f"{values[0]:.1f}~{values[1]:.1f}조 원"


# =============================================================================
# 리포트 종합 (F구역): 팀원이 리포트를 AI로 정리하고 원문과 대조해 올린 data/reports.csv를 읽기만 한다
# =============================================================================
REPORT_CHECKED = "팀 확인"
REPORT_UNCHECKED = "확인 전"


def run_reports(
    target_quarter: str, as_of: str, data_dir: Path = DEFAULT_DATA_DIR, forecast_result: dict | None = None
) -> dict:
    """[리포트 종합] data/reports.csv에서 대상 분기의 증권사별 최신 추정을 골라 건수, 평균, 최저~최고로 요약한다.

    분기는 고정하지 않는다: reports.csv에 그 분기 행이 있으면 어느 분기든 같은 흐름으로 처리한다.
    forecast_result(run_forecast 결과)를 주면
      - 대상 분기 실적이 이미 발표됐을 때(actuals) 발표 전날까지 발간된 리포트만 쓴다 (발표 뒤 리포트는 추정이 아님).
      - 알트가 쓴 '매출 ÷ 분기 수출' 환산 계수로 평균 추정을 '그 매출에 필요한 분기 수출(억 달러)'로 바꿔 export에 담는다.

    Returns:
        dict
            quarter, as_of (str), cutoff (str: 실제로 쓴 발간일 상한), announced_date (str|None: 대상 분기 실적 발표일)
            summary (dict: summarize_reports 결과), table (DataFrame: select_reports 결과)
            facts (dict[str, str] 5개: quarter, count, mean, range, latest_date. 없으면 count "0건", 나머지 "-")
            export (dict: export_conversion 결과에 mean_export_usd를 채움)
            unchecked (int: table 중 checked_by가 "확인필요"인 행 수)
            excluded_after_announcement (int: 실적 발표 뒤 발간이라 뺀 그 분기 리포트 행 수)

    Raises:
        FileNotFoundError: data/reports.csv가 없을 때.
        ValueError: load_reports 메시지 그대로.
    """
    reports = data_loader.load_reports(str(_paths(data_dir)["reports"]))
    view = _select_report_view(reports, target_quarter, as_of, forecast_result)
    export = export_conversion(forecast_result)
    if export["available"] and view["summary"]["mean_krw"] is not None:
        export["mean_export_usd"] = float(view["summary"]["mean_krw"] / export["krw_per_export_usd"])
    view["export"] = export
    return view


def export_conversion(forecast_result: dict | None) -> dict:
    """알트 추정에 쓴 '분기 수출 1달러당 매출(원)'을 구한다. 매출 추정을 수출 기준으로 바꿔 비교할 때 쓴다.

    계수 = 알트 예상 매출 ÷ 알트 분기 수출 추정 (= 적용 비율 x 대상 분기 평균 환율).
    분기 수출 추정은 estimate_revenue와 같이 반영된 달의 합계 x 3 / 반영 개월 수다.

    Returns:
        dict: available(bool), alt_quarter_export_usd(float|None), krw_per_export_usd(float|None),
        months_available(int), mean_export_usd(None, run_reports가 채움). 예측이 없거나 ok가 아니면 available False.
    """
    empty = {
        "available": False, "alt_quarter_export_usd": None, "krw_per_export_usd": None,
        "months_available": 0, "mean_export_usd": None,
    }
    if not isinstance(forecast_result, dict) or forecast_result.get("status") != forecaster.FORECAST_STATUS_OK:
        return empty
    forecast = forecast_result.get("forecast") or {}
    quarterly = forecast_result.get("quarterly")
    estimate = _finite_float(forecast.get("estimate_krw"))
    months = forecast.get("months_available")
    if (
        quarterly is None
        or estimate is None
        or estimate <= 0
        or pd.api.types.is_bool(months)
        or not isinstance(months, int)
        or months <= 0
    ):
        return empty
    row = quarterly.loc[quarterly["quarter"] == forecast.get("quarter")]
    raw_export = _finite_float(row["export_usd"].iloc[0]) if len(row) > 0 else None
    if raw_export is None or raw_export <= 0:
        return empty
    quarter_export = raw_export * forecaster.MONTHS_PER_QUARTER / months
    krw_per_export = _finite_float(estimate / quarter_export)
    if krw_per_export is None or krw_per_export <= 0:
        return empty
    return {
        "available": True,
        "alt_quarter_export_usd": quarter_export,
        "krw_per_export_usd": krw_per_export,
        "months_available": months,
        "mean_export_usd": None,
    }


def reports_checks(reports_view: dict, consensus_view: dict | None, forecast_result: dict | None) -> list[list[str]]:
    """선택된 리포트마다 확인할 점(forecaster.check_report_estimates)을 구한다 (화면 '점검' 열).

    직전 분기 실적은 forecast_result["actuals"], 발간일 컨센서스는 consensus_view["history"]의 발간일 이전 최신 값.
    둘 중 없는 것은 그 비교만 건너뛴다. 경고일 뿐 집계와 판정은 바꾸지 않는다.

    Returns:
        reports_view["table"] 행 순서의 목록. 원소는 확인할 점 문자열 목록 (없으면 빈 목록).
    """
    table = reports_view["table"]
    actuals = forecast_result.get("actuals") if isinstance(forecast_result, dict) else None
    quarter = reports_view.get("quarter")
    previous = _actual_record(actuals, _previous_quarter(quarter)) if isinstance(quarter, str) else None
    history = consensus_view.get("history") if isinstance(consensus_view, dict) else None
    matched = None
    if history is not None:
        matched = [_consensus_as_of(history, str(when)) for when in table["published_date"]]
    return forecaster.check_report_estimates(
        list(table["report_revenue_krw"]), previous["revenue_krw"] if previous else None, matched
    )


def reports_display_table(
    table: pd.DataFrame,
    krw_per_export_usd: float | None = None,
    consensus_history: pd.DataFrame | None = None,
    checks: list[list[str]] | None = None,
) -> pd.DataFrame:
    """선택된 리포트 표를 화면용 문자열 표로 바꾼다 (원문은 URL 문자열 그대로, 화면이 링크로 보여 준다).

    Args:
        table: select_reports 결과.
        krw_per_export_usd: export_conversion의 계수. 주면 '필요한 수출(억 달러)' 열을 더한다.
        consensus_history: run_consensus 결과의 history. 주면 '발간일 증권가 예상(조 원)', '증권가 예상 대비' 열을 더한다
            (리포트 발간일 이전 최신 증권가 예상 평균과 비교: 같은 시점끼리 비교).
        checks: reports_checks 결과. 확인할 점이 하나라도 있으면 REPORTS_NOTE_COLUMN('유의 사항') 열을 더한다.

    Returns:
        열이 증권사, 발간일, 매출 예상(조 원), [발간일 증권가 예상(조 원), 증권가 예상 대비],
        [필요한 수출(억 달러)], [유의 사항], 핵심 포인트, 원문, [확인]인 새 DataFrame.
        REPORTS_CHECKED_COLUMN('확인')은 원문 대조 전 행(checked_by "확인필요")이 있을 때만 더한다.
    """
    columns = {
        "증권사": table["broker"].astype(str),
        "발간일": table["published_date"].astype(str),
        "매출 예상(조 원)": table["report_revenue_krw"].map(lambda value: _number_text(value / KRW_PER_TRILLION, 1)),
    }
    if consensus_history is not None:
        matched = [
            _consensus_as_of(consensus_history, when) for when in table["published_date"].astype(str)
        ]
        columns["발간일 증권가 예상(조 원)"] = [
            _number_text(value / KRW_PER_TRILLION, 1) if value is not None else "-" for value in matched
        ]
        columns["증권가 예상 대비"] = [
            _pct_text((revenue / value - 1) * 100) if value else "-"
            for revenue, value in zip(table["report_revenue_krw"], matched)
        ]
    factor = _finite_float(krw_per_export_usd)
    if factor is not None and factor > 0:
        columns["필요한 수출(억 달러)"] = table["report_revenue_krw"].map(
            lambda value: _number_text(value / factor / USD_PER_100M, 1)
        )
    if checks is not None and len(checks) == len(table) and any(checks):
        columns[REPORTS_NOTE_COLUMN] = [", ".join(items) if items else "-" for items in checks]
    columns["핵심 포인트"] = table["key_point"].astype(str)
    columns["원문"] = table["source_url"].astype(str)
    pending = table["checked_by"].astype(str) == data_loader.CHECK_PENDING
    if pending.any():  # 원문 대조 전 행이 있을 때만 '확인' 열을 더한다
        columns[REPORTS_CHECKED_COLUMN] = pending.map({True: REPORT_UNCHECKED, False: REPORT_CHECKED})
    return pd.DataFrame(columns)


def revenue_comparison_table(
    reports_view: dict | None, consensus_view: dict | None, forecast_result: dict | None
) -> pd.DataFrame:
    """증권사 추정, 컨센서스, 알트 추정을 한 표로 모은다 (화면 비교 차트용, 계산과 저장에 쓰지 않는다).

    Returns:
        열이 kind(KIND_BROKER, KIND_CONSENSUS, KIND_ALT), name, revenue_trillion(float),
        export_100m_usd(float, 없으면 NaN), date(str)인 새 DataFrame. 매출 오름차순.
    """
    export = export_conversion(forecast_result)
    factor = export["krw_per_export_usd"]
    rows: list[dict] = []

    def add(kind: str, name: str, revenue: object, when: str) -> None:
        number = _finite_float(revenue)
        if number is None:
            return
        rows.append(
            {
                "kind": kind,
                "name": name,
                "revenue_trillion": number / KRW_PER_TRILLION,
                "export_100m_usd": number / factor / USD_PER_100M if factor else float("nan"),
                "date": when,
            }
        )

    if reports_view is not None:
        for record in reports_view["table"].to_dict("records"):
            add(KIND_BROKER, str(record["broker"]), record["report_revenue_krw"], str(record["published_date"]))
    if consensus_view is not None and consensus_view["consensus"]["status"] == "ok":
        consensus = consensus_view["consensus"]
        add(KIND_CONSENSUS, KIND_CONSENSUS, consensus["consensus_revenue_krw"], consensus["consensus_date"])
    if isinstance(forecast_result, dict) and forecast_result.get("status") == forecaster.FORECAST_STATUS_OK:
        add(KIND_ALT, KIND_ALT, forecast_result["forecast"]["estimate_krw"], forecast_result.get("as_of", ""))
    table = pd.DataFrame(rows, columns=["kind", "name", "revenue_trillion", "export_100m_usd", "date"])
    return table.sort_values("revenue_trillion", kind="stable").reset_index(drop=True)


def reports_highlights(reports_view: dict, consensus_view: dict | None, forecast_result: dict | None) -> list[str]:
    """리포트 비교의 핵심을 개조식 항목으로 정리한다 (화면 표시용 문자열, 숫자는 표시 도우미로만 만든다).

    순서: 증권사 요약, 증권사 간 차이, 발간일 컨센서스 대비, 리포트 평균 vs 컨센서스, 알트 vs 리포트,
    [실적 발표된 분기: 리포트 평균 오차], [숫자 점검이 필요한 리포트], [원문 대조 전 리포트 수].
    자료가 없는 항목은 건너뛴다.

    Returns:
        항목 문자열 목록 (최대 8개). 리포트가 없으면 빈 목록.
    """
    table, summary = reports_view["table"], reports_view["summary"]
    if summary["status"] != "ok":
        return []
    records = table.to_dict("records")
    high = max(records, key=lambda record: record["report_revenue_krw"])
    low = min(records, key=lambda record: record["report_revenue_krw"])
    items = [
        f"증권사 {summary['count']}곳 평균 {_krw_text(summary['mean_krw'])}, "
        f"최고 {high['broker']} {_krw_text(high['report_revenue_krw'])}, 최저 {low['broker']} {_krw_text(low['report_revenue_krw'])}"
    ]
    spread = (summary["max_krw"] - summary["min_krw"]) / summary["mean_krw"] * 100
    items.append(f"증권사 예상치 차이(최고-최저): 평균의 {spread:.1f}%")
    if consensus_view is not None and len(consensus_view["history"]) > 0:
        matched = [
            (record["report_revenue_krw"], _consensus_as_of(consensus_view["history"], record["published_date"]))
            for record in records
        ]
        compared = [(revenue, value) for revenue, value in matched if value]
        if compared:
            above = sum(1 for revenue, value in compared if revenue > value)
            mean_gap = sum((revenue / value - 1) * 100 for revenue, value in compared) / len(compared)
            trend = (
                f"{KIND_CONSENSUS}보다 높은 쪽"
                if mean_gap > 0
                else f"{KIND_CONSENSUS}보다 낮은 쪽"
                if mean_gap < 0
                else f"{KIND_CONSENSUS}과 같은 수준"
            )
            items.append(
                f"발간일 {KIND_CONSENSUS} 대비: {len(compared)}건 중 {above}건 상회, 평균 {_pct_text(mean_gap)} "
                f"→ 증권사 최신 예상이 {trend}"
            )
    if consensus_view is not None and consensus_view["consensus"]["status"] == "ok":
        consensus = consensus_view["consensus"]
        gap = (summary["mean_krw"] / consensus["consensus_revenue_krw"] - 1) * 100
        direction = "높음" if gap > 0 else "낮음" if gap < 0 else "같음"
        note = (
            f" ({KIND_CONSENSUS} 기준일이 최신 리포트보다 이전)"
            if consensus["consensus_date"] < summary["latest_date"] else ""
        )
        items.append(
            f"리포트 평균 vs {KIND_CONSENSUS}({consensus['consensus_date']}, {_krw_text(consensus['consensus_revenue_krw'])}): "
            f"{_pct_text(gap)} → 리포트가 {direction}{note}"
        )
    if isinstance(forecast_result, dict) and forecast_result.get("status") == forecaster.FORECAST_STATUS_OK:
        estimate = forecast_result["forecast"]["estimate_krw"]
        gap = (estimate / summary["mean_krw"] - 1) * 100
        if estimate < summary["min_krw"]:
            position = f"가장 낮은 리포트({_krw_text(summary['min_krw'])})보다 낮음"
        elif estimate > summary["max_krw"]:
            position = f"가장 높은 리포트({_krw_text(summary['max_krw'])})보다 높음"
        else:
            position = "리포트 범위 안"
        items.append(
            f"{KIND_ALT} {_krw_text(estimate)}, 리포트 평균 대비 {_pct_text(gap)}, {position}"
        )
    actual = _actual_record(
        forecast_result.get("actuals") if isinstance(forecast_result, dict) else None, reports_view.get("quarter")
    )
    if actual is not None:
        error = (summary["mean_krw"] / actual["revenue_krw"] - 1) * 100
        items.append(
            f"실적 {_krw_text(actual['revenue_krw'])} 대비 리포트 평균 오차 {_pct_text(error)} "
            f"(실적 발표 전날 {reports_view.get('cutoff', '-')}까지 발간된 리포트 기준)"
        )
    flagged = [
        str(record["broker"])
        for record, found in zip(records, reports_checks(reports_view, consensus_view, forecast_result))
        if found
    ]
    if flagged:
        items.append(
            f"다른 증권사와 차이가 큰 예상 {len(flagged)}건: {', '.join(flagged)} (표의 '{REPORTS_NOTE_COLUMN}' 열 참고)"
        )
    unchecked = reports_view.get("unchecked", 0)
    if unchecked:
        items.append(f"추가 확인 예정 리포트 {unchecked}건 포함 (원문 최종 확인 진행 중)")
    return items


def check_reports(data_dir: Path = DEFAULT_DATA_DIR, today: date | None = None) -> dict:
    """data/reports.csv를 커밋 전에 검사한다 (python backend.py --check-reports).

    1) load_reports 형식 검사. 실패하면 ok False, error에 메시지 (앱도 같은 이유로 리포트 구역을 못 그림).
    2) 분기마다 앱과 같은 규칙으로 증권사별 최신 리포트를 고르고 확인할 점(reports_checks와 같은 기준)을 모은다.
       직전 분기 실적은 actuals.csv, 발간일 컨센서스는 consensus.csv. 파일이 없거나 잘못되면 그 비교만 건너뛴다.
    3) 파일 전체의 확인할 점: 오늘보다 뒤 발간일, 띄어쓰기나 대소문자만 다른 증권사 이름, 실적 발표 뒤 발간 행.

    Returns:
        dict: ok(bool), error(str|None), rows(int), unchecked(int: checked_by "확인필요" 행 수),
        quarters(list[dict]: quarter, reports(int: 집계에 쓰는 증권사 수), mean, range, latest_date, cutoff,
        warnings(list[str])), warnings(list[str]: 파일 전체 확인할 점, 읽지 못한 참고 파일 포함).
    """
    today_text = (today or date.today()).isoformat()
    result = {"ok": False, "error": None, "rows": 0, "unchecked": 0, "quarters": [], "warnings": []}
    try:
        reports = data_loader.load_reports(str(_paths(data_dir)["reports"]))
    except FileNotFoundError:
        result["error"] = "reports.csv 없음 (data 폴더에 열 이름 줄만 있는 파일이라도 둬야 함)"
        return result
    except ValueError as exc:
        result["error"] = str(exc)
        return result
    result.update(ok=True, rows=int(len(reports)))
    result["unchecked"] = int((reports["checked_by"] == data_loader.CHECK_PENDING).sum())
    try:
        actuals = data_loader.load_actuals(str(_paths(data_dir)["actuals"]))
    except (FileNotFoundError, ValueError) as exc:
        actuals = None
        result["warnings"].append(f"actuals.csv를 읽지 못해 직전 분기 실적 비교와 발표일 기준을 건너뜀 ({exc})")
    try:
        consensus = _read_consensus(data_dir)
    except (FileNotFoundError, ValueError) as exc:
        consensus = None
        result["warnings"].append(f"consensus.csv를 읽지 못해 발간일 컨센서스 비교를 건너뜀 ({exc})")

    future = reports.loc[reports["published_date"] > today_text]
    for record in future.to_dict("records"):
        result["warnings"].append(f"{record['quarter']} {record['broker']} 발간일 {record['published_date']}이 오늘 뒤")
    names: dict[str, set[str]] = {}
    for broker in reports["broker"]:
        names.setdefault("".join(str(broker).split()).casefold(), set()).add(str(broker))
    for variants in names.values():
        if len(variants) > 1:
            listed = ", ".join(sorted(variants))
            result["warnings"].append(f"증권사 이름 표기가 다름: {listed} → 하나로 통일 (증권사별 최신 1건이 나뉘어 집계됨)")

    for quarter in sorted(reports["quarter"].unique()):
        forecast_like = {"actuals": actuals} if actuals is not None else None
        view_reports = _select_report_view(reports, quarter, today_text, forecast_like)
        history = consensus.loc[consensus["quarter"] == quarter] if consensus is not None else None
        view_consensus = {"history": history} if history is not None else None
        warnings: list[str] = []
        if view_reports["excluded_after_announcement"]:
            warnings.append(
                f"실적 발표({view_reports['announced_date']}) 뒤 발간 {view_reports['excluded_after_announcement']}건은 "
                "집계에서 빠짐 (추정이 아닌 실적 해설)"
            )
        checks = reports_checks(view_reports, view_consensus, forecast_like)
        for record, items in zip(view_reports["table"].to_dict("records"), checks):
            if items:
                warnings.append(f"{record['broker']} {record['published_date']}: {', '.join(items)}")
        result["quarters"].append({
            "quarter": quarter,
            "reports": view_reports["summary"]["count"],
            "mean": view_reports["facts"]["mean"],
            "range": view_reports["facts"]["range"],
            "latest_date": view_reports["facts"]["latest_date"],
            "cutoff": view_reports["cutoff"],
            "warnings": warnings,
        })
    return result


def _select_report_view(
    reports: pd.DataFrame, target_quarter: str, as_of: str, forecast_result: dict | None = None
) -> dict:
    """읽은 reports 표에서 대상 분기 리포트를 고르고 요약한다 (run_reports, check_reports 공용).

    실적이 발표된 분기(actuals에 announced_date)는 발간일 상한을 '발표 전날'로 낮춘다.

    Returns:
        run_reports와 같은 키의 dict (export는 계산 전이라 available False).
    """
    actuals = forecast_result.get("actuals") if isinstance(forecast_result, dict) else None
    announced = _announced_date(actuals, target_quarter)
    cutoff, excluded = str(as_of), 0
    if announced is not None and _shift_date(announced, -1) < cutoff:
        cutoff = _shift_date(announced, -1)
        same = reports.loc[reports["quarter"] == target_quarter, "published_date"]
        excluded = int(((same > cutoff) & (same <= str(as_of))).sum())
    table = preprocess.select_reports(reports, target_quarter, cutoff)
    summary = preprocess.summarize_reports(table)
    return {
        "quarter": target_quarter,
        "as_of": as_of,
        "cutoff": cutoff,
        "announced_date": announced,
        "summary": summary,
        "facts": {
            "quarter": target_quarter,
            "count": f"{summary['count']}건",
            "mean": _krw_text(summary["mean_krw"]),
            "range": _range_text(summary["min_krw"], summary["max_krw"]),
            "latest_date": summary["latest_date"] or "-",
        },
        "table": table,
        "export": export_conversion(None),
        "unchecked": int((table["checked_by"].astype(str) == data_loader.CHECK_PENDING).sum()),
        "excluded_after_announcement": excluded,
    }


def export_text(value_usd: object) -> str:
    """달러 금액을 억 달러로 표시한다 (화면 표시용).

    Returns:
        "1,234.5억 달러" 또는 값이 없으면 "-".
    """
    number = _finite_float(value_usd)
    if number is None:
        return "-"
    return f"{number / USD_PER_100M:,.1f}억 달러"


def _consensus_as_of(history: pd.DataFrame, when: str) -> float | None:
    """컨센서스 기록에서 when 이전(같은 날 포함) 최신 컨센서스 금액을 찾는다.

    Returns:
        원 단위 float. 그 전 기록이 없으면 None.
    """
    rows = history.loc[history["consensus_date"].astype(str) <= str(when)]
    if len(rows) == 0:
        return None
    return float(rows.sort_values("consensus_date", kind="stable")["consensus_revenue_krw"].iloc[-1])


# =============================================================================
# 내부 도우미: 파일
# =============================================================================
def _paths(data_dir: Path) -> dict[str, Path]:
    """data 폴더 안의 고정 경로를 모은다.

    Returns:
        {"exports", "fx", "actuals", "forecasts", "transcripts", "raw_exports", "consensus", "reports"} -> Path.
    """
    data_dir = Path(data_dir)
    return {
        "exports": data_dir / "exports.csv",
        "fx": data_dir / "fx.csv",
        "actuals": data_dir / "actuals.csv",
        "forecasts": data_dir / "forecasts.csv",
        "transcripts": data_dir / "transcripts",
        "raw_exports": data_dir / "raw_exports_last.csv",
        "consensus": data_dir / "consensus.csv",
        "reports": data_dir / "reports.csv",
    }


# consensus.csv(약 4,800행)는 검증에 0.4초쯤 걸린다. 화면을 다시 그릴 때마다 run_consensus와 quarter_track_table이
# 각각 다시 검증하지 않도록, 파일 내용이 같으면 한 번 읽은 표의 복사본을 돌려준다 (내용 해시로 비교, 약 1ms)
_CONSENSUS_CACHE: dict[str, tuple[str, pd.DataFrame]] = {}


def _read_consensus(data_dir: Path) -> pd.DataFrame:
    """data/consensus.csv를 data_loader.load_consensus로 읽는다. 내용이 그대로면 저장해 둔 표의 복사본을 돌려준다.

    Returns:
        load_consensus와 같은 표 (호출마다 새 복사본이라 고쳐도 다른 호출에 영향 없음).

    Raises:
        FileNotFoundError, ValueError: load_consensus와 같다 (실패한 결과는 저장하지 않는다).
    """
    path = _paths(data_dir)["consensus"]
    digest = hashlib.blake2b(path.read_bytes(), digest_size=16).hexdigest()  # 파일이 없으면 FileNotFoundError
    key = str(path.resolve())
    cached = _CONSENSUS_CACHE.get(key)
    if cached is None or cached[0] != digest:
        cached = (digest, data_loader.load_consensus(str(path)))
        _CONSENSUS_CACHE[key] = cached
    return cached[1].copy()


def _read_table(
    path: Path, columns: tuple[str, ...], float_columns: tuple[str, ...] = (), int_columns: tuple[str, ...] = ()
) -> pd.DataFrame:
    """저장된 CSV를 읽는다. 문자열 키 열은 문자열로 읽는다.

    Returns:
        DataFrame. 파일이 없으면 columns 열의 0행 표(float_columns는 float64, int_columns는 int64, 나머지 문자열).
    """
    empty = pd.DataFrame(
        {
            column: pd.Series(
                dtype="float64" if column in float_columns else "int64" if column in int_columns else str
            )
            for column in columns
        }
    )
    if not path.exists():
        return empty
    try:
        return pd.read_csv(path, dtype={column: str for column in STRING_COLUMNS}, encoding="utf-8-sig")
    except pd.errors.EmptyDataError:
        return empty


def _write_table(table: pd.DataFrame, path: Path) -> None:
    """표를 UTF-8, index 없이 저장한다. 폴더가 없으면 만든다.

    Returns:
        None.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(path, index=False, encoding="utf-8")


def _read_forecasts(path: Path) -> pd.DataFrame:
    """예측 이력(data/forecasts.csv)을 읽는다.

    Returns:
        forecasts 표. 없으면 0행 표.
    """
    return _read_table(path, FORECASTS_COLUMNS, FORECASTS_FLOAT_COLUMNS, ("months_available",))


def _save_forecast(path: Path, forecast: dict, as_of: str) -> pd.DataFrame:
    """forecast에 as_of를 붙인 1행을 예측 이력에 합쳐 저장한다 (키 quarter + as_of, 같은 날 다시 실행하면 덮어씀).

    Returns:
        저장한 전체 예측 이력 표.
    """
    new_row = pd.DataFrame([{**forecast, "as_of": as_of}], columns=list(FORECASTS_COLUMNS))
    # None이 든 dict로 만든 행은 숫자 열이 object가 되므로 float64로 맞춘다
    new_row = new_row.astype({column: "float64" for column in FORECASTS_FLOAT_COLUMNS})
    forecasts = preprocess.upsert_records(_read_forecasts(path), new_row, ["quarter", "as_of"])
    forecasts = forecasts.loc[:, list(FORECASTS_COLUMNS)]
    _write_table(forecasts, path)
    return forecasts


def _quarter_history(forecasts: pd.DataFrame, quarter: str) -> pd.DataFrame:
    """예측 이력에서 대상 분기 행만 고른다.

    Returns:
        as_of 오름차순 표.
    """
    history = forecasts.loc[forecasts["quarter"] == quarter]
    return history.sort_values("as_of", kind="stable").reset_index(drop=True)


def _read_transcript(path: Path) -> str:
    """컨콜 텍스트를 읽는다.

    Returns:
        파일 내용. 파일이 없으면 "".

    Raises:
        ValueError: "컨콜 파일 인코딩 오류: <파일 이름> ..." UTF-8로 읽을 수 없을 때.
    """
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"컨콜 파일 인코딩 오류: {path.name} (UTF-8로 저장해 주세요)") from None


# =============================================================================
# 내부 도우미: 분기, 월
# =============================================================================
def _validate_quarter(quarter: str) -> None:
    """대상 분기가 ASCII "YYYYQn"(n은 1~4)인지 검사한다.

    Returns:
        None.

    Raises:
        ValueError: "분기 형식 오류: <값>"
    """
    if (
        not isinstance(quarter, str)
        or len(quarter) != 6
        or not quarter.isascii()
        or not quarter[:4].isdigit()
        or quarter[4] != "Q"
        or quarter[5] not in "1234"
    ):
        raise ValueError(f"분기 형식 오류: {quarter}")


def _shift_ym(ym: str, months: int) -> str:
    """월에서 months개월 이동한 달을 구한다 (음수면 앞으로).

    Returns:
        "YYYY-MM".
    """
    year, month_offset = divmod(int(ym[:4]) * 12 + int(ym[5:7]) - 1 + months, 12)
    return f"{year:04d}-{month_offset + 1:02d}"


def _quarter_of(ym: str) -> str:
    """월이 속한 분기를 구한다 ("2026-11" -> "2026Q4").

    Returns:
        "YYYYQn".
    """
    return f"{ym[:4]}Q{(int(ym[5:7]) - 1) // 3 + 1}"


def _previous_quarter(quarter: str) -> str:
    """직전 분기를 구한다 (컨콜 파일 이름: 2026Q4 예측에는 2026Q3 실적발표의 전망을 쓴다).

    Returns:
        "YYYYQn".
    """
    year, number = int(quarter[:4]), int(quarter[5])
    return f"{year - 1}Q4" if number == 1 else f"{year}Q{number - 1}"


def _quarter_months(quarter: str) -> tuple[str, str, str]:
    """분기에 속한 세 달을 구한다 ("2026Q4" -> 2026-10, 2026-11, 2026-12).

    Returns:
        "YYYY-MM" 세 개.
    """
    first = (int(quarter[5]) - 1) * 3 + 1
    return tuple(f"{quarter[:4]}-{first + offset:02d}" for offset in range(3))


def _complete_months(exports: pd.DataFrame) -> list[str]:
    """두 지역 수출이 모두 있는 달을 고른다 (분기 집계, 이상치 판정과 같은 기준).

    Returns:
        "YYYY-MM" 오름차순 목록.
    """
    target = exports.loc[exports["region"].isin(preprocess.ALLOWED_REGIONS)]
    counts = target.groupby("ym")["region"].nunique()
    return sorted(counts.index[counts == len(preprocess.ALLOWED_REGIONS)])


def _latest_complete_ym(exports: pd.DataFrame, quarter: str) -> str | None:
    """대상 분기 안에서 두 지역 수출이 모두 있는 가장 최근 달을 고른다 (이상치 판정 대상 월).

    Returns:
        "YYYY-MM" 또는 None.
    """
    months = [ym for ym in _complete_months(exports) if ym in _quarter_months(quarter)]
    return months[-1] if months else None


# =============================================================================
# CLI
# =============================================================================
def _finite_float(value: object) -> float | None:
    """bool(numpy.bool_ 포함)이 아닌 유한 실수를 파이썬 float로 바꾼다.

    Returns:
        유한한 float 값. 숫자가 아니거나 bool, NaN, 무한대이면 None.
    """
    if pd.api.types.is_bool(value) or not isinstance(value, numbers.Real):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _number_text(value: object, digits: int) -> str:
    """숫자를 천 단위 쉼표와 소수 digits자리로 표시한다 (지수 표기 1.06e+10 대신 십진수).

    Returns:
        "1,450.98" 같은 문자열. 숫자가 아니거나 bool, NaN, 무한대이면 "-".
    """
    number = _finite_float(value)
    if number is None:
        return "-"
    return f"{number:,.{digits}f}"


def _print_table(table: pd.DataFrame) -> None:
    """표를 index 없이 출력한다. 한글 열 이름 폭을 맞추고, 행이 없으면 안내 문장을 출력한다.

    Returns:
        None.
    """
    if len(table) == 0:
        print("  (자료 없음)")
        return
    with pd.option_context("display.unicode.east_asian_width", True, "display.width", 200):
        print(table.to_string(index=False))


def _krw_text(value: object) -> str:
    """원 단위 금액을 조 원으로 표시한다.

    Returns:
        "26.1조 원" 또는 값이 없으면 "-".
    """
    number = _finite_float(value)
    if number is None:
        return "-"
    return f"{number / KRW_PER_TRILLION:.1f}조 원"


def _pct_text(value: object) -> str:
    """퍼센트 값을 부호와 함께 표시한다 (-0.0%는 +0.0%로 정규화).

    Returns:
        "+10.0%" 또는 값이 없으면 "-".
    """
    number = _finite_float(value)
    if number is None:
        return "-"
    text = f"{number:+.1f}%"
    return "+0.0%" if text == "-0.0%" else text


def _print_refresh(refresh: dict) -> None:
    """refresh_data 결과를 출력한다.

    Returns:
        None.
    """
    print("[데이터 갱신]")
    for label, key in (("수출", "exports"), ("환율", "fx")):
        added = refresh[f"{key}_added"]
        state = "실패" if added is None else f"{added:+d}행"
        print(f"  {label}: 요청 {refresh[f'{key}_period']}, {state}, 저장된 행 {len(refresh[key])}개")
    calls = refresh["api_calls"]
    print(f"  API 호출: 관세청 {calls['관세청']}회, ECOS {calls['ECOS']}회")
    for warning in refresh["warnings"]:
        print(f"  경고: {warning}")


def _print_check(check: dict) -> None:
    """check_api 결과를 출력한다.

    Returns:
        None.
    """
    print("[API 점검] 저장하지 않음")
    raw = check["customs_raw"]
    if raw is not None:
        print(f"  관세청 원자료: {len(raw)}행, 열 {list(raw.columns)}")
        print(raw.head(5).to_string(index=False))
    if check["customs_error"]:
        print(f"  관세청 실패: {check['customs_error']}")
    elif check["customs_clean"] is not None:
        print(f"  정제 결과 (이천시만 요청): {len(check['customs_clean'])}행")
        _print_table(exports_display_table(check["customs_clean"]))
    if check["fx_error"]:
        print(f"  ECOS 실패: {check['fx_error']}")
    elif check["fx"] is not None:
        last = check["fx"].tail(1).to_dict("records")
        print(f"  ECOS 환율: {len(check['fx'])}행, 마지막 {last[0] if last else '없음'}")
    calls = check["api_calls"]
    print(f"  API 호출: 관세청 {calls['관세청']}회, ECOS {calls['ECOS']}회")


def _print_report(result: dict) -> None:
    """run_forecast 결과를 출력한다.

    Returns:
        None.
    """
    forecast, facts = result["forecast"], result["facts"]
    print(f"\n==== {result['target_quarter']} 예측 (실행일 {result['as_of']}, status {result['status']}) ====")
    print("[분기 집계] 최근 5개 분기")
    _print_table(quarterly_display_table(result["quarterly"].tail(5)))
    if result["status"] != forecaster.FORECAST_STATUS_OK:
        print(f"\n[안내] {result['brief']}")
        print(f"[고지] {DISCLAIMER}")
        return

    print(
        f"\n[예상 매출] {_krw_text(forecast['estimate_krw'])} (범위 {facts['range']}), "
        f"직전 분기 대비 {facts['qoq']}"
    )
    print(f"[근거] 반영 수출 {facts['months']}, 적용 비율 {facts['ratio']}")
    anomaly = result["anomaly"]
    z_text = "-" if anomaly["z_score"] is None else f"{anomaly['z_score']:.2f}"
    print(f"[이상치] {anomaly['ym']}: {anomaly['reason']} (전년동월비 {facts['export_yoy']}, z {z_text})")
    guidance = result["guidance"]
    print(
        f"[가이던스] {result['transcript_file'] or '컨콜 파일 없음'}: status {guidance['status']}, "
        f"가격 {guidance['price_outlook']}, D램 출하 {_pct_text(guidance['dram_bit_growth_pct'])}, "
        f"낸드 출하 {_pct_text(guidance['nand_bit_growth_pct'])}"
    )
    consistency = result["consistency"]
    print(
        f"[일치 여부] {consistency['status']} "
        f"(예측 {consistency['forecast_direction'] or '없음'}, 가이던스 {consistency['guidance_direction'] or '없음'})"
    )
    print(f"[브리프] {result['brief']}")
    print("[예측 이력]")
    _print_table(history_display_table(result["history"]))
    print(f"[고지] {DISCLAIMER}")


def _print_reports_check(checked: dict) -> None:
    """check_reports 결과를 출력한다.

    Returns:
        None.
    """
    print("[리포트 파일 검사] data/reports.csv")
    if not checked["ok"]:
        print(f"  오류: {checked['error']}")
        print("  → 고친 뒤 다시 검사 (앱도 이 파일을 읽지 못해 리포트 구역에 같은 오류를 보여 줌)")
        return
    print(f"  형식 통과: {checked['rows']}행, 원문 대조 전(checked_by {data_loader.CHECK_PENDING}) {checked['unchecked']}행")
    for item in checked["quarters"]:
        print(
            f"  {item['quarter']}: 증권사 {item['reports']}곳 (발간일 {item['cutoff']}까지), 평균 {item['mean']}, "
            f"범위 {item['range']}, 최신 {item['latest_date']}"
        )
        for warning in item["warnings"]:
            print(f"    확인: {warning}")
    for warning in checked["warnings"]:
        print(f"  확인: {warning}")
    if not checked["warnings"] and not any(item["warnings"] for item in checked["quarters"]):
        print("  확인할 점 없음")


def main() -> None:
    """CLI 진입점: (선택) 데이터 갱신 -> 예측 실행 -> 결과 출력.

    RuntimeError(수집 실패)는 경고 후 저장된 데이터로 진행하고, ValueError와 FileNotFoundError는 메시지를 보여 주고 멈춘다.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="알트(ALT) 기업 매출 분석 종합 서비스 (첫 사례 SK하이닉스)")
    parser.add_argument("--quarter", help="대상 분기 YYYYQn (생략하면 자료가 있는 가장 최근 분기)")
    parser.add_argument("--no-refresh", action="store_true", help="API를 부르지 않고 저장된 자료로만 예측")
    parser.add_argument("--full-refresh", action="store_true", help="저장된 자료와 상관없이 처음부터 다시 수집")
    parser.add_argument("--start", metavar="YYYY-MM", help="수집 시작 달 (--full-refresh와 함께. 예: 2021-01)")
    parser.add_argument("--check-api", action="store_true", help="요청 2번으로 키와 응답 형식만 확인 (저장 안 함)")
    parser.add_argument(
        "--check-reports", action="store_true", help="data/reports.csv 검사 (커밋 전, 형식 오류면 종료 코드 1)"
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="data 폴더 경로")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="  [%(levelname)s] %(message)s")
    # 토큰 사용 리포트용: LLM 호출마다 model, input/output_tokens, stop_reason 한 줄을 보여 준다
    logging.getLogger(llm_module.__name__).setLevel(logging.INFO)

    if args.check_api:
        _print_check(check_api())
        return
    if args.check_reports:
        checked = check_reports(args.data_dir)
        _print_reports_check(checked)
        sys.exit(0 if checked["ok"] else 1)
    try:
        if not args.no_refresh:
            _print_refresh(refresh_data(args.data_dir, full=args.full_refresh, start_ym=args.start))
        target_quarter = args.quarter or default_target_quarter(args.data_dir)
        mode = "mock (USE_MOCK=true)" if llm_module.USE_MOCK else f"실제 API (USE_MOCK=false, {llm_module.CLAUDE_MODEL_NAME})"
        print(f"\n[LLM] {mode}")
        result = run_forecast(target_quarter, args.data_dir)
        _print_report(result)
        llm = result.get("llm") or {}
        if llm.get("llm_message"):  # LLM 호출이 실패해 문장 틀로 대체됐으면 원인을 한 줄로 알린다
            print(f"[LLM 안내] {llm['llm_message']} (상태: {llm['llm_status']})")
    except (ValueError, FileNotFoundError) as exc:
        print(f"\n[중단] {exc}")


if __name__ == "__main__":
    main()
