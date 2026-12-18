import pandas as pd
import pytest

from hynix_nowcast import preprocess


def test_t01_clean_exports_normalizes_and_sorts():
    raw = pd.DataFrame(
        [
            {"ym": "202608", "region": "경기도 이천시", "export_usd": "5500000000"},
            {"ym": "202607", "region": "충청북도 청주시", "export_usd": "2000000000"},
            {"ym": "202607", "region": "경기도 이천시", "export_usd": "5000000000"},
        ]
    )

    actual = preprocess.clean_exports(raw)

    assert actual[["ym", "region"]].values.tolist() == [
        ["2026-07", "이천시"],
        ["2026-07", "청주시"],
        ["2026-08", "이천시"],
    ]
    assert actual["export_usd"].tolist() == [5e9, 2e9, 5.5e9]
    assert actual["export_usd"].dtype == "float64"


def test_t02_clean_exports_keeps_latest_collection():
    raw = pd.DataFrame(
        [
            {"ym": "202609", "region": "이천시", "export_usd": 5e9, "collected_at": "2026-09-01"},
            {"ym": "202609", "region": "이천시", "export_usd": 5.2e9, "collected_at": "2026-09-15"},
        ]
    )

    actual = preprocess.clean_exports(raw)

    assert len(actual) == 1
    assert actual.loc[0, "export_usd"] == 5.2e9
    assert actual.loc[0, "collected_at"] == "2026-09-15"


@pytest.mark.parametrize(
    "raw",
    [pd.DataFrame(columns=["ym", "region", "export_usd"]), pd.DataFrame()],
    ids=["with-columns", "no-columns"],
)
def test_t03_clean_exports_empty_table_schema_and_dtypes(raw):
    actual = preprocess.clean_exports(raw)

    assert actual.empty
    assert list(actual.columns) == ["ym", "region", "hs_code", "export_usd", "collected_at"]
    assert str(actual["export_usd"].dtype) == "float64"
    assert all(str(actual[name].dtype) == "str" for name in ("ym", "region", "hs_code", "collected_at"))


def test_t04_clean_exports_keeps_zero_and_drops_negative():
    raw = pd.DataFrame(
        [
            {"ym": "2026.09", "region": "청주시", "export_usd": 0},
            {"ym": "2026.09", "region": "이천시", "export_usd": -1},
        ]
    )

    actual = preprocess.clean_exports(raw)

    assert actual[["region", "export_usd"]].values.tolist() == [["청주시", 0.0]]


def test_t05_clean_exports_drops_malformed_rows_without_rejecting_valid_row():
    raw = pd.DataFrame(
        [
            {"ym": "2026.09", "region": "이천시", "export_usd": "100"},
            {"ym": "2026.09", "region": "청주시", "export_usd": ""},
            {"ym": "2026.09", "region": "청주시", "export_usd": "N/A"},
            {"ym": "2026-13", "region": "청주시", "export_usd": "100"},
            {"ym": "2026.09", "region": "용인시", "export_usd": "100"},
        ]
    )

    actual = preprocess.clean_exports(raw)

    assert len(actual) == 1
    assert actual.loc[0, "region"] == "이천시"
    assert actual.loc[0, "export_usd"] == 100


def test_up02_empty_upsert_returns_independent_copy():
    stored = pd.DataFrame()
    incoming = pd.DataFrame()

    result = preprocess.upsert_records(stored, incoming, ["ym"])

    assert result.empty
    assert result is not stored
    assert stored.empty and incoming.empty


def test_up03_upsert_sorts_keys_and_prefers_new_row():
    stored = pd.DataFrame({"key": ["b", "a"], "value": [2, 1]})
    incoming = pd.DataFrame({"key": ["a"], "value": [3]})

    result = preprocess.upsert_records(stored, incoming, ["key"])

    assert result.values.tolist() == [["a", 3], ["b", 2]]
    assert stored.values.tolist() == [["b", 2], ["a", 1]]


@pytest.mark.parametrize(
    "stored,incoming,keys,message",
    [
        (pd.DataFrame(), pd.DataFrame(), [], "key_cols는 비어 있을 수 없습니다"),
        (pd.DataFrame(), pd.DataFrame({"y": [1]}), ["x"], "new_df에 키 열이 없습니다: x"),
    ],
)
def test_up04_upsert_rejects_invalid_key_columns(stored, incoming, keys, message):
    with pytest.raises(ValueError, match=message):
        preprocess.upsert_records(stored, incoming, keys)


def _quarter_exports(include_china_march=True):
    rows = []
    for month in ("2026-01", "2026-02", "2026-03"):
        for region in ("이천시", "청주시"):
            if month == "2026-03" and region == "청주시" and not include_china_march:
                continue
            rows.append({"ym": month, "region": region, "export_usd": 100.0})
    return pd.DataFrame(rows)


def test_q01_aggregate_quarterly_sums_complete_months_and_fx():
    fx = pd.DataFrame({"date": ["2026-01-02", "2026-02-02"], "usdkrw": [1400.0, 1500.0]})

    result = preprocess.aggregate_quarterly(_quarter_exports(), fx)

    assert result.to_dict("records") == [
        {"quarter": "2026Q1", "export_usd": 600.0, "months_available": 3, "fx_avg": 1450.0}
    ]


def test_q02_aggregate_quarterly_excludes_incomplete_month():
    fx = pd.DataFrame(columns=["date", "usdkrw"])

    result = preprocess.aggregate_quarterly(_quarter_exports(include_china_march=False), fx)

    assert result.loc[0, "months_available"] == 2
    assert result.loc[0, "export_usd"] == 400


def test_q03_aggregate_quarterly_keeps_exports_without_fx():
    result = preprocess.aggregate_quarterly(_quarter_exports(), pd.DataFrame(columns=["date", "usdkrw"]))

    assert len(result) == 1
    assert pd.isna(result.loc[0, "fx_avg"])


def test_q04_aggregate_quarterly_rejects_negative_lag():
    with pytest.raises(ValueError, match="lag_months는 0 이상이어야 합니다"):
        preprocess.aggregate_quarterly(_quarter_exports(), pd.DataFrame(columns=["date", "usdkrw"]), lag_months=-1)


@pytest.mark.parametrize(
    "function,args",
    [
        (preprocess.select_consensus, (pd.DataFrame({"x": [1]}), "2026Q4", "2026-12-01")),
        (preprocess.select_reports, (pd.DataFrame({"x": [1]}), "2026Q4", "2026-12-01")),
        (preprocess.summarize_reports, (pd.DataFrame({"x": [1]}),)),
    ],
    ids=["select-consensus", "select-reports", "summarize-reports"],
)
def test_sel01_selection_helpers_raise_on_missing_contract_columns(function, args):
    with pytest.raises(KeyError):
        function(*args)
