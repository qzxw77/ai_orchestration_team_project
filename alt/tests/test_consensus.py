"""컨센서스 비교 테스트.

CS01~CS24는 feat/export-company-consensus-reports 브랜치에서 가져왔다 (금액은 가상 값).
CF는 FnGuide 엑셀 변환, CA는 실적 비교, CS30~CS39는 사후 검증, CS40은 저장소 데이터 회귀
(브랜치에서는 X01이었으나 리포트 종합의 수출 환산 테스트 X01과 겹쳐 CS40으로 옮김).
CW01~CW09는 머지 전 수정: 그래프 기간(이 분기가 FQ1인 기간), 자료 마지막 날 뒤 연장 없음, 기록 표 기간,
consensus.csv 한 번 읽기, 날짜 기준 시점 교차 확인.
저장소 data/는 고치지 않고 tmp_path를 data_dir로 쓴다.
"""

import copy
import math
import os

import pandas as pd
import pytest

import backend
from hynix_nowcast import data_loader, forecaster, llm_module, preprocess

ALT_DIR = backend.Path(backend.__file__).resolve().parent

HEADER = "quarter,consensus_date,consensus_revenue_krw,source,source_url,recorded_by,checked_by\n"
ROW_1120 = "2026Q4,2026-11-20,113000000000000,FnGuide,,user_a,user_b\n"
ROW_1128 = '2026Q4,2026-11-28,"115,000,000,000,000",FnGuide,https://comp.fnguide.com/,user_a,user_b\n'
FC = {"quarter": "2026Q4", "status": "ok", "estimate_krw": 120.8e12, "lower_krw": 99.2e12, "upper_krw": 142.3e12}
BAND = 43.1 / 120.8 * 100


def _write(path, text, encoding="utf-8"):
    path.write_text(text, encoding=encoding)
    return str(path)


@pytest.fixture
def ok_csv(tmp_path):
    return _write(tmp_path / "consensus.csv", HEADER + ROW_1120 + "\n" + ROW_1128)


def _consensus(value, status="ok"):
    return {"quarter": "2026Q4", "status": status, "consensus_revenue_krw": value,
            "consensus_date": "2026-11-28", "source": "FnGuide", "source_url": None}


# --- load_consensus -------------------------------------------------------------
def test_cs01_load_ok(ok_csv):
    table = data_loader.load_consensus(ok_csv)
    assert list(table.columns) == list(data_loader.CONSENSUS_COLUMNS)
    assert len(table) == 2 and list(table.index) == [0, 1]
    assert table["consensus_revenue_krw"].dtype == "float64"
    assert table["consensus_revenue_krw"].tolist() == [1.13e14, 1.15e14]
    assert table["consensus_date"].tolist() == ["2026-11-20", "2026-11-28"]
    assert table.loc[0, "source_url"] == ""


def test_cs02_header_only(tmp_path):
    table = data_loader.load_consensus(_write(tmp_path / "consensus.csv", HEADER))
    assert len(table) == 0 and len(table.columns) == 7
    assert table["consensus_revenue_krw"].dtype == "float64"


def test_cs03_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        data_loader.load_consensus(str(tmp_path / "consensus.csv"))


def test_cs04_cp949(tmp_path):
    path = _write(tmp_path / "consensus.csv", HEADER + "2026Q4,2026-11-20,113000000000000,에프앤가이드,,가,나\n", "cp949")
    with pytest.raises(ValueError, match=r"^consensus.csv 인코딩 오류:"):
        data_loader.load_consensus(path)


def test_cs05_missing_column(tmp_path):
    text = HEADER.replace("source,", "") + "2026Q4,2026-11-20,113000000000000,,user_a,user_b\n"
    with pytest.raises(ValueError, match=r"^consensus.csv 필수 열 누락: source$"):
        data_loader.load_consensus(_write(tmp_path / "consensus.csv", text))


def test_cs06_extra_column(tmp_path):
    text = HEADER.strip() + ",memo\n" + ROW_1120.strip() + ",x\n"
    with pytest.raises(ValueError, match=r"^consensus.csv 허용되지 않은 열: memo"):
        data_loader.load_consensus(_write(tmp_path / "consensus.csv", text))


def test_cs07_collects_errors(tmp_path):
    text = (
        HEADER
        + "2026Q5,2026-11-20,113000000000000,FnGuide,,a,b\n"
        + "2026Q4,2026-02-30,113000000000000,FnGuide,,a,b\n"
        + "2026Q4,2026-11-21,115,FnGuide,,a,b\n"
    )
    with pytest.raises(ValueError) as info:
        data_loader.load_consensus(_write(tmp_path / "consensus.csv", text))
    message = str(info.value)
    assert message.startswith("consensus.csv 형식 오류:")
    for part in ("2행 quarter", "3행 consensus_date", "4행 consensus_revenue_krw"):
        assert part in message
    assert message.count("; ") >= 2


def test_cs08_two_person_check(tmp_path):
    text = HEADER + "2026Q4,2026-11-20,113000000000000,FnGuide,,a,a\n" + "2026Q4,2026-11-21,113000000000000,FnGuide,,,b\n"
    with pytest.raises(ValueError) as info:
        data_loader.load_consensus(_write(tmp_path / "consensus.csv", text))
    assert str(info.value).startswith("consensus.csv 형식 오류:")
    assert "2행 checked_by" in str(info.value) and "3행 recorded_by" in str(info.value)


def test_cs09_url_scheme(tmp_path):
    text = (
        HEADER
        + "2026Q4,2026-11-20,113000000000000,FnGuide,javascript:alert(1),a,b\n"
        + "2026Q4,2026-11-21,113000000000000,FnGuide,ftp://x,a,b\n"
    )
    with pytest.raises(ValueError) as info:
        data_loader.load_consensus(_write(tmp_path / "consensus.csv", text))
    assert str(info.value).startswith("consensus.csv 형식 오류:")
    assert "2행 source_url" in str(info.value) and "3행 source_url" in str(info.value)


