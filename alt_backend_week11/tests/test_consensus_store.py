import json
from decimal import Decimal

import pytest

from hynix_nowcast import consensus_store


def _save(data_dir, *, quarter="2026Q4", revenue="1.234567890123456789", unit="KRW_TRILLION"):
    return consensus_store.save_record(
        data_dir,
        stock_code="000660",
        target_quarter=quarter,
        revenue_value=revenue,
        revenue_unit=unit,
        accounting_basis="consolidated",
        source_name="네이버 증권",
        source_url="https://example.com/consensus",
        source_as_of="2026-10-01",
        checked_on="2026-10-02",
    )


def test_missing_store_is_an_empty_repository(tmp_path):
    assert consensus_store.list_records(tmp_path) == []
    assert consensus_store.get_record(
        tmp_path, stock_code="000660", target_quarter="2026Q4"
    ) is None


def test_round_trip_preserves_decimal_precision_and_does_not_convert_twice(tmp_path):
    saved = _save(tmp_path)

    assert saved["revenue_krw"] == Decimal("1234567890123.456789")
    assert saved["revenue_value"] == "1.234567890123456789"
    assert saved["revenue_unit"] == "KRW_TRILLION"
    payload = json.loads((tmp_path / consensus_store.STORE_FILENAME).read_text(encoding="utf-8"))
    assert payload["schema_version"] == consensus_store.SCHEMA_VERSION
    assert payload["records"][0]["revenue_krw"] == "1234567890123.456789000000000"

    restored = consensus_store.get_record(
        tmp_path, stock_code="000660", target_quarter="2026Q4"
    )
    saved_again = _save(tmp_path)
    assert restored["revenue_krw"] == saved_again["revenue_krw"] == saved["revenue_krw"]


def test_update_same_quarter_and_delete_only_target_record(tmp_path):
    _save(tmp_path, quarter="2026Q3", revenue="100", unit="KRW_100M")
    _save(tmp_path, quarter="2026Q4", revenue="200", unit="KRW_100M")
    updated = _save(tmp_path, quarter="2026Q3", revenue="101", unit="KRW_100M")

    assert updated["revenue_krw"] == Decimal("10100000000")
    records = consensus_store.list_records(tmp_path)
    assert len(records) == 2
    assert consensus_store.delete_record(
        tmp_path, stock_code="000660", target_quarter="2026Q3"
    )
    assert consensus_store.get_record(
        tmp_path, stock_code="000660", target_quarter="2026Q3"
    ) is None
    assert consensus_store.get_record(
        tmp_path, stock_code="000660", target_quarter="2026Q4"
    )["revenue_krw"] == Decimal("20000000000")
    assert not consensus_store.delete_record(
        tmp_path, stock_code="000660", target_quarter="2026Q3"
    )


def test_identical_content_keeps_existing_record_and_update_time(tmp_path):
    original = _save(tmp_path, revenue="1.0")
    repeated = _save(tmp_path, revenue="1.00")

    assert repeated["updated_at"] == original["updated_at"]
    assert repeated["revenue_value"] == "1.0"


def test_invalid_input_does_not_overwrite_existing_file(tmp_path):
    _save(tmp_path)
    store_path = tmp_path / consensus_store.STORE_FILENAME
    before = store_path.read_bytes()

    with pytest.raises(ValueError):
        _save(tmp_path, revenue="-1")

    assert store_path.read_bytes() == before


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ("", "손상"),
        ("{not-json", "손상"),
        ('{"schema_version": 3, "records": []}', "schema_version"),
        ('{"schema_version": 1, "records": "invalid"}', "records"),
    ],
)
def test_invalid_store_is_reported_and_not_overwritten(tmp_path, contents, message):
    store_path = tmp_path / consensus_store.STORE_FILENAME
    store_path.write_text(contents, encoding="utf-8")

    with pytest.raises(consensus_store.ConsensusStoreError, match=message):
        consensus_store.list_records(tmp_path)
    before = store_path.read_bytes()
    with pytest.raises(consensus_store.ConsensusStoreError):
        _save(tmp_path)
    assert store_path.read_bytes() == before


def test_failed_atomic_replace_preserves_existing_file(tmp_path, monkeypatch):
    _save(tmp_path)
    store_path = tmp_path / consensus_store.STORE_FILENAME
    before = store_path.read_bytes()

    def fail_replace(source, destination):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(consensus_store.os, "replace", fail_replace)
    with pytest.raises(consensus_store.ConsensusStoreError, match="기존 저장값은 유지"):
        _save(tmp_path, revenue="2.0")

    assert store_path.read_bytes() == before


def test_consensus_and_actual_coexist_and_are_updated_or_deleted_independently(tmp_path):
    estimate = _save(tmp_path, quarter="2026Q4", revenue="100", unit="KRW_100M")
    actual = consensus_store.save_record(
        tmp_path,
        stock_code="000660",
        target_quarter="2026Q4",
        revenue_value="90",
        revenue_unit="KRW_100M",
        accounting_basis="consolidated",
        source_name="네이버 증권",
        source_url="https://example.com/actual",
        source_as_of=None,
        checked_on="2027-01-02",
        is_estimate=False,
        data_type="actual",
        estimate_marker="A",
    )

    assert actual["data_type"] == "actual"
    assert actual["estimate_marker"] == "A"
    assert actual["is_estimate"] is False
    assert estimate["data_type"] == "consensus"

    updated_actual = consensus_store.save_record(
        tmp_path,
        stock_code="000660",
        target_quarter="2026Q4",
        revenue_value="91",
        revenue_unit="KRW_100M",
        accounting_basis="consolidated",
        source_name="네이버 증권",
        source_url="https://example.com/actual",
        source_as_of=None,
        checked_on="2027-01-02",
        is_estimate=False,
        data_type="actual",
        estimate_marker="A",
    )
    assert updated_actual["revenue_value"] == "91"
    assert consensus_store.get_record(
        tmp_path,
        stock_code="000660",
        target_quarter="2026Q4",
        data_type="consensus",
    )["revenue_value"] == "100"

    assert consensus_store.delete_record(
        tmp_path,
        stock_code="000660",
        target_quarter="2026Q4",
        data_type="actual",
    )
    remaining = consensus_store.list_records(tmp_path)
    assert len(remaining) == 1
    assert remaining[0]["data_type"] == "consensus"


def test_v1_store_reads_as_consensus_without_rewriting_source_file(tmp_path):
    _save(tmp_path, revenue="100", unit="KRW_100M")
    store_path = tmp_path / consensus_store.STORE_FILENAME
    payload = json.loads(store_path.read_text(encoding="utf-8"))
    legacy_record = {
        key: value
        for key, value in payload["records"][0].items()
        if key not in {"data_type", "estimate_marker", "collected_at"}
    }
    store_path.write_text(
        json.dumps({"schema_version": 1, "records": [legacy_record]}),
        encoding="utf-8",
    )
    original_bytes = store_path.read_bytes()

    records = consensus_store.list_records(tmp_path)

    assert records[0]["data_type"] == "consensus"
    assert records[0]["estimate_marker"] is None
    assert records[0]["collected_at"] is None
    assert store_path.read_bytes() == original_bytes
