"""[모듈 3] 분석 (숫자 계산 전담).

    estimate_revenue  분기 수출 x 과거 매출/수출 비율(ratio_rule로 계산 방식 선택) -> 대상 분기 매출 범위
    detect_anomaly    최근 월 수출의 전년동월비 z-score -> 급증, 급감 판정
    compare_guidance  추정 방향과 컨콜 가이던스 방향 비교
    compare_consensus 알트 예상 범위와 매출 컨센서스 비교 (상회 전망, 부합, 하회 전망)
    compare_actual    알트 추정과 확정 실적 비교 (실적이 범위 안, 위, 아래인지와 오차)
    classify_surprise 확정 실적과 컨센서스 비교 (사후 검증용 실적 서프라이즈 구분)
    check_report_estimates 증권사 리포트 매출 추정의 확인할 점 (직전 분기 실적, 발간일 컨센서스, 증권사 중앙값 대비)

입력 표와 dict는 바꾸지 않고, 결과 dict는 호출마다 새로 만들며 값은 파이썬 기본 타입만 쓴다.
"""

import math

import pandas as pd

ALLOWED_REGIONS = ("이천시", "청주시")
MONTHS_PER_QUARTER = 3
RATIO_WINDOW = 4
# 기준 분기 비율로 대상 분기 비율을 정하는 규칙. 기본값은 auto(DEFAULT_RATIO_RULE), 근거는 backtest_ratio_rule.py와 README "비율 규칙" 참고
RATIO_RULE_AVG = "avg"      # 기준 분기 비율의 평균 (12주차까지의 방식)
RATIO_RULE_LAST = "last"    # 가장 최근 기준 분기의 비율
RATIO_RULE_DRIFT = "drift"  # 가장 최근 비율 x exp(기준 분기 사이 로그 비율 변화의 평균): 비율 추세를 한 분기 연장
RATIO_RULE_AUTO = "auto"    # 대상 분기 이전의 발표된 분기들로 위 3개 규칙을 채점해 오차가 가장 작은 규칙 사용
BASE_RATIO_RULES = (RATIO_RULE_AVG, RATIO_RULE_LAST, RATIO_RULE_DRIFT)  # 동점이면 앞쪽(보수적인 규칙)을 고른다
RATIO_RULES = BASE_RATIO_RULES + (RATIO_RULE_AUTO,)
DEFAULT_RATIO_RULE = RATIO_RULE_AUTO

# 예상 범위(하한~상한): 같은 규칙이 과거 분기에서 낸 오차로 잡는다 (자세한 근거는 README "예상 범위").
# BAND_COVERAGE는 검증 기준 4의 근거("이론 적중률 60%")와 같은 값으로, 백테스트 결과를 보기 전에 정했다.
BAND_COVERAGE = 0.6        # 과거 |실제/추정 - 1|의 60% 분위수를 반폭으로 쓴다
BAND_MIN_ERRORS = 3        # 채점된 과거 분기가 이보다 적으면 예전 방식(기준 비율 최소~최대)으로 범위를 잡는다
BAND_METHOD_PAST_ERROR = "past_error"
BAND_METHOD_RATIO_RANGE = "ratio_range"

FORECAST_STATUS_OK = "ok"
FORECAST_STATUS_NO_DATA = "no_data"
FORECAST_STATUS_INSUFFICIENT = "insufficient_history"

STD_EPSILON = 1e-9
YOY_LAG_MONTHS = 12
BASELINE_MONTHS = 12
REQUIRED_PAST_MONTHS = YOY_LAG_MONTHS + BASELINE_MONTHS
ANOMALY_REQUIRED_COLUMNS = ("ym", "region", "export_usd")
REASON_NORMAL = "정상"
REASON_SURGE = "급증"
REASON_DROP = "급감"
REASON_INSUFFICIENT = "데이터 부족"

DIRECTION_BAND_PCT = 2.0
INPUT_STATUS_OK = "ok"
DIRECTION_UP = "상승"
DIRECTION_FLAT = "보합"
DIRECTION_DOWN = "하락"
CONSISTENCY_MATCH = "일치"
CONSISTENCY_MISMATCH = "불일치"
CONSISTENCY_UNKNOWN = "판단불가"


