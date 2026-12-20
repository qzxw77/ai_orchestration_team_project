import shutil
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import backend
from hynix_nowcast import data_loader, llm_module


ALT_DIR = Path(backend.__file__).resolve().parent
SAMPLE = ALT_DIR / "samples" / "exports_normal.csv"
TODAY = date(2026, 12, 4)


def _data_dir(tmp_path, *, with_upload=True):
    data = tmp_path / "data"
    data.mkdir()
    for name in ("actuals.csv", "fx.csv", "consensus.csv", "reports.csv"):
        shutil.copy(ALT_DIR / "data" / name, data / name)
    shutil.copytree(ALT_DIR / "data" / "transcripts", data / "transcripts")
    if with_upload:
        raw = backend.read_uploaded_csv(SAMPLE)
        backend.import_exports(raw, data_dir=data, today=TODAY)
    return data


def test_f01_run_forecast_saves_result_and_calls_guidance_and_brief(tmp_path, monkeypatch):
    data = _data_dir(tmp_path)
    calls = []
    original = llm_module._call_llm

    def spy(*args):
        calls.append(args[1])
        return original(*args)

    monkeypatch.setattr(llm_module, "USE_MOCK", True)
    monkeypatch.setattr(llm_module, "_call_llm", spy)
    result = backend.run_forecast("2026Q4", data_dir=data, today=TODAY)

    assert len(result) == 16
    assert result["status"] == "ok"
    assert round(result["forecast"]["estimate_krw"] / 1e12, 1) == 131.7
    assert calls == [llm_module.GUIDANCE_MARKER, llm_module.BRIEF_MARKER]
    assert result["transcript_file"] == "2026Q3.txt"
    history = pd.read_csv(data / "forecasts.csv")
    assert len(history) == 1 and history.loc[0, "as_of"] == "2026-12-04"


def test_f02_run_forecast_replaces_same_day_history(tmp_path, monkeypatch):
    data = _data_dir(tmp_path)
    monkeypatch.setattr(llm_module, "USE_MOCK", True)

    backend.run_forecast("2026Q4", data_dir=data, today=TODAY)
    backend.run_forecast("2026Q4", data_dir=data, today=TODAY)

    history = pd.read_csv(data / "forecasts.csv")
    assert len(history.loc[history["as_of"] == "2026-12-04"]) == 1


def test_f03_no_data_skips_llm_and_does_not_save_history(tmp_path, monkeypatch):
    data = _data_dir(tmp_path, with_upload=False)
    calls = []
    monkeypatch.setattr(llm_module, "USE_MOCK", True)
    monkeypatch.setattr(llm_module, "_call_llm", lambda *args: calls.append(args))

    result = backend.run_forecast("2026Q4", data_dir=data, today=TODAY)

    assert result["status"] == "no_data"
    assert result["anomaly"] is None
    assert result["llm"]["llm_status"] == "skipped"
    assert calls == []
    assert not (data / "forecasts.csv").exists()


def test_f04_run_forecast_reports_invalid_inputs_and_transcript_encoding(tmp_path):
    data = _data_dir(tmp_path)
    with pytest.raises(ValueError, match="분기 형식 오류"):
        backend.run_forecast("2026Q5", data_dir=data, today=TODAY)

    (data / "actuals.csv").unlink()
    with pytest.raises(FileNotFoundError):
        backend.run_forecast("2026Q4", data_dir=data, today=TODAY)

    shutil.copy(ALT_DIR / "data" / "actuals.csv", data / "actuals.csv")
    (data / "transcripts" / "2026Q3.txt").write_bytes("한글 컨콜".encode("cp949"))
    with pytest.raises(ValueError, match="컨콜 파일 인코딩 오류: 2026Q3.txt"):
        backend.run_forecast("2026Q4", data_dir=data, today=TODAY)


def test_f05_run_forecast_with_missing_transcript_or_history(tmp_path, monkeypatch):
    data = _data_dir(tmp_path)
    (data / "transcripts" / "2026Q3.txt").unlink()
    calls = []
    original = llm_module._call_llm

    def spy(*args):
        calls.append(args[1])
        return original(*args)

    monkeypatch.setattr(llm_module, "USE_MOCK", True)
    monkeypatch.setattr(llm_module, "_call_llm", spy)
    current = backend.run_forecast("2026Q4", data_dir=data, today=TODAY)
    assert current["guidance"]["status"] == "empty_input"
    assert current["consistency"]["status"] == "판단불가"
    assert calls == [llm_module.BRIEF_MARKER]

    (data / "forecasts.csv").unlink()
    old = backend.run_forecast("2024Q2", data_dir=data, today=TODAY)
    assert old["status"] == "insufficient_history"
    assert old["llm"]["llm_status"] == "skipped"
    assert calls == [llm_module.BRIEF_MARKER, llm_module.GUIDANCE_MARKER]