def test_cs10_duplicate(tmp_path):
    with pytest.raises(ValueError, match=r"^consensus.csv 중복: 2026Q4 2026-11-28"):
        data_loader.load_consensus(_write(tmp_path / "consensus.csv", HEADER + ROW_1128 + ROW_1128))


# --- select_consensus -----------------------------------------------------------
def test_cs11_select_latest(ok_csv):
    result = preprocess.select_consensus(data_loader.load_consensus(ok_csv), "2026Q4", "2026-12-03")
    assert set(result) == {"quarter", "status", "consensus_revenue_krw", "consensus_date", "source", "source_url"}
    assert result["status"] == "ok" and result["consensus_date"] == "2026-11-28"
    assert type(result["consensus_revenue_krw"]) is float and result["consensus_revenue_krw"] == 1.15e14
    assert result["source"] == "FnGuide" and result["source_url"] == "https://comp.fnguide.com/"


@pytest.mark.parametrize(
    "as_of, expected", [("2026-11-28", "2026-11-28"), ("2026-11-27", "2026-11-20"), ("2026-11-19", None)]
)
def test_cs12_as_of_boundary(ok_csv, as_of, expected):
    result = preprocess.select_consensus(data_loader.load_consensus(ok_csv), "2026Q4", as_of)
    assert result["consensus_date"] == expected
    assert result["status"] == ("ok" if expected else "no_consensus")


def test_cs13_no_record(ok_csv, tmp_path):
    table = data_loader.load_consensus(ok_csv)
    for frame, quarter in ((table, "2026Q3"), (table.iloc[0:0], "2026Q4")):
        result = preprocess.select_consensus(frame, quarter, "2026-12-03")
        assert result["status"] == "no_consensus"
        assert all(result[key] is None for key in ("consensus_revenue_krw", "consensus_date", "source", "source_url"))


def test_cs14_bad_inputs_and_blank_url(ok_csv):
    table = data_loader.load_consensus(ok_csv)
    assert preprocess.select_consensus(table, "2026-Q4", "2026-12-03")["status"] == "no_consensus"
    assert preprocess.select_consensus(table, "2026Q4", "20261203")["status"] == "no_consensus"
    assert preprocess.select_consensus(table, "2026Q4", "2026-11-25")["source_url"] is None


# --- compare_consensus ----------------------------------------------------------
def test_cs15_in_line():
    result = forecaster.compare_consensus(FC, _consensus(115e12))
    assert result["status"] == "ok" and result["verdict"] == "부합"
    assert result["gap_pct"] == pytest.approx(5.0435, abs=1e-4)
    assert result["band_width_pctp"] == pytest.approx(BAND, rel=1e-6)
    assert result["wide_band"] is True


@pytest.mark.parametrize("value", [99.2e12, 142.3e12])
def test_cs16_boundaries_are_in_line(value):
    assert forecaster.compare_consensus(FC, _consensus(value))["verdict"] == "부합"


def test_cs17_above_and_below():
    above = forecaster.compare_consensus(FC, _consensus(95e12))
    below = forecaster.compare_consensus(FC, _consensus(145e12))
    assert above["verdict"] == "상회 전망" and above["gap_pct"] == pytest.approx(27.158, abs=1e-3)
    assert below["verdict"] == "하회 전망" and below["gap_pct"] == pytest.approx(-16.690, abs=1e-3)


@pytest.mark.parametrize(
    "forecast",
    [{**FC, "status": "no_data"}, {**FC, "status": "insufficient_history"}, {**FC, "lower_krw": 130e12}],
)
def test_cs18_no_forecast(forecast):
    result = forecaster.compare_consensus(forecast, _consensus(115e12))
    assert result == {"status": "no_forecast", "verdict": "비교 불가", "gap_pct": None,
                      "band_width_pctp": None, "wide_band": False}


def test_cs19_wide_band_threshold():
    base = {"quarter": "2026Q4", "status": "ok", "estimate_krw": 1e14, "lower_krw": 8.5e13}
    assert forecaster.compare_consensus({**base, "upper_krw": 1.15e14}, _consensus(1e14))["wide_band"] is False
    assert forecaster.compare_consensus({**base, "upper_krw": 1.1501e14}, _consensus(1e14))["wide_band"] is True


@pytest.mark.parametrize("consensus", [_consensus(115e12, "no_consensus"), _consensus(None), _consensus(0)])
def test_cs20_no_consensus(consensus):
    result = forecaster.compare_consensus(FC, consensus)
    assert result["status"] == "no_consensus" and result["verdict"] == "비교 불가"
    assert result["band_width_pctp"] == pytest.approx(BAND, rel=1e-6)


@pytest.mark.parametrize(
    "forecast, consensus",
    [
        (None, None),
        ({}, {}),
        ({**FC, "estimate_krw": True}, _consensus(115e12)),
        ({**FC, "estimate_krw": math.nan}, _consensus(115e12)),
        (FC, _consensus(math.inf)),
        (FC, _consensus("115")),
    ],
)
def test_cs21_bad_values(forecast, consensus):
    assert forecaster.compare_consensus(forecast, consensus)["verdict"] == "비교 불가"


def test_cs22_contract():
    forecast, consensus = copy.deepcopy(FC), _consensus(115e12)
    before = (copy.deepcopy(forecast), copy.deepcopy(consensus))
    first = forecaster.compare_consensus(forecast, consensus)
    second = forecaster.compare_consensus(forecast, consensus)
    assert set(first) == {"status", "verdict", "gap_pct", "band_width_pctp", "wide_band"}
    assert all(type(value) in (str, float, bool) for value in first.values())
    assert (forecast, consensus) == before and first is not second