# =============================================================================
# estimate_revenue
# =============================================================================
def estimate_revenue(
    quarterly_df: pd.DataFrame,
    actuals_df: pd.DataFrame,
    target_quarter: str,
    ratio_rule: str = DEFAULT_RATIO_RULE,
    exports_df: pd.DataFrame | None = None,
) -> dict:
    """대상 분기 매출을 과거 분기의 (매출/환율)/수출 비율로 추정한다.

    기준 분기는 대상 분기보다 앞서고, 실적이 있고, 3개월 자료가 모두 있고, 수출과 환율이 0보다 큰 분기 중
    가장 최근 RATIO_WINDOW개다. 분기 수출 추정 = 대상 분기 수출 x 3 / 반영 개월 수이고,
    중앙값 = 분기 수출 추정 x 적용 비율 x 대상 분기 평균 환율이고, 적용 비율은 ratio_rule로 정한다.
        avg   기준 분기 비율의 평균
        last  가장 최근 기준 분기의 비율
        drift 가장 최근 비율 x exp(기준 분기 사이 로그 비율 변화의 평균)
        auto  대상 분기보다 앞선 기준 분기 각각을 "그 앞 RATIO_WINDOW개 분기로 추정"해 보고,
              절대 오차 평균이 가장 작은 규칙(avg, last, drift 중)을 쓴다 (기본값).
              채점할 분기가 없으면 avg를 쓴다. 대상 분기와 그 뒤의 실적은 채점에도 쓰지 않는다.
    하한, 상한 (band_method="past_error", 기본):
        기준 분기 각각을 "그 앞 정보만으로" 같은 규칙(auto면 그 시점에 auto가 골랐을 규칙)으로 추정했을 때의
        |실제/추정 - 1|을 모으고, 그 BAND_COVERAGE 분위수 h로 중앙값 x (1 - h) ~ 중앙값 x (1 + h)를 쓴다.
        대상 분기 수출이 3개월 미만이면, 같은 과거 분기의 앞 몇 개월만으로 분기 수출을 채웠을 때의 오차도
        같이 반영한다 (exports_df가 있을 때). 그래서 범위는 중앙값을 가운데에 두고, 자료가 쌓일수록 좁아진다.
    채점된 과거 분기가 BAND_MIN_ERRORS개보다 적으면 (band_method="ratio_range") 예전 방식대로
        분기 수출 추정 x (기준 비율과 적용 비율 중 최솟값, 최댓값) x 대상 분기 평균 환율을 쓴다.
    예전 방식의 범위는 비교용으로 ratio_lower_krw, ratio_upper_krw에 항상 넣는다.
    대상 분기와 그 뒤의 실적은 읽지 않는다.

    Args:
        quarterly_df: aggregate_quarterly 결과.
        actuals_df: load_actuals 결과.
        target_quarter: 대상 분기 "YYYYQn".
        ratio_rule: RATIO_RULES 중 하나 (기본 DEFAULT_RATIO_RULE).
        exports_df: aggregate_quarterly에 넣은 월별 수출 표 (ym, region, export_usd). 대상 분기가 3개월 미만일 때
            "남은 달 채우기" 오차를 범위에 넣는 데만 쓴다. None이면 비율 오차만으로 범위를 잡는다.

    Returns:
        forecast dict
            quarter (str), estimate_krw, lower_krw, upper_krw (float | None, 원),
            qoq_change_pct (float | None, 직전 분기 실적 대비 %), ratio_used (float | None),
            months_available (int, 0~3), status ("ok", "no_data", "insufficient_history"),
            ratio_rule (str, 실제로 적용한 규칙. auto이면 고른 규칙 이름),
            band_method ("past_error" | "ratio_range" | None), band_half_width_pct (float | None, h x 100),
            band_error_count (int, 범위 계산에 쓴 과거 분기 수),
            ratio_lower_krw, ratio_upper_krw (float | None, 예전 방식 범위, 비교용).
        status가 "ok"가 아니면 숫자 키는 None이다.

    Raises:
        KeyError: 표에 필요한 열이 없을 때 (앞 단계 계약 위반이라 그대로 올린다).
        ValueError: ratio_rule이 RATIO_RULES에 없을 때 (호출 코드의 오타라 조용히 넘기지 않는다).
    """
    if ratio_rule not in RATIO_RULES:
        raise ValueError(f"ratio_rule은 {RATIO_RULES} 중 하나여야 합니다: {ratio_rule!r}")
    result = {
        "quarter": target_quarter,
        "estimate_krw": None,
        "lower_krw": None,
        "upper_krw": None,
        "qoq_change_pct": None,
        "ratio_used": None,
        "months_available": 0,
        "status": FORECAST_STATUS_NO_DATA,
        "ratio_rule": ratio_rule,
        "band_method": None,
        "band_half_width_pct": None,
        "band_error_count": 0,
        "ratio_lower_krw": None,
        "ratio_upper_krw": None,
    }
    if _quarter_index(target_quarter) is None:
        return result

    target_rows = quarterly_df.loc[quarterly_df["quarter"] == target_quarter]
    if len(target_rows) == 0 or pd.isna(target_rows["months_available"].iloc[0]):
        return result
    target = target_rows.iloc[0]
    months_available = int(target["months_available"])
    if months_available <= 0:
        return result
    result["months_available"] = months_available
    if pd.isna(target["export_usd"]) or pd.isna(target["fx_avg"]):
        return result

    actuals = actuals_df.loc[actuals_df["revenue_krw"].notna(), ["quarter", "revenue_krw"]]
    merged = quarterly_df.merge(actuals, on="quarter", how="inner")
    base = merged.loc[
        (merged["quarter"] < target_quarter)
        & (merged["months_available"] == MONTHS_PER_QUARTER)
        & (merged["export_usd"] > 0)
        & (merged["fx_avg"] > 0)
    ].sort_values("quarter")
    if len(base) < RATIO_WINDOW:
        result["status"] = FORECAST_STATUS_INSUFFICIENT
        return result

    recent = base.tail(RATIO_WINDOW)
    ratios = ((recent["revenue_krw"] / recent["fx_avg"]) / recent["export_usd"]).tolist()
    quarter_export_usd = float(target["export_usd"]) * MONTHS_PER_QUARTER / months_available
    fx_avg = float(target["fx_avg"])
    applied_rule = _select_ratio_rule(base) if ratio_rule == RATIO_RULE_AUTO else ratio_rule
    ratio_used = _apply_ratio_rule(ratios, applied_rule)
    band = [min(ratios), max(ratios), ratio_used]
    estimate_krw = quarter_export_usd * ratio_used * fx_avg
    ratio_lower_krw = float(quarter_export_usd * min(band) * fx_avg)
    ratio_upper_krw = float(quarter_export_usd * max(band) * fx_avg)

    previous = actuals.loc[actuals["quarter"] == _previous_quarter(target_quarter), "revenue_krw"]
    qoq_change_pct = None
    if len(previous) > 0 and float(previous.iloc[0]) != 0:
        qoq_change_pct = float((estimate_krw / float(previous.iloc[0]) - 1.0) * 100.0)

    past_errors = _past_relative_errors(base, ratio_rule, months_available, exports_df)
    if len(past_errors) >= BAND_MIN_ERRORS:
        half_width = _quantile([abs(error) for error in past_errors], BAND_COVERAGE)
        band_method = BAND_METHOD_PAST_ERROR
        lower_krw = float(estimate_krw * max(0.0, 1.0 - half_width))
        upper_krw = float(estimate_krw * (1.0 + half_width))
        half_width_pct = float(half_width * 100.0)
    else:
        band_method = BAND_METHOD_RATIO_RANGE
        lower_krw, upper_krw, half_width_pct = ratio_lower_krw, ratio_upper_krw, None

    result.update(
        estimate_krw=float(estimate_krw),
        lower_krw=lower_krw,
        upper_krw=upper_krw,
        qoq_change_pct=qoq_change_pct,
        ratio_used=float(ratio_used),
        status=FORECAST_STATUS_OK,
        ratio_rule=applied_rule,
        band_method=band_method,
        band_half_width_pct=half_width_pct,
        band_error_count=len(past_errors),
        ratio_lower_krw=ratio_lower_krw,
        ratio_upper_krw=ratio_upper_krw,
    )
    return result