def test_tq01_target_quarters_return_only_forecastable_by_default(tmp_path, monkeypatch):
    """C1-5t/C1-5: 기본 대상 분기 목록의 모든 분기는 run_forecast status가 ok여야 한다 (2024년 4개 분기 제외)."""
    data = _data_dir(tmp_path)
    monkeypatch.setattr(llm_module, "USE_MOCK", True)

    quarters = backend.list_target_quarters(data, today=date(2026, 12, 10))

    assert len(quarters) == 8
    assert quarters[0] == "2026Q4" and quarters[-1] == "2025Q1"
    assert not any(quarter.startswith("2024Q") for quarter in quarters)
    assert backend.default_target_quarter(data, today=date(2026, 12, 10)) == "2026Q4"
    for quarter in quarters:
        result = backend.run_forecast(quarter, data_dir=data, today=TODAY)
        assert result["status"] == "ok", f"{quarter}: {result['status']}"

    all_quarters = backend.list_target_quarters(data, today=date(2026, 12, 10), forecastable_only=False)
    assert len(all_quarters) == 12
    assert all_quarters[0] == "2026Q4" and all_quarters[-1] == "2024Q1"


def test_tq02_target_quarters_fall_back_to_current_quarter(tmp_path):
    assert backend.list_target_quarters(tmp_path, today=date(2026, 12, 10)) == ["2026Q4"]
    assert backend.default_target_quarter(tmp_path, today=date(2026, 12, 10)) == "2026Q4"