# --- run_consensus, consensus_display_table ------------------------------------
def test_cs23_run_consensus(tmp_path):
    _write(tmp_path / "consensus.csv", HEADER + ROW_1120 + ROW_1128 + "2026Q4,2026-12-05,120000000000000,FnGuide,,a,b\n")
    view = backend.run_consensus(FC, "2026-12-03", tmp_path)
    facts = view["facts"]
    assert len(facts) == 11 and facts["timepoint"] == "-" and facts["actual_error"] == "-"
    assert view["actual"]["status"] == "no_actual"
    assert facts["estimate"] == "120.8조 원" and facts["range"] == "99.2~142.3조 원"
    assert facts["consensus"] == "115.0조 원" and facts["gap"] == "+5.0%"
    assert facts["band_width"] == "35.7%" and facts["verdict"] == "부합"
    assert view["history"]["consensus_date"].tolist() == ["2026-11-20", "2026-11-28"]
    table = backend.consensus_display_table(view["history"])
    assert list(table.columns) == ["기준일", "증권가 예상 평균(조 원)", "출처"]
    assert set(table["출처"]) == {backend.CONSENSUS_SOURCE_LABEL}


def test_cs24_errors_and_no_side_effects(tmp_path, monkeypatch):
    with pytest.raises(FileNotFoundError):
        backend.run_consensus(FC, "2026-12-03", tmp_path)
    path = tmp_path / "consensus.csv"
    _write(path, HEADER + "2026Q5,2026-11-20,113000000000000,FnGuide,,a,b\n")
    with pytest.raises(ValueError, match=r"^consensus.csv 형식 오류:"):
        backend.run_consensus(FC, "2026-12-03", tmp_path)

    def fail(*args, **kwargs):
        raise AssertionError("LLM을 부르면 안 됩니다")

    monkeypatch.setattr(llm_module, "_call_llm", fail)
    _write(path, HEADER + ROW_1120 + ROW_1128)
    mtime = os.stat(path).st_mtime_ns
    backend.run_consensus(FC, "2026-12-03", tmp_path)
    assert os.stat(path).st_mtime_ns == mtime
    assert sorted(item.name for item in tmp_path.iterdir()) == ["consensus.csv"]


# --- FnGuide 엑셀 변환 (CF) -------------------------------------------------------
ACTUALS = pd.DataFrame(
    {
        "quarter": ["2025Q2", "2025Q3", "2025Q4"],
        "revenue_krw": [22.2e12, 24.4e12, 32.8e12],
        "announced_date": ["2025-07-24", "2025-10-29", "2026-01-28"],
    }
)


def _raw(rows):
    return pd.DataFrame(rows, columns=list(data_loader.FNGUIDE_RAW_COLUMNS))


def _write_fnguide_excel(path, rows, period_row=("FQ1", "FQ2", "FQ3", "FQ4")):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    sheet = book.active
    for _ in range(12):
        sheet.append(["설정", None, None, None, None])
    sheet.append(["아이템명"] + ["매출액(억원)"] * 4)
    sheet.append(["집계주기"] + list(period_row))
    for row in rows:
        sheet.append(list(row))
    book.save(path)
    return str(path)


def test_cf01_load_fnguide_excel(tmp_path):
    from datetime import datetime

    path = _write_fnguide_excel(tmp_path / "fn.xlsx", [
        (datetime(2025, 10, 27), None, None, None, None),
        (datetime(2025, 10, 28), 243821.0, 290000.5, 310000.0, 330000.0),
    ])
    table = data_loader.load_fnguide_excel(path)
    assert list(table.columns) == list(data_loader.FNGUIDE_RAW_COLUMNS)
    assert table["date"].tolist() == ["2025-10-27", "2025-10-28"]
    assert math.isnan(table.loc[0, "fq1"]) and table.loc[1, "fq2"] == 290000.5


def test_cf01b_bad_header(tmp_path):
    path = _write_fnguide_excel(tmp_path / "fn.xlsx", [], period_row=("FY1", "FQ2", "FQ3", "FQ4"))
    with pytest.raises(ValueError, match=r"^FnGuide 엑셀 형식 오류"):
        data_loader.load_fnguide_excel(path)
    with pytest.raises(FileNotFoundError):
        data_loader.load_fnguide_excel(str(tmp_path / "none.xlsx"))


def test_cf02_rollover_on_announcement_day():
    raw = _raw([("2025-10-28", 243821.0, 1, 1, 1), ("2025-10-29", 305000.0, 1, 1, 1)])
    table = preprocess.map_consensus_quarters(raw, ACTUALS)
    fq1 = table.loc[table["source"] == "FnGuide 분기 컨센서스 FQ1"]
    assert fq1.set_index("consensus_date")["quarter"].to_dict() == {"2025-10-28": "2025Q3", "2025-10-29": "2025Q4"}


def test_cf03_horizons_cross_year():
    table = preprocess.map_consensus_quarters(_raw([("2025-11-03", 1.0, 2.0, 3.0, 4.0)]), ACTUALS)
    assert table.sort_values("consensus_revenue_krw")["quarter"].tolist() == ["2025Q4", "2026Q1", "2026Q2", "2026Q3"]


def test_cf04_units_blank_and_keys():
    raw = _raw([("2025-11-03", 305000.12, None, 3.0, None), ("2025-11-04", None, None, None, None)])
    table = preprocess.map_consensus_quarters(raw, ACTUALS, start="2025-11-01", end="2025-11-30")
    assert list(table.columns) == list(data_loader.CONSENSUS_COLUMNS)
    assert len(table) == 2 and not table.duplicated(["quarter", "consensus_date"]).any()
    assert table.loc[table["quarter"] == "2025Q4", "consensus_revenue_krw"].iloc[0] == 30_500_012_000_000.0
    assert set(table["recorded_by"]) == {"convert_fnguide.py"} and set(table["checked_by"]) == {"확인필요"}