def _past_relative_errors(
    base: pd.DataFrame, ratio_rule: str, months_available: int, exports_df: pd.DataFrame | None
) -> list[float]:
    """기준 분기 각각을 그 앞 정보만으로 추정했을 때의 상대 오차(실제/추정 - 1) 목록 (시간순).

    분기 b는 b보다 앞선 분기가 RATIO_WINDOW개 이상 있을 때만 채점한다. b의 적용 비율은 b 앞 RATIO_WINDOW개
    분기 비율로 구하고, ratio_rule이 auto면 b 앞 분기들만으로 _select_ratio_rule을 다시 돌려 그때 골랐을 규칙을 쓴다.
    months_available가 3 미만이고 exports_df가 있으면, b의 앞 months_available개월 수출 x 3 / months_available로
    분기 수출을 채운 오차도 곱해 넣는다(대상 분기와 같은 시점의 오차). 그 분기의 3개월 월별 자료가 없으면 건너뛴다.

    Returns:
        상대 오차 목록. 채점할 분기가 없으면 빈 목록.
    """
    all_ratios = ((base["revenue_krw"] / base["fx_avg"]) / base["export_usd"]).tolist()
    quarters = base["quarter"].tolist()
    monthly = _complete_monthly_exports(exports_df) if months_available < MONTHS_PER_QUARTER else None
    errors = []
    for index in range(RATIO_WINDOW, len(all_ratios)):
        rule = _select_ratio_rule(base.iloc[:index]) if ratio_rule == RATIO_RULE_AUTO else ratio_rule
        estimate_over_actual = _apply_ratio_rule(all_ratios[index - RATIO_WINDOW:index], rule) / all_ratios[index]
        if monthly is not None:
            fill = _fill_factor(monthly, quarters[index], months_available)
            if fill is None:
                continue
            estimate_over_actual *= fill
        if estimate_over_actual <= 0:
            continue
        errors.append(1.0 / estimate_over_actual - 1.0)
    return errors


def _complete_monthly_exports(exports_df: pd.DataFrame | None) -> pd.Series | None:
    """두 지역이 모두 있는 달만 남긴 월별 수출 합계 (aggregate_quarterly와 같은 기준). index=ym, 오름차순."""
    if exports_df is None or len(exports_df) == 0:
        return None
    target = exports_df.loc[exports_df["region"].isin(ALLOWED_REGIONS)]
    region_counts = target.groupby("ym")["region"].nunique()
    complete_months = region_counts.index[region_counts == len(ALLOWED_REGIONS)]
    return target.loc[target["ym"].isin(complete_months)].groupby("ym")["export_usd"].sum().sort_index()