def test_tq03_target_quarters_fall_back_when_no_forecastable_or_actuals_unreadable(tmp_path):
    """예측 가능 분기가 0개이거나 actuals.csv를 읽을 수 없으면 전체 목록으로 안전 폴백한다."""
    data = _data_dir(tmp_path)
    # 1) actuals.csv를 3개 분기로 줄여 예측 가능 분기 0개 -> 전체 목록 폴백
    actuals_lines = (data / "actuals.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    (data / "actuals.csv").write_text("".join(actuals_lines[:4]), encoding="utf-8")
    fallback_zero = backend.list_target_quarters(data, today=date(2026, 12, 10))
    assert len(fallback_zero) == 12 and fallback_zero[0] == "2026Q4" and fallback_zero[-1] == "2024Q1"
    assert backend.default_target_quarter(data, today=date(2026, 12, 10)) == "2026Q4"

    # 2) actuals.csv 형식 오류(읽기 불가) -> 예외 없이 전체 목록 폴백
    (data / "actuals.csv").write_text("quarter,revenue_krw,announced_date\n2026Q1,52조,2026-04-23\n", encoding="utf-8")
    fallback_broken = backend.list_target_quarters(data, today=date(2026, 12, 10))
    assert len(fallback_broken) == 12 and fallback_broken[0] == "2026Q4" and fallback_broken[-1] == "2024Q1"
    assert backend.default_target_quarter(data, today=date(2026, 12, 10)) == "2026Q4"

    # 3) actuals.csv 삭제(파일 없음) -> 예외 없이 전체 목록 폴백
    (data / "actuals.csv").unlink()
    fallback_missing = backend.list_target_quarters(data, today=date(2026, 12, 10))
    assert len(fallback_missing) == 12 and fallback_missing[0] == "2026Q4" and fallback_missing[-1] == "2024Q1"
    assert backend.default_target_quarter(data, today=date(2026, 12, 10)) == "2026Q4"


def test_tq04_default_target_quarter_prefers_latest_forecastable_and_shares_helper(tmp_path, monkeypatch):
    """최근 분기에 환율이 없으면 그 직전 예측 가능 분기를 기본값으로 고르고, list/default가 판정을 공유한다."""
    data = _data_dir(tmp_path)
    fx = pd.read_csv(data / "fx.csv", dtype=str)
    fx.loc[fx["date"] < "2026-10-01"].to_csv(data / "fx.csv", index=False)

    calls = []
    real_estimate = backend.forecaster.estimate_revenue

    def spy_estimate(*args, **kwargs):
        calls.append(args[2])
        return real_estimate(*args, **kwargs)

    monkeypatch.setattr(backend.forecaster, "estimate_revenue", spy_estimate)
    quarters = backend.list_target_quarters(data, today=date(2026, 12, 10))
    after_list = len(calls)
    default = backend.default_target_quarter(data, today=date(2026, 12, 10))

    assert quarters[0] == "2026Q3" and "2026Q4" not in quarters
    assert default == "2026Q3"
    assert len(calls) == after_list  # default_target_quarter가 estimate_revenue를 다시 계산하지 않음


def test_tq05_quarter_reflected_months_text_formats_complete_months():
    def make_exports(month_regions):
        return pd.DataFrame(
            [{"ym": ym, "region": region, "export_usd": 100.0} for ym, region in month_regions]
        )

    one = make_exports([("2026-10", "이천시"), ("2026-10", "청주시"), ("2026-11", "이천시")])
    two = make_exports([("2026-10", "이천시"), ("2026-10", "청주시"), ("2026-11", "이천시"), ("2026-11", "청주시")])
    three = make_exports([
        ("2026-07", "이천시"), ("2026-07", "청주시"),
        ("2026-08", "이천시"), ("2026-08", "청주시"),
        ("2026-09", "이천시"), ("2026-09", "청주시"),
    ])
    gap = make_exports([("2026-10", "이천시"), ("2026-10", "청주시"), ("2026-12", "이천시"), ("2026-12", "청주시")])
    incomplete = make_exports([("2026-10", "이천시")])

    assert backend.quarter_reflected_months_text(one, "2026Q4") == "10월 반영"
    assert backend.quarter_reflected_months_text(two, "2026Q4") == "10~11월 반영"
    assert backend.quarter_reflected_months_text(three, "2026Q3") == "7~9월 반영"
    assert backend.quarter_reflected_months_text(gap, "2026Q4") == "10, 12월 반영"
    assert backend.quarter_reflected_months_text(incomplete, "2026Q4") == "-"
    assert backend.quarter_reflected_months_text(one, "2026Q5") == "-"
    assert backend.quarter_reflected_months_text(pd.DataFrame(columns=["ym", "region"]), "2026Q4") == "-"


def test_v01_display_helpers_format_values_and_empty_tables():
    exports = pd.DataFrame(
        [{"ym": "2026-10", "region": "이천시", "export_usd": 6e9, "collected_at": None}]
    )
    quarterly = pd.DataFrame([{"quarter": "2026Q4", "export_usd": 3.65e9, "months_available": 1, "fx_avg": 1450.0}])
    history = pd.DataFrame(
        [
            {
                "quarter": "2026Q4", "as_of": "2026-12-04", "estimate_krw": 104.6e12,
                "lower_krw": None, "upper_krw": None, "qoq_change_pct": None,
                "ratio_used": None, "months_available": 1, "status": "ok",
            },
            {
                "quarter": "2024Q1", "as_of": "2026-12-04", "estimate_krw": None,
                "lower_krw": None, "upper_krw": None, "qoq_change_pct": None,
                "ratio_used": None, "months_available": 3, "status": "insufficient_history",
            },
        ]
    )

    assert backend.exports_display_table(exports).loc[0, "수출(억 달러)"] == "60.00"
    shown_quarterly = backend.quarterly_display_table(quarterly)
    assert list(shown_quarterly.columns) == ["분기", "수출(억 달러)", "반영된 수출 개월", "평균 환율(원)"]
    assert shown_quarterly.loc[0, "분기"] == "2026년 4분기"
    assert shown_quarterly.loc[0, "평균 환율(원)"] == "1,450.00"
    shown_history = backend.history_display_table(history)
    assert list(shown_history.columns) == [
        "분기", "실행일", "알트 예상 매출(조 원)", "하한(조 원)", "상한(조 원)",
        "지난 분기 대비", "수출 대비 매출 배수", "반영된 수출 개월", "상태",
    ]
    assert shown_history.loc[0, "분기"] == "2026년 4분기"
    assert shown_history.loc[0, "알트 예상 매출(조 원)"] == "104.6"
    assert shown_history.loc[0, "하한(조 원)"] == "-"
    assert shown_history["상태"].tolist() == ["예측 완료", "과거 실적 부족"]
    assert not ({"ok", "insufficient_history", "no_data"} & set(shown_history["상태"]))
    assert backend.exports_display_table(exports.iloc[0:0]).empty


def test_v02_quarter_text_and_display_constants():
    assert backend.quarter_text("2026Q4") == "2026년 4분기"
    assert backend.quarter_text("2023Q1~2026Q2") == "2023년 1분기~2026년 2분기"
    assert backend.quarter_text("2026년 4분기") == "2026년 4분기"
    assert backend.quarter_text(None) == "-"
    assert backend.quarter_text("2026Q5") == "2026Q5"
    assert backend.quarter_text("２０２６Q4") == "２０２６Q4"
    assert backend.KIND_CONSENSUS == "증권가 예상 평균"
    assert backend.KIND_BROKER == "개별 증권사"
    assert backend.KIND_ALT == "알트 예상 매출"
    assert backend.REPORTS_NOTE_COLUMN == "유의 사항"
    assert backend.REPORTS_CHECKED_COLUMN == "확인"
    assert backend.CONSENSUS_SOURCE_LABEL == "FnGuide"
    assert backend.WIDE_BAND_PCTP == 30.0


def test_ck01_check_api_reports_failures_without_writing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(data_loader, "fetch_regional_exports", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("관세청 API 키가 없습니다")))
    monkeypatch.setattr(data_loader, "fetch_fx_rates", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("ECOS API 키가 없습니다")))

    result = backend.check_api(today=TODAY)

    assert result["customs_error"] == "관세청 API 키가 없습니다"
    assert result["fx_error"] == "ECOS API 키가 없습니다"
    assert result["customs_raw"] is None and result["fx"] is None
    assert not list(tmp_path.iterdir())


