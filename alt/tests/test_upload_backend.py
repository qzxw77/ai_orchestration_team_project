"""A구역(업로드와 입력 방어)이 기대는 backend 함수 테스트 (담당: 조현모).

    read_uploaded_csv  올린 CSV를 문자열 표로 읽기 (UTF-8 -> cp949 재시도, 읽을 수 없으면 한국어 ValueError)
    import_exports     정제 후 저장 표와 합쳐 저장 (collected_at이 없으면 올린 날짜로 채움)

data_dir는 모두 tmp_path로 넘겨 실제 data/exports.csv를 건드리지 않는다.
"""

import io
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import backend

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "exports_normal.csv"
TODAY = date(2026, 11, 16)


@pytest.fixture
def sample_raw() -> pd.DataFrame:
    return pd.read_csv(SAMPLE, dtype=str, keep_default_na=False)


def _csv_bytes(table: pd.DataFrame, encoding: str = "utf-8") -> io.BytesIO:
    return io.BytesIO(table.to_csv(index=False).encode(encoding, errors="replace"))


# =============================================================================
# import_exports: 필수 열 누락 메시지
# =============================================================================
def test_missing_column_message_uses_user_friendly_label(sample_raw, tmp_path):
    """issue #35: 필수 열이 빠진 파일의 오류 메시지에 내부 열 이름 export_usd가 없고 사용자용 열 이름이 있다."""
    raw = sample_raw.drop(columns=["expUsdAmt"])

    with pytest.raises(ValueError) as excinfo:
        backend.import_exports(raw, data_dir=tmp_path, today=TODAY)

    message = str(excinfo.value)
    assert "export_usd" not in message
    assert "수출금액 열(expUsdAmt 또는 수출금액)" in message


def test_missing_column_message_lists_only_uploaded_columns(sample_raw, tmp_path):
    """collected_at 없이 올린 CSV의 '이 파일에서 읽은 열'에 backend가 붙인 collected_at이 섞이지 않아야 한다."""
    raw = sample_raw.drop(columns=["collected_at", "expUsdAmt"])

    with pytest.raises(ValueError) as excinfo:
        backend.import_exports(raw, data_dir=tmp_path, today=TODAY)

    message = str(excinfo.value)
    assert message.startswith("필수 열 누락: 수출금액 열(expUsdAmt 또는 수출금액) 필요")
    assert "export_usd" not in message
    found = message.split("(이 파일에서 읽은 열: ", 1)[1].rstrip(")").split(", ")
    assert found == list(raw.columns)
    assert "collected_at" not in found
    assert not (tmp_path / "exports.csv").exists()  # 실패한 파일은 저장하지 않는다


def test_missing_column_message_keeps_uploaded_collected_at(sample_raw, tmp_path):
    """사용자가 collected_at을 직접 올렸다면 그 열은 메시지에 그대로 나와야 한다."""
    raw = sample_raw.drop(columns=["expUsdAmt"])

    with pytest.raises(ValueError, match=r"이 파일에서 읽은 열: .*collected_at"):
        backend.import_exports(raw, data_dir=tmp_path, today=TODAY)


def test_multiple_missing_columns_are_joined_with_comma(tmp_path):
    """필수 열이 여러 개 빠졌을 때 사용자용 열 이름을 쉼표로 이어 안내한다."""
    raw = pd.DataFrame([{"sggNm": "경기도 이천시"}])

    with pytest.raises(ValueError) as excinfo:
        backend.import_exports(raw, data_dir=tmp_path, today=TODAY)

    message = str(excinfo.value)
    assert message.startswith(
        "필수 열 누락: 월 열(priodTitle, 기간 또는 년월), 수출금액 열(expUsdAmt 또는 수출금액) 필요"
    )
    assert "ym" not in message and "export_usd" not in message