def test_cf05_guard_missing_actuals():
    # 2026Q1 실적(2026-04-23 발표)이 actuals에 없는데 2026-06-15 값이 있으면 매핑이 한 분기 밀린다
    with pytest.raises(ValueError, match=r"^actuals.csv 갱신 필요: 2026Q1"):
        preprocess.map_consensus_quarters(_raw([("2026-06-15", 1.0, 2.0, 3.0, 4.0)]), ACTUALS)
    with pytest.raises(ValueError, match=r"^actuals.csv 갱신 필요"):
        preprocess.map_consensus_quarters(_raw([("2025-07-01", 1.0, 2.0, 3.0, 4.0)]), ACTUALS)
    # 분기 종료 60일 안쪽(실적 발표 전)은 정상
    assert len(preprocess.map_consensus_quarters(_raw([("2026-03-01", 1.0, 2.0, 3.0, 4.0)]), ACTUALS)) == 4


def test_cf06_convert_roundtrip(tmp_path):
    import convert_fnguide

    from datetime import datetime

    excel = _write_fnguide_excel(tmp_path / "fn.xlsx", [
        (datetime(2025, 12, 1), 305000.0, 330000.0, 350000.0, 360000.0),
        (datetime(2025, 12, 2), 306000.0, 331000.0, 351000.0, 361000.0),
    ])
    actuals = tmp_path / "actuals.csv"
    ACTUALS.to_csv(actuals, index=False)
    summary = convert_fnguide.convert(excel, tmp_path / "out" / "consensus.csv", actuals, None, None)
    assert summary["rows"] == 8 and summary["quarters"] == 4
    table = data_loader.load_consensus(summary["out"])
    assert table["consensus_revenue_krw"].max() == 36_100_000_000_000.0
    assert set(table["checked_by"]) == {"확인필요"}


def test_cf07_convert_checked_by(tmp_path):
    import convert_fnguide

    from datetime import datetime

    excel = _write_fnguide_excel(tmp_path / "fn.xlsx", [(datetime(2025, 12, 1), 305000.0, 330000.0, 350000.0, 360000.0)])
    actuals = tmp_path / "actuals.csv"
    ACTUALS.to_csv(actuals, index=False)
    out = tmp_path / "consensus.csv"
    summary = convert_fnguide.convert(excel, out, actuals, None, None, checked_by=" SDH ")
    assert set(data_loader.load_consensus(summary["out"])["checked_by"]) == {"SDH"}
    for bad in ("", "  ", "A,B", 'A"B', "A\nB"):
        with pytest.raises(ValueError, match="확인자 형식 오류"):
            convert_fnguide.convert(excel, out, actuals, None, None, checked_by=bad)


# --- compare_actual (CA) ---------------------------------------------------------
@pytest.mark.parametrize(
    "revenue, position", [(120.8e12, "범위 안"), (150e12, "범위 위"), (90e12, "범위 아래"), (142.3e12, "범위 안")]
)
def test_ca01_positions(revenue, position):
    result = forecaster.compare_actual(FC, {"quarter": "2026Q4", "revenue_krw": revenue})
    assert result["status"] == "ok" and result["position"] == position
    assert result["error_pct"] == pytest.approx((120.8e12 / revenue - 1) * 100)
    assert set(result) == {"status", "actual_krw", "error_pct", "position"}


@pytest.mark.parametrize(
    "forecast, actual, status",
    [
        (FC, None, "no_actual"),
        (FC, {"quarter": "2026Q3", "revenue_krw": 100e12}, "no_actual"),
        (FC, {"quarter": "2026Q4", "revenue_krw": math.nan}, "no_actual"),
        ({**FC, "status": "no_data"}, {"quarter": "2026Q4", "revenue_krw": 100e12}, "no_forecast"),
        (None, None, "no_forecast"),
    ],
)
def test_ca02_unavailable(forecast, actual, status):
    result = forecaster.compare_actual(forecast, actual)
    assert result["status"] == status and result["position"] is None and result["error_pct"] is None


# --- 사후 검증 (CS30~) -------------------------------------------------------------
@pytest.mark.parametrize(
    "actual, expected", [(105.3, "부합"), (94.7, "부합"), (105.4, "상회"), (94.6, "하회"), (100.0, "부합")]
)
def test_cs30_classify_surprise(actual, expected):
    assert forecaster.classify_surprise(actual * 1e12, 100e12) == expected
    assert forecaster.classify_surprise(None, 100e12) is None and forecaster.classify_surprise(1e12, 0) is None


@pytest.mark.parametrize(
    "quarter, expected", [("2025Q4", "2026-01-16"), ("2026Q1", "2026-04-16"), ("2023Q3", "2023-10-16")]
)
def test_cs31_t3_date(quarter, expected):
    assert backend.t3_date(quarter) == expected


def test_cs31b_timepoint_label():
    assert [forecaster.timepoint_label(m) for m in (0, 1, 2, 3, True, "3")] == [None, "t1", "t2", "t3", None, None]


@pytest.fixture(scope="module")
def sample_result(tmp_path_factory):
    """저장소 actuals.csv, fx.csv와 samples/exports_normal.csv로 예측 결과를 만든다 (저장소 data/는 그대로)."""
    import shutil
    from datetime import date

    data_dir = tmp_path_factory.mktemp("data")
    for name in ("actuals.csv", "fx.csv", "consensus.csv"):
        shutil.copy(ALT_DIR / "data" / name, data_dir / name)
    raw = backend.read_uploaded_csv(str(ALT_DIR / "samples" / "exports_normal.csv"))
    backend.import_exports(raw, data_dir, today=date(2026, 12, 4))
    result = backend.run_forecast("2026Q4", data_dir, today=date(2026, 12, 4))
    return result, data_dir


