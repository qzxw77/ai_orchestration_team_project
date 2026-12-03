"""ratio_rule별 시점 기준(point-in-time) 백테스트.

각 달 m의 수출이 m+1월 RELEASE_DAY일에 공개된다고 보고, 그날까지 알 수 있던 자료만으로
그 달이 속한 분기의 매출을 estimate_revenue로 추정한 뒤 확정 실적과 비교한다.
    - 수출: ym <= m 인 달만 사용
    - 환율: 공개일 이전 날짜만 사용 (대상 분기 평균 환율도 그날까지의 평균)
    - 실적: announced_date가 공개일보다 앞선 분기만 사용

규칙 선택 자체도 표본 외로 확인하기 위해 두 가지를 함께 출력한다.
    - IS/OOS 고정 분할: IS 기간(--split 이전 달)에서 MAPE가 가장 낮은 규칙을 골라 OOS 기간 성능을 잰다
    - auto: 매 시점 그때까지 발표된 분기로 규칙을 고르므로 그 자체가 워크포워드(확장 윈도) 검증이다

실행 (alt_backend_week11 폴더에서):
    python backtest_ratio_rule.py                  # samples/exports_normal.csv, data/fx.csv, data/actuals.csv
    python backtest_ratio_rule.py --exports data/exports.csv
"""

import argparse
from pathlib import Path

import pandas as pd

from hynix_nowcast import forecaster, preprocess

ROOT = Path(__file__).resolve().parent
RELEASE_DAY = 15  # 가정: 관세청 월간 수출은 다음 달 중순 이후 사용 가능 (실제 공개일과 다를 수 있음)


def _quarter_of(period: pd.Period) -> str:
    return f"{period.year}Q{(period.month - 1) // 3 + 1}"


def run_backtest(exports: pd.DataFrame, fx: pd.DataFrame, actuals: pd.DataFrame, ratio_rule: str) -> pd.DataFrame:
    """ratio_rule 하나에 대해 달마다 시점 기준 추정치와 실적을 비교한 표를 돌려준다.

    Args:
        exports: clean_exports 결과 (ym, region, hs_code, export_usd, ...).
        fx: date(datetime), usdkrw.
        actuals: quarter, revenue_krw, announced_date(datetime).
        ratio_rule: forecaster.RATIO_RULES 중 하나.

    Returns:
        month, release_date, quarter, months_available, estimate_krw, actual_krw, error_pct,
        lower_krw, upper_krw, band_method(현재 범위), ratio_lower_krw, ratio_upper_krw(예전 범위) 열의 표.
        실적이 아직 없는 분기는 actual_krw, error_pct가 NaN이다.
    """
    rows = []
    months = sorted(exports["ym"].unique())
    actual_by_quarter = actuals.set_index("quarter")["revenue_krw"]
    for ym in months:
        period = pd.Period(ym, freq="M")
        next_month = period + 1
        release = pd.Timestamp(next_month.year, next_month.month, RELEASE_DAY)
        quarter = _quarter_of(period)
        quarterly = preprocess.aggregate_quarterly(exports.loc[exports["ym"] <= ym], fx.loc[fx["date"] < release])
        known = actuals.loc[actuals["announced_date"] < release, ["quarter", "revenue_krw"]]
        known_exports = exports.loc[exports["ym"] <= ym]
        forecast = forecaster.estimate_revenue(quarterly, known, quarter, ratio_rule=ratio_rule, exports_df=known_exports)
        if forecast["status"] != forecaster.FORECAST_STATUS_OK:
            continue
        actual = actual_by_quarter.get(quarter)
        rows.append(
            {
                "month": ym,
                "release_date": release.date().isoformat(),
                "quarter": quarter,
                "months_available": forecast["months_available"],
                "rule_used": forecast["ratio_rule"],
                "estimate_krw": forecast["estimate_krw"],
                "actual_krw": actual,
                "error_pct": (forecast["estimate_krw"] / actual - 1) * 100 if actual else float("nan"),
                "lower_krw": forecast["lower_krw"],
                "upper_krw": forecast["upper_krw"],
                "band_method": forecast["band_method"],
                "ratio_lower_krw": forecast["ratio_lower_krw"],
                "ratio_upper_krw": forecast["ratio_upper_krw"],
            }
        )
    return pd.DataFrame(rows)


def summarize(table: pd.DataFrame, start_ym: str | None = None, end_ym: str | None = None) -> dict:
    """백테스트 표를 MAPE, 평균 오차(편향), 3개월 반영 시점 MAPE로 요약한다 (start_ym <= month < end_ym)."""
    done = table.dropna(subset=["error_pct"])
    if start_ym:
        done = done.loc[done["month"] >= start_ym]
    if end_ym:
        done = done.loc[done["month"] < end_ym]
    full = done.loc[done["months_available"] == forecaster.MONTHS_PER_QUARTER]
    return {
        "n": len(done),
        "mape_pct": done["error_pct"].abs().mean(),
        "bias_pct": done["error_pct"].mean(),
        "mape_full_quarter_pct": full["error_pct"].abs().mean(),
    }


