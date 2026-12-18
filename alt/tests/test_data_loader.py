from pathlib import Path

import pandas as pd
import pytest
import requests

from hynix_nowcast import data_loader


def test_a01_load_actuals_sorts_and_parses_grouped_revenue(tmp_path):
    source = tmp_path / "actuals.csv"
    source.write_text(
        "quarter,revenue_krw,announced_date\n"
        "2025Q2,\"22,232,000,000,000\",2025-07-25\n"
        "\n"
        "2025Q1,19600000000000,2025-04-25\n",
        encoding="utf-8",
    )

    actual = data_loader.load_actuals(str(source))

    assert actual["quarter"].tolist() == ["2025Q1", "2025Q2"]
    assert actual.loc[1, "revenue_krw"] == pytest.approx(2.2232e13)
    assert actual["revenue_krw"].dtype == "float64"


@pytest.mark.parametrize(
    "content,message",
    [
        ("quarter,revenue_krw\n", "필수 열 누락: announced_date"),
        ("", "필수 열 누락: quarter, revenue_krw, announced_date"),
    ],
)
def test_a02_load_actuals_reports_missing_columns(tmp_path, content, message):
    source = tmp_path / "actuals.csv"
    source.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        data_loader.load_actuals(str(source))


def test_a03_load_actuals_collects_row_errors(tmp_path):
    source = tmp_path / "actuals.csv"
    source.write_text(
        "quarter,revenue_krw,announced_date\n2025Q5,0,2025-02-30\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError) as error:
        data_loader.load_actuals(str(source))

    message = str(error.value)
    assert message.startswith("actuals.csv 형식 오류: 2행 quarter")
    assert "2행 revenue_krw" in message
    assert "2행 announced_date" in message


def test_a04_load_actuals_rejects_duplicate_quarter(tmp_path):
    source = tmp_path / "actuals.csv"
    source.write_text(
        "quarter,revenue_krw,announced_date\n"
        "2025Q1,19600000000000,2025-04-25\n"
        "2025Q1,20000000000000,2025-05-01\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="actuals.csv 분기 중복: 2025Q1"):
        data_loader.load_actuals(str(source))


def test_a05_load_actuals_reports_encoding_and_missing_file(tmp_path):
    source = tmp_path / "actuals.csv"
    source.write_text(
        "quarter,revenue_krw,announced_date\n2025Q1,19600000000000,2025-04-25\n# 한글\n",
        encoding="cp949",
    )
    with pytest.raises(ValueError, match="actuals.csv 인코딩 오류"):
        data_loader.load_actuals(str(source))
    with pytest.raises(FileNotFoundError):
        data_loader.load_actuals(str(tmp_path / "missing.csv"))


class _Response:
    def __init__(self, *, content=b"", payload=None, ok=True, status_code=200):
        self.content = content
        self._payload = payload
        self.ok = ok
        self.status_code = status_code

    def json(self):
        return self._payload


@pytest.mark.parametrize(
    "fetch,key_name,key_env,api_name,args",
    [
        (data_loader.fetch_regional_exports, "CUSTOMS_API_KEY", "CUSTOMS_API_KEY", "관세청 API", ("2026-01", "2026-01")),
        (data_loader.fetch_fx_rates, "ECOS_API_KEY", "ECOS_API_KEY", "ECOS API", ("2026-01-01", "2026-01-02")),
    ],
)
def test_api01_missing_key_and_request_errors_are_sanitized(
    monkeypatch, fetch, key_name, key_env, api_name, args
):
    monkeypatch.delenv(key_env, raising=False)
    with pytest.raises(RuntimeError, match=f"^{api_name} 키가 없습니다"):
        fetch(*args)

    monkeypatch.setenv(key_env, "do-not-leak-this-key")

    def fail_request(url, **kwargs):
        raise requests.ConnectionError("URL included do-not-leak-this-key")

    monkeypatch.setattr(data_loader.requests, "get", fail_request)
    with pytest.raises(RuntimeError) as error:
        fetch(*args)
    assert "ConnectionError" in str(error.value)
    assert "do-not-leak-this-key" not in str(error.value)
    assert "https://" not in str(error.value)
    assert error.value.__cause__ is None


def test_api02_fetch_fx_rates_handles_ecos_responses(monkeypatch):
    monkeypatch.setenv("ECOS_API_KEY", "test-key")
    responses = [
        _Response(payload={"RESULT": {"CODE": "INFO-200", "MESSAGE": "no data"}}),
        _Response(payload={"RESULT": {"CODE": "INFO-100", "MESSAGE": "bad key"}}),
        _Response(
            payload={
                "StatisticSearch": {
                    "list_total_count": "3",
                    "row": [
                        {"TIME": "20260202", "DATA_VALUE": "1400"},
                        {"TIME": "20260201", "DATA_VALUE": "0"},
                        {"TIME": "20260230", "DATA_VALUE": "1500"},
                    ],
                }
            }
        ),
    ]
    monkeypatch.setattr(data_loader.requests, "get", lambda *args, **kwargs: responses.pop(0))

    empty = data_loader.fetch_fx_rates("2026-02-01", "2026-02-01")
    with pytest.raises(RuntimeError, match="ECOS API 호출 실패: INFO-100"):
        data_loader.fetch_fx_rates("2026-02-01", "2026-02-01")
    actual = data_loader.fetch_fx_rates("2026-02-01", "2026-02-03")

    assert empty.empty and str(empty["usdkrw"].dtype) == "float64"
    assert actual.to_dict("records") == [{"date": "2026-02-02", "usdkrw": 1400.0}]


def test_api03_customs_splits_ranges_and_rejects_bad_responses(monkeypatch):
    monkeypatch.setenv("CUSTOMS_API_KEY", "test-key")
    requests_seen = []

    def empty_page(url, params, timeout):
        requests_seen.append(params)
        return _Response(
            content=b"<response><header><resultCode>03</resultCode></header></response>"
        )

    monkeypatch.setattr(data_loader.requests, "get", empty_page)
    result = data_loader.fetch_regional_exports("2025-01", "2026-01")
    assert len(requests_seen) == 4
    assert list(result.columns) == ["collected_at"]

    monkeypatch.setattr(
        data_loader.requests,
        "get",
        lambda *args, **kwargs: _Response(content=b"<not-xml"),
    )
    with pytest.raises(RuntimeError, match="응답 형식 오류"):
        data_loader.fetch_regional_exports("2025-01", "2025-01", regions=("이천시",))

    monkeypatch.setattr(
        data_loader.requests,
        "get",
        lambda *args, **kwargs: _Response(
            content=b"<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>30</returnReasonCode>"
            b"<returnAuthMsg>invalid key</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>"
        ),
    )
    with pytest.raises(RuntimeError, match="관세청 API 호출 실패: 이천시, 30 invalid key"):
        data_loader.fetch_regional_exports("2025-01", "2025-01", regions=("이천시",))


def test_data01_repository_actuals_and_transcripts_are_valid():
    alt_dir = Path(__file__).resolve().parents[1]
    actuals = data_loader.load_actuals(str(alt_dir / "data" / "actuals.csv"))
    transcripts = sorted((alt_dir / "data" / "transcripts").glob("*.txt"))

    assert len(actuals) == 23
    assert actuals.iloc[-1]["quarter"] == "2026Q3"
    assert actuals.iloc[-1]["revenue_krw"] == pytest.approx(104_615_483_000_000)
    assert transcripts
    for transcript in transcripts:
        transcript.read_text(encoding="utf-8")