def _fill_factor(monthly: pd.Series, quarter: str, months_available: int) -> float | None:
    """분기 앞 months_available개월 수출로 채운 분기 수출 ÷ 실제 3개월 수출. 3개월이 다 없거나 채운 수출이 0 이하면 None."""
    in_quarter = monthly.loc[[ym for ym in monthly.index if _quarter_of_ym(ym) == quarter]]
    total = float(in_quarter.sum())
    if len(in_quarter) != MONTHS_PER_QUARTER or total <= 0:
        return None
    filled = float(in_quarter.iloc[:months_available].sum()) * MONTHS_PER_QUARTER / months_available
    if filled <= 0:
        return None
    return filled / total


def _quarter_of_ym(ym: str) -> str:
    period = pd.Period(ym, freq="M")
    return f"{period.year}Q{period.quarter}"


def _quantile(values: list[float], q: float) -> float:
    """선형 보간 분위수 (numpy.quantile 기본 방식과 같음). values는 비어 있지 않아야 한다."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _select_ratio_rule(base: pd.DataFrame) -> str:
    """기준 분기 후보 표(시간순)로 BASE_RATIO_RULES를 채점해 절대 오차 평균이 가장 작은 규칙을 고른다.

    채점 대상은 base의 각 분기 b 중 b보다 앞선 분기가 RATIO_WINDOW개 이상 있는 분기이고,
    b의 3개월 수출과 그 앞 RATIO_WINDOW개 분기의 비율로 b의 매출을 추정해 b의 실적과 비교한다.

    Args:
        base: estimate_revenue가 고른 기준 분기 후보 (quarter, export_usd, fx_avg, revenue_krw, 오름차순).

    Returns:
        고른 규칙 이름. 채점할 분기가 없으면 RATIO_RULE_AVG.
    """
    all_ratios = ((base["revenue_krw"] / base["fx_avg"]) / base["export_usd"]).tolist()
    errors: dict[str, list[float]] = {rule: [] for rule in BASE_RATIO_RULES}
    for index in range(RATIO_WINDOW, len(all_ratios)):
        window = all_ratios[index - RATIO_WINDOW:index]
        for rule in BASE_RATIO_RULES:
            # 같은 분기의 수출, 환율을 쓰므로 매출 추정 오차 = 비율 추정 오차
            errors[rule].append(abs(_apply_ratio_rule(window, rule) / all_ratios[index] - 1.0))
    if not errors[RATIO_RULE_AVG]:
        return RATIO_RULE_AVG
    return min(BASE_RATIO_RULES, key=lambda rule: sum(errors[rule]) / len(errors[rule]))


def _apply_ratio_rule(ratios: list[float], ratio_rule: str) -> float:
    """기준 분기 비율(오래된 분기 -> 최근 분기 순)로 대상 분기에 쓸 비율을 정한다.

    Args:
        ratios: 0보다 큰 비율 목록 (기준 분기 조건에서 매출, 환율, 수출이 모두 양수라 비율도 양수다).
        ratio_rule: BASE_RATIO_RULES 중 하나 (auto는 _select_ratio_rule로 먼저 바꾼다).

    Returns:
        적용 비율.
    """
    if ratio_rule == RATIO_RULE_LAST:
        return ratios[-1]
    if ratio_rule == RATIO_RULE_DRIFT:
        log_changes = [math.log(after / before) for before, after in zip(ratios, ratios[1:])]
        if not log_changes:  # RATIO_WINDOW가 1이면 변화율을 구할 수 없어 최근 비율을 그대로 쓴다
            return ratios[-1]
        return ratios[-1] * math.exp(sum(log_changes) / len(log_changes))
    return sum(ratios) / len(ratios)


def _quarter_index(quarter: object) -> int | None:
    """"YYYYQn" 분기를 시간순 비교용 정수(연 x 4 + n - 1)로 바꾼다.

    Returns:
        정수. ASCII "YYYYQn" 형식이 아니면 None.
    """
    if (
        not isinstance(quarter, str)
        or len(quarter) != 6
        or not quarter.isascii()
        or not quarter[:4].isdigit()
        or quarter[4] != "Q"
        or quarter[5] not in "1234"
    ):
        return None
    return int(quarter[:4]) * 4 + int(quarter[5]) - 1


def _previous_quarter(quarter: str) -> str:
    """직전 분기를 구한다 (2026Q1 -> 2025Q4).

    Returns:
        "YYYYQn" 문자열. quarter는 형식 검사를 통과한 값이어야 한다.
    """
    year, offset = divmod(_quarter_index(quarter) - 1, 4)
    return f"{year:04d}Q{offset + 1}"


# =============================================================================
# detect_anomaly
# =============================================================================
def detect_anomaly(exports_df: pd.DataFrame, target_ym: str, threshold: float = 2.0) -> dict:
    """대상 월 수출의 전년동월비가 평소 범위를 벗어났는지 z-score로 판정한다.

    두 지역이 모두 있는 달만 월 합계를 만들고, 대상 월과 직전 12개월의 전년동월비를 구한다.
    직전 12개월 전년동월비의 평균과 표본 표준편차로 대상 월의 z-score를 계산해 |z| > threshold이면 이상치다.

    Args:
        exports_df: exports 표 (ym, region, export_usd 열 사용).
        target_ym: 판정 대상 월 "YYYY-MM".
        threshold: 이상치 기준 z-score 절댓값 (같으면 정상).

    Returns:
        anomaly dict
            ym (str: target_ym 그대로), yoy_pct (float | None, %), z_score (float | None),
            is_anomaly (bool), reason ("정상", "급증", "급감", "데이터 부족").
        "데이터 부족": target_ym 형식 오류, 표가 아니거나 0행이거나 열 누락, 대상 월과 앞 24개월 중 월 합계가 없는 달,
        12개월 전 합계가 0, 직전 12개월 전년동월비의 표준편차가 STD_EPSILON 미만(이때만 yoy_pct를 채운다).

    Raises:
        TypeError: threshold가 bool이거나 숫자가 아닐 때 (호출 실수라 그대로 올린다).
        ValueError: threshold가 NaN 또는 무한대일 때.
    """
    if pd.api.types.is_bool(threshold) or not isinstance(threshold, (int, float)):
        raise TypeError(f"threshold는 숫자여야 합니다: {threshold!r}")
    if not math.isfinite(threshold):
        raise ValueError(f"threshold는 유한한 숫자여야 합니다: {threshold!r}")
    if not _is_valid_ym(target_ym):
        return _insufficient_anomaly(target_ym)
    if not isinstance(exports_df, pd.DataFrame) or len(exports_df) == 0:
        return _insufficient_anomaly(target_ym)
    if not set(ANOMALY_REQUIRED_COLUMNS).issubset(exports_df.columns):
        return _insufficient_anomaly(target_ym)

    yoy_values = _yoy_values(_monthly_totals(exports_df), target_ym)
    if yoy_values is None:
        return _insufficient_anomaly(target_ym)

    yoy_pct = float(yoy_values[-1])
    baseline = yoy_values[:-1]
    # 경계(|z| == threshold) 판정이 흔들리지 않도록 합 / 개수, 제곱합 / (개수 - 1) 식을 그대로 쓴다
    mean = sum(baseline) / len(baseline)
    std = math.sqrt(sum((value - mean) ** 2 for value in baseline) / (len(baseline) - 1))
    if std < STD_EPSILON:
        return _insufficient_anomaly(target_ym, yoy_pct)

    z_score = float((yoy_pct - mean) / std)
    is_anomaly = bool(abs(z_score) > threshold)
    if not is_anomaly:
        reason = REASON_NORMAL
    else:
        reason = REASON_SURGE if z_score > 0 else REASON_DROP
    return {"ym": target_ym, "yoy_pct": yoy_pct, "z_score": z_score, "is_anomaly": is_anomaly, "reason": reason}


def _is_valid_ym(value: object) -> bool:
    """값이 ASCII "YYYY-MM"(월 01~12)인지 확인한다.

    Returns:
        형식이 맞으면 True.
    """
    return (
        isinstance(value, str)
        and len(value) == 7
        and value.isascii()
        and value[4] == "-"
        and value[:4].isdigit()
        and value[5:].isdigit()
        and 1 <= int(value[5:]) <= 12
    )


def _shift_ym(ym: str, months: int) -> str:
    """ym에서 months개월 이동한 달을 구한다 (음수면 앞으로).

    Returns:
        "YYYY-MM" 문자열.
    """
    year, month_offset = divmod(int(ym[:4]) * 12 + int(ym[5:]) - 1 + months, 12)
    return f"{year:04d}-{month_offset + 1:02d}"


def _insufficient_anomaly(target_ym: str, yoy_pct: float | None = None) -> dict:
    """"데이터 부족" 결과를 새 dict로 만든다.

    Returns:
        z_score None, is_anomaly False, reason "데이터 부족"인 anomaly dict.
    """
    return {"ym": target_ym, "yoy_pct": yoy_pct, "z_score": None, "is_anomaly": False, "reason": REASON_INSUFFICIENT}


def _monthly_totals(exports_df: pd.DataFrame) -> dict[str, float]:
    """ALLOWED_REGIONS가 모두 있는 달의 월 수출 합계를 만든다.

    잘못된 ym, 대상 외 지역, 숫자로 바꿀 수 없는 값, 결측, 음수, 무한대인 행은 건너뛰고 같은 달, 같은 지역은 더한다.

    Returns:
        {"YYYY-MM": 월 합계}. 한 지역이라도 없는 달은 들어 있지 않다.
    """
    by_month: dict[str, dict[str, float]] = {}
    for ym, region, export_usd in exports_df[list(ANOMALY_REQUIRED_COLUMNS)].itertuples(index=False, name=None):
        if not _is_valid_ym(ym) or region not in ALLOWED_REGIONS:
            continue
        try:
            amount = float(export_usd)
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(amount) or amount < 0:
            continue
        regions = by_month.setdefault(ym, {})
        regions[region] = regions.get(region, 0.0) + amount

    return {
        ym: sum(regions.values())
        for ym, regions in by_month.items()
        if all(region in regions for region in ALLOWED_REGIONS)
    }


def _yoy_values(monthly_totals: dict[str, float], target_ym: str) -> list[float] | None:
    """대상 월과 직전 BASELINE_MONTHS개월의 전년동월비(%)를 구한다.

    Returns:
        오래된 달부터 13개 값의 list (마지막이 대상 월). 필요한 25개월 중 빈 달이 있거나 비교할 합계가 0이면 None.
    """
    required = {_shift_ym(target_ym, offset) for offset in range(-REQUIRED_PAST_MONTHS, 1)}
    if not required.issubset(monthly_totals):
        return None

    values: list[float] = []
    for offset in range(-BASELINE_MONTHS, 1):
        ym = _shift_ym(target_ym, offset)
        previous = monthly_totals[_shift_ym(ym, -YOY_LAG_MONTHS)]
        if previous == 0:
            return None
        values.append((monthly_totals[ym] / previous - 1.0) * 100.0)
    return values


# =============================================================================
# compare_guidance
# =============================================================================
def compare_guidance(forecast: dict, guidance: dict) -> dict:
    """추정 매출의 전분기 대비 방향과 컨콜 가이던스(D램 기준) 방향이 같은지 판정한다.

    예측 방향: qoq_change_pct가 +2 초과면 "상승", -2 미만이면 "하락", 그 사이면 "보합".
    가이던스 방향: price_outlook "상승"이고 D램 출하 증가율이 없거나 0 이상이면 "상승", "하락"이고 없거나 0 이하이면 "하락".

    Args:
        forecast: estimate_revenue 결과 (status, qoq_change_pct 사용).
        guidance: extract_guidance 결과 (status, price_outlook, dram_bit_growth_pct 사용).

    Returns:
        consistency dict
            status ("일치", "불일치", "판단불가"), forecast_direction ("상승", "보합", "하락", None),
            guidance_direction ("상승", "하락", None).
        한쪽 방향이 없거나 예측이 "보합"이면 "판단불가"다.

    Raises:
        없음. dict가 아니거나 키가 없거나 숫자 자리에 bool, NaN이 와도 "판단불가"로 돌려준다.
    """
    forecast_direction = None
    if isinstance(forecast, dict) and forecast.get("status") == INPUT_STATUS_OK:
        change = forecast.get("qoq_change_pct")
        if _is_valid_number(change):
            if change > DIRECTION_BAND_PCT:
                forecast_direction = DIRECTION_UP
            elif change < -DIRECTION_BAND_PCT:
                forecast_direction = DIRECTION_DOWN
            else:
                forecast_direction = DIRECTION_FLAT

    guidance_direction = None
    if isinstance(guidance, dict) and guidance.get("status") == INPUT_STATUS_OK:
        outlook = guidance.get("price_outlook")
        dram_growth = guidance.get("dram_bit_growth_pct")
        if outlook == DIRECTION_UP and (dram_growth is None or (_is_valid_number(dram_growth) and dram_growth >= 0)):
            guidance_direction = DIRECTION_UP
        elif outlook == DIRECTION_DOWN and (
            dram_growth is None or (_is_valid_number(dram_growth) and dram_growth <= 0)
        ):
            guidance_direction = DIRECTION_DOWN

    if forecast_direction is None or guidance_direction is None or forecast_direction == DIRECTION_FLAT:
        status = CONSISTENCY_UNKNOWN
    elif forecast_direction == guidance_direction:
        status = CONSISTENCY_MATCH
    else:
        status = CONSISTENCY_MISMATCH
    return {"status": status, "forecast_direction": forecast_direction, "guidance_direction": guidance_direction}


def _is_valid_number(value: object) -> bool:
    """bool이 아닌 유한한 int, float인지 확인한다.

    Returns:
        유효한 숫자면 True.
    """
    return not pd.api.types.is_bool(value) and isinstance(value, (int, float)) and math.isfinite(value)


# =============================================================================
# compare_consensus, compare_actual, classify_surprise (컨센서스 비교)
# =============================================================================
WIDE_BAND_PCTP = 30.0  # 팀 검증 기준 4의 범위 폭 상한과 같은 값
VERDICT_ABOVE = "상회 전망"
VERDICT_IN_LINE = "부합"
VERDICT_BELOW = "하회 전망"
VERDICT_UNKNOWN = "비교 불가"
COMPARISON_STATUS_OK = "ok"
COMPARISON_STATUS_NO_FORECAST = "no_forecast"
COMPARISON_STATUS_NO_CONSENSUS = "no_consensus"


def compare_consensus(forecast: dict, consensus: dict) -> dict:
    """알트 예상 범위(하한~상한)와 컨센서스를 비교해 상회 전망, 부합, 하회 전망으로 판정한다.

    판정: 컨센서스 < 하한 -> 상회 전망 / 컨센서스 > 상한 -> 하회 전망 / 하한 <= 컨센서스 <= 상한 -> 부합.
    gap_pct = (추정 / 컨센서스 - 1) x 100, band_width_pctp = (상한 - 하한) / 추정 x 100.

    Returns:
        comparison dict 5키: status("ok", "no_forecast", "no_consensus"), verdict, gap_pct(float|None),
        band_width_pctp(float|None), wide_band(bool: band_width_pctp > WIDE_BAND_PCTP).

    Raises:
        없음. dict가 아니거나 키가 없거나 숫자 자리에 bool, NaN, 무한대, 문자열이 와도 "비교 불가".
    """
    result = {
        "status": COMPARISON_STATUS_NO_FORECAST,
        "verdict": VERDICT_UNKNOWN,
        "gap_pct": None,
        "band_width_pctp": None,
        "wide_band": False,
    }
    forecast = forecast if isinstance(forecast, dict) else {}
    consensus = consensus if isinstance(consensus, dict) else {}
    estimate, lower, upper = (forecast.get(key) for key in ("estimate_krw", "lower_krw", "upper_krw"))
    if (
        forecast.get("status") != FORECAST_STATUS_OK
        or not all(_is_valid_number(value) for value in (estimate, lower, upper))
        or estimate <= 0
        or not lower <= estimate <= upper
    ):
        return result
    band_width = float((upper - lower) / estimate * 100)
    result["band_width_pctp"] = band_width
    result["wide_band"] = bool(band_width > WIDE_BAND_PCTP)

    value = consensus.get("consensus_revenue_krw")
    if consensus.get("status") != "ok" or not _is_valid_number(value) or value <= 0:
        result["status"] = COMPARISON_STATUS_NO_CONSENSUS
        return result
    result["status"] = COMPARISON_STATUS_OK
    result["gap_pct"] = float((estimate / value - 1) * 100)
    if value < lower:
        result["verdict"] = VERDICT_ABOVE
    elif value > upper:
        result["verdict"] = VERDICT_BELOW
    else:
        result["verdict"] = VERDICT_IN_LINE
    return result


ACTUAL_STATUS_OK = "ok"
ACTUAL_STATUS_NO_FORECAST = "no_forecast"
ACTUAL_STATUS_NO_ACTUAL = "no_actual"
POSITION_INSIDE = "범위 안"
POSITION_ABOVE = "범위 위"
POSITION_BELOW = "범위 아래"


def compare_actual(forecast: dict, actual: dict | None) -> dict:
    """알트 추정을 같은 분기의 확정 실적과 비교한다 (실적이 나온 분기를 사후에 볼 때).

    Args:
        forecast: estimate_revenue 결과.
        actual: {"quarter": str, "revenue_krw": float} (actuals 표의 한 행). 없으면 None.

    Returns:
        dict 4키: status("ok", "no_forecast", "no_actual"), actual_krw(float|None),
        error_pct(float|None: (추정 / 실적 - 1) x 100), position("범위 안", "범위 위", "범위 아래" 또는 None:
        실적이 알트 예상 범위의 어디에 있는가).

    Raises:
        없음. 분기가 다르거나 숫자가 아니면 no_actual.
    """
    result = {"status": ACTUAL_STATUS_NO_FORECAST, "actual_krw": None, "error_pct": None, "position": None}
    forecast = forecast if isinstance(forecast, dict) else {}
    estimate, lower, upper = (forecast.get(key) for key in ("estimate_krw", "lower_krw", "upper_krw"))
    if (
        forecast.get("status") != FORECAST_STATUS_OK
        or not all(_is_valid_number(value) for value in (estimate, lower, upper))
        or estimate <= 0
        or not lower <= estimate <= upper
    ):
        return result
    actual = actual if isinstance(actual, dict) else {}
    revenue = actual.get("revenue_krw")
    if actual.get("quarter") != forecast.get("quarter") or not _is_valid_number(revenue) or revenue <= 0:
        result["status"] = ACTUAL_STATUS_NO_ACTUAL
        return result
    if revenue > upper:
        position = POSITION_ABOVE
    elif revenue < lower:
        position = POSITION_BELOW
    else:
        position = POSITION_INSIDE
    result.update(
        status=ACTUAL_STATUS_OK,
        actual_krw=float(revenue),
        error_pct=float((estimate / revenue - 1) * 100),
        position=position,
    )
    return result


# 팀 검증 기준 문서의 컨센서스 t3 MAPE 앵커(평가 기간 14개 분기). 실적이 컨센서스에서 이보다 멀면 서프라이즈로 본다
SURPRISE_BAND_PCT = 5.3
SURPRISE_ABOVE = "상회"
SURPRISE_IN_LINE = "부합"
SURPRISE_BELOW = "하회"
# 알트 판정과 실적 서프라이즈를 같은 말로 맞춰 적중을 센다
VERDICT_TO_SURPRISE = {VERDICT_ABOVE: SURPRISE_ABOVE, VERDICT_IN_LINE: SURPRISE_IN_LINE, VERDICT_BELOW: SURPRISE_BELOW}


def classify_surprise(actual_krw: object, consensus_krw: object) -> str | None:
    """확정 실적이 컨센서스를 상회, 부합, 하회했는지 구분한다 (사후 검증 전용, 판정 규칙을 바꾸는 데 쓰지 않는다).

    (실적 / 컨센서스 - 1) x 100이 +SURPRISE_BAND_PCT 초과면 상회, -SURPRISE_BAND_PCT 미만이면 하회, 그 사이(경계 포함)는 부합.

    Returns:
        "상회", "부합", "하회". 둘 중 하나라도 양수가 아니면 None.
    """
    if not (_is_valid_number(actual_krw) and _is_valid_number(consensus_krw)) or actual_krw <= 0 or consensus_krw <= 0:
        return None
    surprise = round((actual_krw / consensus_krw - 1) * 100, 9)  # 경계값(정확히 ±5.3%)이 부동소수점 오차로 넘어가지 않게
    if surprise > SURPRISE_BAND_PCT:
        return SURPRISE_ABOVE
    if surprise < -SURPRISE_BAND_PCT:
        return SURPRISE_BELOW
    return SURPRISE_IN_LINE


TIMEPOINT_BY_MONTHS = {1: "t1", 2: "t2", 3: "t3"}


def timepoint_label(months_available: object) -> str | None:
    """반영된 수출 개월 수로 검증 기준의 평가 시점(t1, t2, t3)에 해당하는지 표시한다.

    수출 통계는 다음 달 15일 무렵 나오므로 t1(둘째 달 16일)에는 1개월, t2(셋째 달 16일)에는 2개월,
    t3(분기 다음 달 16일)에는 3개월이 반영된다.

    Returns:
        "t1", "t2", "t3" 또는 None.
    """
    if isinstance(months_available, bool) or not isinstance(months_available, int):
        return None
    return TIMEPOINT_BY_MONTHS.get(months_available)


# 리포트 매출 추정 점검 기준. 경고만 한다 (행을 지우거나 집계, 판정에서 빼지 않는다)
# 2021~2026 SK하이닉스 분기 매출은 직전 분기 대비 -34%~+60% 안에서 움직였다 (actuals.csv, 발표 정리 문서)
REPORT_PREV_RATIO_MIN = 0.5
REPORT_PREV_RATIO_MAX = 2.0
REPORT_CONSENSUS_GAP_PCT = 20.0  # 발간일 컨센서스 대비
REPORT_PEER_GAP_PCT = 15.0       # 같은 분기 증권사 추정 중앙값 대비
REPORT_PEER_MIN = 3              # 추정이 이보다 적으면 중앙값 비교를 하지 않는다 (2건이면 어느 쪽이 튀는지 모름)


def check_report_estimates(
    estimates: list,
    previous_actual_krw: object = None,
    consensus_at_publish: list | None = None,
) -> list[list[str]]:
    """증권사 리포트 매출 추정을 직전 분기 실적, 발간일 컨센서스, 증권사 추정 중앙값과 비교해 확인할 점을 돌려준다.

    사람이나 AI가 리포트 숫자를 옮겨 적을 때 생기는 실수(단위 착오, 영업이익과 매출 혼동, 다른 분기 값)를 찾는 경고다.
    기준을 벗어난 추정도 그대로 집계한다 (증권사가 실제로 그렇게 전망했을 수 있으므로 원문 대조로 판단).

    Args:
        estimates: 리포트별 매출 추정(원). 선택된 리포트 표의 행 순서.
        previous_actual_krw: 대상 분기 직전 분기의 확정 매출(원). 없거나 양수가 아니면 그 비교를 건너뛴다.
        consensus_at_publish: 리포트별 발간일 이전(같은 날 포함) 최신 컨센서스(원, 없으면 None). None이면 건너뛴다.

    Returns:
        estimates와 같은 길이의 목록. 원소는 확인할 점 문자열 목록 (없으면 빈 목록).
        예: ["직전 분기 실적의 2.40배", "발간일 컨센서스 대비 +27.0%", "증권사 중앙값 대비 -18.2%"]
        중앙값은 같은 목록 전체(자기 포함)의 중앙값이라 한 건이 크게 틀려도 나머지가 함께 튀어 보이지 않는다.
    """
    values = [float(value) if _is_valid_number(value) and value > 0 else None for value in estimates]
    consensus = list(consensus_at_publish) if consensus_at_publish is not None else [None] * len(values)
    previous = float(previous_actual_krw) if _is_valid_number(previous_actual_krw) and previous_actual_krw > 0 else None
    present = [value for value in values if value is not None]
    median = float(pd.Series(present).median()) if len(present) >= REPORT_PEER_MIN else None
    flags: list[list[str]] = []
    for index, value in enumerate(values):
        items: list[str] = []
        if value is None:
            flags.append(["매출 추정 값 없음"])
            continue
        if previous is not None:
            ratio = round(value / previous, 9)
            if not REPORT_PREV_RATIO_MIN <= ratio <= REPORT_PREV_RATIO_MAX:
                items.append(f"직전 분기 실적의 {ratio:.2f}배")
        matched = consensus[index] if index < len(consensus) else None
        if _is_valid_number(matched) and matched > 0:
            gap = round((value / matched - 1) * 100, 9)
            if abs(gap) > REPORT_CONSENSUS_GAP_PCT:
                items.append(f"발간일 컨센서스 대비 {gap:+.1f}%")
        if median is not None:
            gap = round((value / median - 1) * 100, 9)
            if abs(gap) > REPORT_PEER_GAP_PCT:
                items.append(f"증권사 중앙값 대비 {gap:+.1f}%")
        flags.append(items)
    return flags