def test_cs32_t3_consensus_is_strictly_before_t3(sample_result):
    result, data_dir = sample_result
    track = backend.quarter_track_table(result, data_dir)
    table = data_loader.load_consensus(str(data_dir / "consensus.csv"))
    for record in track.loc[track["actual_trillion"].notna()].to_dict("records"):
        rows = table.loc[(table["quarter"] == record["quarter"]) & (table["consensus_date"] < record["t3_date"])]
        assert record["consensus_trillion"] == pytest.approx(rows["consensus_revenue_krw"].iloc[-1] / 1e12)


def test_cs33_track_and_summary(sample_result):
    result, data_dir = sample_result
    track = backend.quarter_track_table(result, data_dir)
    assert list(track.columns) == list(backend.TRACK_COLUMNS)
    last = track.iloc[-1]
    assert last["quarter"] == "2026Q4" and math.isnan(last["actual_trillion"]) and last["hit"] is None
    scored = track.loc[track["hit"].notna()]
    assert len(scored) >= 3
    for record in scored.to_dict("records"):
        assert record["hit"] == (forecaster.VERDICT_TO_SURPRISE[record["verdict"]] == record["surprise"])
        assert record["lower_trillion"] <= record["alt_trillion"] <= record["upper_trillion"]
    assert last["stage"] == "현재" and last["basis_date"] == result["as_of"]
    assert last["timepoint"] == forecaster.timepoint_label(result["forecast"]["months_available"])
    assert set(track.iloc[:-1]["stage"]) == {"t3"} and (track.iloc[:-1]["basis_date"] == track.iloc[:-1]["t3_date"]).all()
    in_period = scored.loc[(scored["quarter"] >= "2023Q1") & (scored["quarter"] <= "2026Q2")]
    summary = backend.track_summary(track)
    assert summary["eval_period"] == "2023Q1~2026Q2" and summary["eval_total"] == 14
    assert summary["scored"] == len(in_period) < len(scored)  # 2026Q3은 평가 기간 밖
    assert summary["alt_hits"] == int(in_period["hit"].sum())
    assert summary["baseline_hits"] == int((in_period["surprise"] == "부합").sum())
    shown = backend.track_display_table(track)
    assert list(shown.columns) == [
        "분기", "기준 시점", "실제 매출(조 원)", "알트 예상(범위, 조 원)", "증권가 예상(조 원)", "알트 판정", "적중"
    ]
    assert "실적 서프라이즈" not in shown.columns
    assert shown["분기"].iloc[0].endswith("분기") and "Q" not in shown["분기"].iloc[0]
    assert shown["기준 시점"].iloc[0].startswith("3개월 반영 ")
    assert shown["기준 시점"].iloc[-1].startswith("현재 예상 ") and "개월 반영)" in shown["기준 시점"].iloc[-1]
    assert not any(code in " ".join(shown["기준 시점"]) for code in ("t1", "t2", "t3"))
    assert set(shown["알트 판정"]) <= set(backend.VERDICT_LABELS.values()) | {"-"}
    assert len(shown) == len(track)
    long = backend.track_chart_long(track)
    assert list(long.columns) == ["quarter", "series", "stage", "stage_label", "trillion", "lower", "upper"]
    assert set(long["stage"]) == {"t3", "현재"}
    assert set(long["stage_label"]) == set(backend.TRACK_STAGE_LABELS.values())
    assert set(long["series"]) == {"실제 매출", "알트 예상 매출", "증권가 예상 평균"}


def test_cs34_run_consensus_never_reads_future(sample_result):
    result, data_dir = sample_result
    view = backend.run_consensus(result["forecast"], "2026-06-30", data_dir, actuals=result["actuals"])
    assert view["consensus"]["consensus_date"] <= "2026-06-30"
    assert (view["history"]["consensus_date"] <= "2026-06-30").all()
    assert view["timepoint"] == forecaster.timepoint_label(result["forecast"]["months_available"])


def test_cs35_past_quarter_compares_actual(sample_result):
    from datetime import date

    _, data_dir = sample_result
    past = backend.run_forecast("2026Q3", data_dir, today=date(2026, 12, 4))
    view = backend.run_consensus(past["forecast"], past["as_of"], data_dir, actuals=past["actuals"])
    assert view["actual"]["status"] == "ok" and view["actual"]["actual_krw"] == 104_615_483_000_000.0
    assert view["consensus"]["consensus_date"] < "2026-10-28"  # 발표일에 FQ1이 다음 분기로 넘어간다


# --- 저장소 데이터 회귀 (CS40, 브랜치의 X01) -----------------------------------------------
# 팀 검증 기준 문서의 컨센서스 t3 값(조 원, 소수 둘째 자리)과 평균 오차 5.3%
DOC_T3_CONSENSUS = {
    "2023Q1": 4.89, "2023Q2": 6.19, "2023Q3": 8.05, "2023Q4": 10.39, "2024Q1": 12.09, "2024Q2": 16.17,
    "2024Q3": 18.04, "2024Q4": 19.65, "2025Q1": 17.21, "2025Q2": 20.46, "2025Q3": 24.38, "2025Q4": 30.52,
    "2026Q1": 50.13, "2026Q2": 83.93,
}


