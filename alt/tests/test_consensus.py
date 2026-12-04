"""Must ② 컨센서스 비교 테스트 CS01~CS24 (문서 5의 5.1절).

금액은 가상 값이다 (문서 3 6.1절 예시). 저장소 data/는 건드리지 않고 tmp_path를 data_dir로 쓴다.
"""

import copy
import math
import os

import pandas as pd
import pytest

import backend
from hynix_nowcast import data_loader, forecaster, llm_module, preprocess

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
    assert len(facts) == 9
    assert facts["estimate"] == "120.8조 원" and facts["range"] == "99.2~142.3조 원"
    assert facts["consensus"] == "115.0조 원" and facts["gap"] == "+5.0%"
    assert facts["band_width"] == "35.7%p" and facts["verdict"] == "부합"
    assert view["history"]["consensus_date"].tolist() == ["2026-11-20", "2026-11-28"]
    table = backend.consensus_display_table(view["history"])
    assert list(table.columns) == ["기준일", "컨센서스(조 원)", "출처"]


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


def test_repo_consensus_file_is_valid():
    """저장소 data/consensus.csv가 계약을 지키는지 (값은 팀 확인 필요)."""
    table = data_loader.load_consensus(str(backend.DEFAULT_DATA_DIR / "consensus.csv"))
    assert isinstance(table, pd.DataFrame) and len(table) >= 1