def test_rf01_refresh_continues_when_fx_fetch_fails(tmp_path, monkeypatch):
    raw = pd.DataFrame(
        [{"priodTitle": "2026.10", "sggNm": "경기도 이천시", "expUsdAmt": "100"}]
    )
    monkeypatch.setattr(data_loader, "fetch_fx_rates", lambda *args: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(data_loader, "fetch_regional_exports", lambda *args: raw)

    result = backend.refresh_data(tmp_path, today=TODAY, full=True)

    assert result["fx_added"] is None
    assert result["exports_added"] == 1
    assert any(message.startswith("[환율] 수집 실패") for message in result["warnings"])
    assert (tmp_path / "raw_exports_last.csv").exists()
    assert len(backend.read_exports(tmp_path)) == 1


def test_rf02_refresh_does_not_replace_exports_on_invalid_customs_data(tmp_path, monkeypatch):
    existing = pd.DataFrame(
        [{"ym": "2026-09", "region": "이천시", "hs_code": "854232", "export_usd": 1.0, "collected_at": "2026-10-01"}]
    )
    existing.to_csv(tmp_path / "exports.csv", index=False)
    before = (tmp_path / "exports.csv").read_bytes()
    monkeypatch.setattr(data_loader, "fetch_fx_rates", lambda *args: pd.DataFrame(columns=["date", "usdkrw"]))
    monkeypatch.setattr(data_loader, "fetch_regional_exports", lambda *args: pd.DataFrame({"unexpected": [1]}))

    with pytest.raises(ValueError, match="필수 열 누락"):
        backend.refresh_data(tmp_path, today=TODAY, full=True)

    assert (tmp_path / "exports.csv").read_bytes() == before


def test_rf03_refresh_requests_three_month_overlap(tmp_path, monkeypatch):
    data = _data_dir(tmp_path)
    requested = {}

    def fetch_fx(start, end):
        requested["fx"] = (start, end)
        return pd.DataFrame(columns=["date", "usdkrw"])

    def fetch_exports(start, end):
        requested["exports"] = (start, end)
        return pd.DataFrame(columns=["collected_at"])

    monkeypatch.setattr(data_loader, "fetch_fx_rates", fetch_fx)
    monkeypatch.setattr(data_loader, "fetch_regional_exports", fetch_exports)
    result = backend.refresh_data(data, today=TODAY)

    assert requested["exports"] == ("2026-08", "2026-12")
    assert result["exports_period"] == "2026-08~2026-12"


def test_cli01_backend_reports_invalid_quarter_to_user(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        sys, "argv",
        ["backend.py", "--no-refresh", "--quarter", "2026Q5", "--data-dir", str(tmp_path)],
    )

    backend.main()

    assert "[중단] 분기 형식 오류: 2026Q5" in capsys.readouterr().out