def test_cs40_repo_consensus_matches_validation_doc():
    data_dir = ALT_DIR / "data"
    table = data_loader.load_consensus(str(data_dir / "consensus.csv"))
    actuals = data_loader.load_actuals(str(data_dir / "actuals.csv")).set_index("quarter")["revenue_krw"]
    errors = []
    for quarter, expected in DOC_T3_CONSENSUS.items():
        rows = table.loc[(table["quarter"] == quarter) & (table["consensus_date"] < backend.t3_date(quarter))]
        value = rows["consensus_revenue_krw"].iloc[-1]
        assert round(value / 1e12, 2) == expected, quarter
        errors.append(abs(value - actuals[quarter]) / actuals[quarter] * 100)
    assert round(sum(errors) / len(errors), 1) == 5.3


def test_cs36_timeline_keeps_reports_branch_signature(sample_result):
    """consensus_timeline_table은 리포트 브랜치와 같은 3인자 시그니처를 지킨다 (합칠 때 리포트 화면이 깨지지 않게)."""
    result, data_dir = sample_result
    view = backend.run_consensus(result["forecast"], result["as_of"], data_dir)
    reports_view = {"table": pd.DataFrame(
        {"broker": ["A증권"], "published_date": ["2026-11-10"], "report_revenue_krw": [125e12]}
    )}
    table = backend.consensus_timeline_table(view, reports_view, result)
    assert list(table.columns) == ["kind", "name", "date", "revenue_trillion"]
    assert set(table["kind"]) == {backend.KIND_CONSENSUS, backend.KIND_BROKER, backend.KIND_ALT}
    assert set(backend.consensus_timeline_table(view, None, result)["kind"]) == {
        backend.KIND_CONSENSUS, backend.KIND_ALT
    }
    assert not ({"매출 컨센서스", "알트 추정"} & (set(table["kind"]) | set(table["name"])))


def test_cs37_track_summary_counts_only_eval_period():
    rows = []
    for quarter, hit, surprise in [("2022Q4", True, "부합"), ("2023Q1", True, "상회"), ("2026Q2", False, "부합"),
                                   ("2026Q3", True, "부합"), ("2026Q4", None, None)]:
        rows.append({"quarter": quarter, "hit": hit, "surprise": surprise})
    summary = backend.track_summary(pd.DataFrame(rows))
    assert (summary["scored"], summary["alt_hits"], summary["baseline_hits"]) == (2, 1, 1)
    assert summary["quarters"] == "2023Q1~2026Q2"
    assert backend.track_summary(pd.DataFrame(columns=["quarter", "hit", "surprise"]))["scored"] == 0


def test_cs38_refresh_start_month_is_validated(tmp_path):
    with pytest.raises(ValueError, match="수집 시작 달 형식 오류"):
        backend.refresh_data(tmp_path, start_ym="2021-1")


def test_cs39_refresh_uses_start_month(tmp_path, monkeypatch):
    calls = {}

    def fake_fx(start, end):
        calls["fx"] = start
        raise RuntimeError("테스트")

    def fake_exports(start, end):
        calls["exports"] = start
        raise RuntimeError("테스트")

    monkeypatch.setattr(data_loader, "fetch_fx_rates", fake_fx)
    monkeypatch.setattr(data_loader, "fetch_regional_exports", fake_exports)
    from datetime import date

    backend.refresh_data(tmp_path, today=date(2026, 12, 4), full=True, start_ym="2021-01")
    assert calls == {"fx": "2021-01-01", "exports": "2021-01"}
    backend.refresh_data(tmp_path, today=date(2026, 12, 4), full=True)
    assert calls == {"fx": backend.COLLECT_START_DATE, "exports": backend.COLLECT_START_YM}


# --- 머지 전 수정: 그래프 기간, 연장 없음, 기록 표, 한 번 읽기, 시점 교차 확인 (CW01~CW09) ----------------
def _view_and_result(sample_result, quarter="2026Q4"):
    from datetime import date

    result, data_dir = sample_result
    if quarter != result["target_quarter"]:
        result = backend.run_forecast(quarter, data_dir, today=date(2026, 12, 4))
    view = backend.run_consensus(result["forecast"], result["as_of"], data_dir, actuals=result["actuals"])
    return view, result, data_dir


def test_cw01_window_current_quarter(sample_result):
    """진행 중인 분기: 직전 분기 실적 발표일(2026-10-28)부터 예측 실행일까지, 자료는 11-18까지 16개 점."""
    view, result, _ = _view_and_result(sample_result)
    window = backend.consensus_window(view, result)
    assert (window["start"], window["end"]) == ("2026-10-28", "2026-12-04")
    assert window["start_basis"] == backend.WINDOW_BASIS_PREVIOUS and window["posthoc"] is False
    assert (window["last_data_date"], window["points"]) == ("2026-11-18", 16)
    assert any("증권가 예상 자료 마지막 날 2026-11-18" in note and "이후 자료 반영 전" in note for note in window["notes"])
    assert all("convert_fnguide" not in note and "엑셀" not in note for note in window["notes"])
    assert len(view["history"]) > window["points"]  # run_consensus의 history는 자르지 않는다 (FQ4~FQ1 전체)


def test_cw02_window_announced_quarter(sample_result):
    """실적이 발표된 분기: 발표 전날까지, 알트 가로선 이름에 POSTHOC_NOTE('실적 발표 뒤 다시 계산')."""
    view, result, _ = _view_and_result(sample_result, "2026Q3")
    window = backend.consensus_window(view, result)
    assert (window["start"], window["end"]) == ("2026-07-29", "2026-10-27")
    assert window["announced_date"] == "2026-10-28" and window["posthoc"] is True
    assert (window["last_data_date"], window["points"]) == ("2026-10-27", 60)
    assert backend.POSTHOC_NOTE == "실적 발표 뒤 다시 계산"
    assert any("실적 발표(2026-10-28) 전날까지 표시, 알트 값은 실적 발표 뒤 다시 계산한 값" in note for note in window["notes"])
    timeline = backend.consensus_timeline_table(view, None, result)
    alt_rows = timeline.loc[timeline["kind"] == backend.KIND_ALT]
    assert alt_rows["date"].tolist() == ["2026-07-29", "2026-10-27"]
    assert set(alt_rows["name"]) == {f"{backend.KIND_ALT} ({backend.POSTHOC_NOTE})"}