# =============================================================================
# import_exports: 고친 뒤에도 정제, 저장 결과가 그대로인지
# =============================================================================
def test_without_collected_at_fills_upload_date(sample_raw, tmp_path):
    raw = sample_raw.drop(columns=["collected_at"])

    result = backend.import_exports(raw, data_dir=tmp_path, today=TODAY)

    exports = result["exports"]
    assert (result["raw_rows"], result["clean_rows"], result["added"]) == (981, 70, 70)
    assert list(exports.columns) == ["ym", "region", "hs_code", "export_usd", "collected_at"]
    assert set(exports["collected_at"]) == {"2026-11-16"}
    assert set(exports["region"]) == {"이천시", "청주시"}
    assert exports["export_usd"].dtype == "float64"
    saved = backend.read_exports(tmp_path)
    assert len(saved) == 70 and set(saved["collected_at"]) == {"2026-11-16"}


def test_same_upload_twice_adds_nothing(sample_raw, tmp_path):
    first = backend.import_exports(sample_raw, data_dir=tmp_path, today=TODAY)
    second = backend.import_exports(sample_raw, data_dir=tmp_path, today=TODAY)

    assert (first["added"], first["updated"]) == (70, 0)
    assert (second["added"], second["updated"]) == (0, 70)
    assert len(second["exports"]) == 70


def test_header_only_csv_returns_zero_clean_rows(sample_raw, tmp_path):
    """열 이름만 있는 파일은 오류가 아니라 0행 (화면에서는 st.warning으로 알린다)."""
    raw = backend.read_uploaded_csv(_csv_bytes(sample_raw.head(0)))

    result = backend.import_exports(raw, data_dir=tmp_path, today=TODAY)

    assert (result["raw_rows"], result["clean_rows"], result["added"], result["updated"]) == (0, 0, 0, 0)


# =============================================================================
# read_uploaded_csv: 인코딩과 읽을 수 없는 파일
# =============================================================================
def test_cp949_file_reads_same_as_utf8(sample_raw):
    utf8 = backend.read_uploaded_csv(_csv_bytes(sample_raw, "utf-8"))
    cp949 = backend.read_uploaded_csv(_csv_bytes(sample_raw, "cp949"))

    pd.testing.assert_frame_equal(utf8, cp949)
    assert "경기도 이천시" in set(cp949["sggNm"])


def test_empty_file_raises_korean_value_error():
    with pytest.raises(ValueError, match="빈 파일"):
        backend.read_uploaded_csv(io.BytesIO(b""))


def test_utf16_file_raises_korean_value_error(sample_raw):
    with pytest.raises(ValueError, match="인코딩"):
        backend.read_uploaded_csv(_csv_bytes(sample_raw.head(5), "utf-16"))


def test_unreadable_errors_are_still_value_error_subclasses(sample_raw):
    """app.py는 except ValueError만 잡으므로, 바꾼 메시지도 ValueError여야 한다."""
    for payload in (b"", sample_raw.head(5).to_csv(index=False).encode("utf-16")):
        with pytest.raises(ValueError):
            backend.read_uploaded_csv(io.BytesIO(payload))

@pytest.mark.parametrize(
    "payload, expected",
    [
        ("priodTitle,sggNm\n2026.10,경기도 이천시\n2026.11,충청북도 청주시,100,200\n",
         "CSV 형식 오류: 3번째 줄의 칸 수(4개)가 첫 줄 열 수(2개)와 다릅니다"),
        ('priodTitle,sggNm\n"2026.10,경기도 이천시\n', "CSV 형식 오류: 쉼표로 구분된 표로 읽을 수 없습니다"),
    ],
    ids=["field_count", "unclosed_quote"],
)
def test_csv_format_error_is_korean_without_library_text(payload, expected):
    """보안 체크리스트 N3: pandas 원문 대신 한국어 원인(칸 수 오류면 줄 번호와 칸 수)만 보이고, 원래 예외는 __cause__에 남는다."""
    with pytest.raises(ValueError) as info:
        backend.read_uploaded_csv(io.BytesIO(payload.encode("utf-8")))
    message = str(info.value)
    assert message.startswith(expected), message
    assert "Error tokenizing" not in message and "C error" not in message and "EOF" not in message
    assert isinstance(info.value.__cause__, pd.errors.ParserError)