def summarize_band(
    table: pd.DataFrame, months_available: int = forecaster.MONTHS_PER_QUARTER, start_ym: str | None = None,
    end_ym: str | None = None, lower: str = "lower_krw", upper: str = "upper_krw",
) -> dict:
    """검증 기준 4(범위)를 잰다: 실제 매출이 [하한, 상한] 안에 든 분기 수와 평균 폭.

    폭(%p) = (상한 - 하한) / 중앙값 x 100. 기본은 3개월 반영 시점(t3)이고, lower/upper로
    예전 방식(ratio_lower_krw, ratio_upper_krw)도 같은 방법으로 잴 수 있다.

    Returns:
        {"n": 분기 수, "hits": 적중 분기 수, "mean_width_pctp": 평균 폭}
    """
    done = table.dropna(subset=["error_pct"])
    done = done.loc[done["months_available"] == months_available]
    if start_ym:
        done = done.loc[done["month"] >= start_ym]
    if end_ym:
        done = done.loc[done["month"] < end_ym]
    hits = (done["actual_krw"] >= done[lower]) & (done["actual_krw"] <= done[upper])
    width = (done[upper] - done[lower]) / done["estimate_krw"] * 100
    return {"n": len(done), "hits": int(hits.sum()), "mean_width_pctp": float(width.mean()) if len(done) else float("nan")}


def is_oos_split(tables: dict[str, pd.DataFrame], split_ym: str, candidates: tuple[str, ...]) -> dict:
    """IS(split_ym 이전)에서 MAPE가 가장 낮은 규칙을 고르고 그 규칙의 OOS(split_ym 이후) MAPE를 돌려준다.

    Returns:
        {"is_mape": {규칙: MAPE}, "oos_mape": {규칙: MAPE}, "picked": 고른 규칙, "picked_oos_mape": float}
    """
    is_mape = {rule: summarize(tables[rule], end_ym=split_ym)["mape_pct"] for rule in candidates}
    oos_mape = {rule: summarize(tables[rule], start_ym=split_ym)["mape_pct"] for rule in candidates}
    picked = min(candidates, key=lambda rule: is_mape[rule])
    return {"is_mape": is_mape, "oos_mape": oos_mape, "picked": picked, "picked_oos_mape": oos_mape[picked]}


def load_inputs(exports_path: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    raw = pd.read_csv(exports_path, dtype=str, keep_default_na=False)
    exports = preprocess.clean_exports(raw) if "priodTitle" in raw.columns else raw.astype({"export_usd": float})
    fx = pd.read_csv(ROOT / "data" / "fx.csv", parse_dates=["date"])
    actuals = pd.read_csv(ROOT / "data" / "actuals.csv", parse_dates=["announced_date"])
    return exports, fx, actuals


def main() -> None:
    parser = argparse.ArgumentParser(description="ratio_rule별 시점 기준 백테스트")
    parser.add_argument("--exports", type=Path, default=ROOT / "samples" / "exports_normal.csv")
    parser.add_argument("--split", default="2026-01", help="IS/OOS 경계 달 (이 달부터 OOS)")
    args = parser.parse_args()
    exports, fx, actuals = load_inputs(args.exports)
    tables = {rule: run_backtest(exports, fx, actuals, rule) for rule in forecaster.RATIO_RULES}
    print(f"수출 {exports['ym'].min()}~{exports['ym'].max()}, 공개일 가정: 다음 달 {RELEASE_DAY}일, OOS 시작 {args.split}")
    print(f"{'ratio_rule':10s} {'n':>3s} {'MAPE':>7s} {'편향':>7s} {'3개월':>7s} {'IS':>7s} {'OOS':>7s}")
    for rule in forecaster.RATIO_RULES:
        s, i, o = summarize(tables[rule]), summarize(tables[rule], end_ym=args.split), summarize(tables[rule], start_ym=args.split)
        mark = "  <- 기본값" if rule == forecaster.DEFAULT_RATIO_RULE else ""
        print(f"{rule:10s} {s['n']:3d} {s['mape_pct']:6.1f}% {s['bias_pct']:6.1f}% {s['mape_full_quarter_pct']:6.1f}%"
              f" {i['mape_pct']:6.1f}% {o['mape_pct']:6.1f}%{mark}")
    split = is_oos_split(tables, args.split, forecaster.BASE_RATIO_RULES)
    print(f"\n[IS/OOS 고정 분할] IS 최적 규칙: {split['picked']} -> OOS MAPE {split['picked_oos_mape']:.1f}%")
    print("\n[검증 기준 4: 범위] 적중 분기 수 / 평균 폭 (폭 = (상한-하한)/중앙값). 예전 = 기준 비율 최소~최대")
    print(f"{'ratio_rule':10s} {'시점':>4s} {'n':>3s} {'현재 적중':>8s} {'현재 폭':>8s} {'예전 적중':>8s} {'예전 폭':>8s}")
    for rule in forecaster.RATIO_RULES:
        for months in (1, 2, forecaster.MONTHS_PER_QUARTER):
            new = summarize_band(tables[rule], months)
            old = summarize_band(tables[rule], months, lower="ratio_lower_krw", upper="ratio_upper_krw")
            print(f"{rule:10s} {'t' + str(months):>4s} {new['n']:3d} {new['hits']:5d}/{new['n']:<2d}"
                  f" {new['mean_width_pctp']:7.1f}%p {old['hits']:5d}/{old['n']:<2d} {old['mean_width_pctp']:7.1f}%p")
    auto = tables[forecaster.RATIO_RULE_AUTO].dropna(subset=["error_pct"])
    print("[auto 선택 이력]", ", ".join(f"{m}:{r}" for m, r in zip(auto["month"], auto["rule_used"])))


if __name__ == "__main__":
    main()