def test_cw03_window_without_previous_announcement(sample_result):
    """직전 분기 발표일이 actuals에 없으면 분기 첫날부터 보여 주고 안내한다."""
    view, result, _ = _view_and_result(sample_result)
    trimmed = {**result, "actuals": result["actuals"].loc[result["actuals"]["quarter"] != "2026Q3"]}
    window = backend.consensus_window(view, trimmed)
    assert window["start"] == "2026-10-01" and window["start_basis"] == backend.WINDOW_BASIS_QUARTER_START
    assert any("2026년 3분기" in note and "실적 발표일 자료 없음" in note for note in window["notes"])
    assert all("actuals.csv" not in note for note in window["notes"])
    none = backend.consensus_window(view, None)  # 예측 결과가 없어도 분기 첫날로 동작
    assert none["start"] == "2026-10-01" and none["end"] == "2026-12-04"


def test_cw04_no_extension_after_last_data(sample_result):
    """컨센서스 선은 자료 마지막 날에서 끝난다 (예측 실행일까지 평평한 선을 잇지 않음)."""
    view, result, _ = _view_and_result(sample_result)
    timeline = backend.consensus_timeline_table(view, None, result)
    consensus = timeline.loc[timeline["kind"] == backend.KIND_CONSENSUS]
    assert consensus["date"].max() == "2026-11-18" < result["as_of"]
    assert consensus["date"].min() == "2026-10-28" and len(consensus) == 16
    assert consensus["revenue_trillion"].between(116.3, 127.7).all()  # 기간 전체(FQ4~)는 48조부터라 축이 넓었다
    alt_rows = timeline.loc[timeline["kind"] == backend.KIND_ALT]
    assert alt_rows["date"].tolist() == ["2026-10-28", "2026-12-04"]


def test_cw05_reports_outside_window_stay_out_of_chart(sample_result):
    """기간 밖에 발간된 리포트는 그래프에 넣지 않는다 (리포트 표에는 남음)."""
    view, result, _ = _view_and_result(sample_result)
    reports_view = {"table": pd.DataFrame({
        "broker": ["A증권", "B증권"], "published_date": ["2026-10-20", "2026-11-10"],
        "report_revenue_krw": [118e12, 125e12],
    })}
    timeline = backend.consensus_timeline_table(view, reports_view, result)
    assert timeline.loc[timeline["kind"] == backend.KIND_BROKER, "name"].tolist() == ["B증권"]
    assert timeline["date"].is_monotonic_increasing


def test_cw06_record_table_uses_window(sample_result):
    """기록 표는 그래프와 같은 기간. 원래 history는 그대로 둔다."""
    view, result, _ = _view_and_result(sample_result)
    before = view["history"].copy()
    rows = backend.consensus_window_history(view, result)
    assert len(rows) == 16 and rows["consensus_date"].iloc[0] == "2026-10-28"
    pd.testing.assert_frame_equal(view["history"], before)
    shown = backend.consensus_display_table(rows)
    assert len(shown) == 16 and list(shown.columns) == ["기준일", "증권가 예상 평균(조 원)", "출처"]
    assert set(shown["출처"]) == {backend.CONSENSUS_SOURCE_LABEL}
    assert all("FQ1" not in value for value in shown["출처"])
    assert len(backend.consensus_window_history(None, result)) == 0