def test_too_many_rows_raises_capacity_error(sample_raw, monkeypatch):
    """13주차 보안 감사 5번: 행 수 상한을 넘는 파일은 저장 전에 거절한다."""
    monkeypatch.setattr(backend, "MAX_UPLOAD_ROWS", 3)
    with pytest.raises(ValueError, match=r"^용량 초과: 데이터 행 상한 3행 초과$"):
        backend.read_uploaded_csv(_csv_bytes(sample_raw.head(4)))
    assert len(backend.read_uploaded_csv(_csv_bytes(sample_raw.head(3)))) == 3  # 상한과 같으면 통과


def test_too_large_file_raises_capacity_error(sample_raw, monkeypatch):
    """13주차 보안 감사 5번: 바이트 크기 상한을 넘는 파일은 읽기 전에 거절한다."""
    monkeypatch.setattr(backend, "MAX_UPLOAD_BYTES", 10)
    with pytest.raises(ValueError, match=r"^용량 초과: \d+\.\dMB \(상한 \d+MB\)$"):
        backend.read_uploaded_csv(_csv_bytes(sample_raw.head(5)))


def test_upload_with_existing_and_new_month_counts_both(tmp_path):
    first = pd.DataFrame([
        {"ym": "2026-09", "region": "이천시", "hs_code": "854232", "export_usd": "100", "collected_at": "2026-10-01"},
        {"ym": "2026-09", "region": "청주시", "hs_code": "854232", "export_usd": "200", "collected_at": "2026-10-01"},
    ])
    second = pd.DataFrame([
        {"ym": "2026-09", "region": "이천시", "hs_code": "854232", "export_usd": "300", "collected_at": "2026-11-01"},
        {"ym": "2026-10", "region": "청주시", "hs_code": "854232", "export_usd": "400", "collected_at": "2026-11-01"},
    ])

    backend.import_exports(first, data_dir=tmp_path, today=TODAY)
    result = backend.import_exports(second, data_dir=tmp_path, today=TODAY)

    assert (result["clean_rows"], result["added"], result["updated"]) == (2, 1, 1)
    assert len(result["exports"]) == 3
    replaced = result["exports"].loc[
        (result["exports"]["ym"] == "2026-09") & (result["exports"]["region"] == "이천시"),
        "export_usd",
    ]
    assert replaced.tolist() == [300.0]


def test_exports_chart_long_returns_recent_month_region_values():
    exports = pd.DataFrame([
        {"ym": "2026-08", "region": "이천시", "export_usd": 100_000_000.0},
        {"ym": "2026-09", "region": "이천시", "export_usd": 123_456_789.0},
        {"ym": "2026-09", "region": "청주시", "export_usd": 200_000_000.0},
        {"ym": "2026-09", "region": "용인시", "export_usd": 300_000_000.0},
    ])

    chart = backend.exports_chart_long(exports, last_months=1)

    assert list(chart.columns) == ["ym", "region", "export_100m_usd"]
    assert chart["ym"].tolist() == ["2026-09", "2026-09"]
    assert chart["region"].tolist() == ["이천시", "청주시"]
    assert chart["export_100m_usd"].tolist() == [1.23456789, 2.0]


def test_u14_invalid_month_does_not_save_exports(tmp_path):
    raw = pd.DataFrame(
        [{"priodTitle": "지난달", "sggNm": "경기도 이천시", "expUsdAmt": "100"}]
    )

    with pytest.raises(ValueError, match=r"^월 형식 오류:"):
        backend.import_exports(raw, data_dir=tmp_path, today=TODAY)

    assert not (tmp_path / "exports.csv").exists()


def test_u15_invalid_region_does_not_save_exports(tmp_path):
    raw = pd.DataFrame(
        [{"priodTitle": "2026.10", "sggNm": "수원시", "expUsdAmt": "100"}]
    )

    with pytest.raises(ValueError, match=r"^지역 형식 오류:"):
        backend.import_exports(raw, data_dir=tmp_path, today=TODAY)

    assert not (tmp_path / "exports.csv").exists()