def test_cw07_consensus_file_read_once_per_content(tmp_path, monkeypatch):
    """consensus.csv는 내용이 같으면 한 번만 검증해 읽고, 내용이 바뀌면 다시 읽는다. 돌려준 표는 서로 독립."""
    _write(tmp_path / "consensus.csv", HEADER + ROW_1120)
    calls = []
    original = data_loader.load_consensus

    def counting(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(data_loader, "load_consensus", counting)
    first = backend.run_consensus(FC, "2026-12-03", tmp_path)
    first["history"].loc[0, "consensus_revenue_krw"] = 1.0  # 돌려받은 표를 고쳐도
    second = backend.run_consensus(FC, "2026-12-03", tmp_path)
    assert len(calls) == 1 and second["history"]["consensus_revenue_krw"].iloc[0] == 113e12
    _write(tmp_path / "consensus.csv", HEADER + ROW_1120 + ROW_1128)
    third = backend.run_consensus(FC, "2026-12-03", tmp_path)
    assert len(calls) == 2 and third["consensus"]["consensus_revenue_krw"] == 115e12
    with pytest.raises(FileNotFoundError):
        backend.run_consensus(FC, "2026-12-03", tmp_path / "none")


@pytest.mark.parametrize(
    "as_of, expected",
    [("2026-11-15", None), ("2026-11-16", "t1"), ("2026-12-15", "t1"), ("2026-12-16", "t2"),
     ("2027-01-15", "t2"), ("2027-01-16", "t3"), ("2026-13-01", None)],
)
def test_cw08_timepoint_by_date(as_of, expected):
    assert backend.timepoint_by_date("2026Q4", as_of) == expected


def test_cw08b_timepoint_note(tmp_path):
    assert "수출 CSV 갱신 확인" in backend._timepoint_note("t1", "t2", 1)
    assert backend._timepoint_note("t2", "t1", 2) is None  # 자료가 날짜보다 앞서면 안내하지 않는다
    assert backend._timepoint_note("t1", "t1", 1) is None
    assert backend._timepoint_note(None, None, 0) is None
    assert "0개월" in backend._timepoint_note(None, "t1", 0)
    _write(tmp_path / "consensus.csv", HEADER + ROW_1120)
    view = backend.run_consensus({**FC, "months_available": 1}, "2026-12-20", tmp_path)
    assert (view["timepoint"], view["timepoint_by_date"]) == ("t1", "t2")
    assert view["timepoint_note"] == "예측 실행일 기준으로는 수출 2개월 반영 시점인데 1개월만 반영됨 → 수출 CSV 갱신 확인"


def test_cw09_as_of_before_previous_announcement(sample_result):
    """예측 실행일이 직전 분기 발표 전이면 아직 FQ1이 아니므로 그래프를 그리지 않고 안내한다."""
    view, result, _ = _view_and_result(sample_result)
    early = {**view, "as_of": "2026-10-20"}
    window = backend.consensus_window(early, result)
    assert window["start"] > window["end"] and any("아직 추이 집계 시작 전" in note for note in window["notes"])
    assert all("FQ1" not in note for note in window["notes"])
    assert len(backend.consensus_timeline_table(early, None, result)) == 0


def test_cf08_convert_rejects_empty_conversion_result(tmp_path):
    import convert_fnguide
    from datetime import datetime

    excel = _write_fnguide_excel(tmp_path / "empty.xlsx", [(datetime(2025, 12, 1), None, None, None, None)])
    actuals = tmp_path / "actuals.csv"
    ACTUALS.to_csv(actuals, index=False)
    output = tmp_path / "converted.csv"

    with pytest.raises(ValueError, match="변환 결과가 0행입니다"):
        convert_fnguide.convert(excel, output, actuals, None, None)

    assert not output.exists()


def test_cs41_quarter_track_handles_missing_forecast_and_consensus(sample_result, tmp_path):
    result, _ = sample_result
    assert backend.quarter_track_table(None, tmp_path).empty

    track = backend.quarter_track_table(result, tmp_path)

    assert len(track) == 8
    assert track["consensus_trillion"].isna().all()


def test_cs42_t3_date_rejects_invalid_quarter():
    with pytest.raises(ValueError, match="분기 형식 오류"):
        backend.t3_date("2026Q5")


def test_cw10_timeline_chart_meta_normal_and_edge_cases():
    """timeline_chart_meta: 정상(최고/최저 2곳), 1곳, 하루뿐인 자료, 0행, 날짜 없음 경계를 확인한다."""
    timeline = pd.DataFrame([
        {"kind": backend.KIND_CONSENSUS, "name": backend.KIND_CONSENSUS, "date": "2026-10-28", "revenue_trillion": 120.0},
        {"kind": backend.KIND_CONSENSUS, "name": backend.KIND_CONSENSUS, "date": "2026-11-18", "revenue_trillion": 127.4},
        {"kind": backend.KIND_BROKER, "name": "유안타증권", "date": "2026-11-10", "revenue_trillion": 147.1},
        {"kind": backend.KIND_BROKER, "name": "대신증권", "date": "2026-11-12", "revenue_trillion": 125.4},
        {"kind": backend.KIND_BROKER, "name": "한국투자증권", "date": "2026-11-15", "revenue_trillion": 130.0},
        {"kind": backend.KIND_ALT, "name": backend.KIND_ALT, "date": "2026-10-28", "revenue_trillion": 131.7},
        {"kind": backend.KIND_ALT, "name": backend.KIND_ALT, "date": "2026-12-19", "revenue_trillion": 131.7},
    ])
    window = {"start": "2026-10-28", "end": "2026-12-19", "last_data_date": "2026-11-18"}
    meta = backend.timeline_chart_meta(timeline, window)
    assert set(meta.keys()) == {"start", "end", "x_start", "x_end", "broker_count", "major_brokers"}
    assert (meta["start"], meta["end"]) == ("2026-10-28", "2026-11-18")  # 알트 가로선(12-19) 제외
    assert (meta["x_start"], meta["x_end"]) == ("2026-10-28", "2026-11-19")
    assert meta["broker_count"] == 3
    assert [item["label"] for item in meta["major_brokers"]] == ["유안타증권 (147.1조)", "대신증권 (125.4조)"]

    # 증권사 1곳 + 하루뿐인 자료 -> 라벨 1개, X축은 시작 하루 전부터
    one_day = pd.DataFrame([
        {"kind": backend.KIND_BROKER, "name": "A증권", "date": "2026-11-10", "revenue_trillion": 130.0},
    ])
    meta_one = backend.timeline_chart_meta(one_day, {"start": "2026-11-10", "end": "2026-11-10"})
    assert (meta_one["x_start"], meta_one["x_end"]) == ("2026-11-09", "2026-11-11")
    assert meta_one["broker_count"] == 1
    assert [item["label"] for item in meta_one["major_brokers"]] == ["A증권 (130.0조)"]

    # 0행 표 + window 날짜 있음
    empty = pd.DataFrame(columns=["kind", "name", "date", "revenue_trillion"])
    meta_empty = backend.timeline_chart_meta(empty, {"start": "2026-10-28", "end": "2026-12-19"})
    assert (meta_empty["start"], meta_empty["end"]) == ("2026-10-28", "2026-12-19")
    assert (meta_empty["x_start"], meta_empty["x_end"]) == ("2026-10-28", "2026-12-20")
    assert meta_empty["broker_count"] == 0 and meta_empty["major_brokers"] == []

    # 0행 표 + window에도 날짜 없음 -> 네 날짜 키 모두 ""
    meta_none = backend.timeline_chart_meta(empty, {"start": None, "end": None})
    assert meta_none == {
        "start": "", "end": "", "x_start": "", "x_end": "", "broker_count": 0, "major_brokers": [],
    }
