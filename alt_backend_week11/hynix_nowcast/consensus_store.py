"""단일 작성자 로컬 MVP용 분기 컨센서스 JSON 저장소."""

import json
import os
import tempfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from hynix_nowcast.consensus import normalize_consensus


STORE_FILENAME = "consensus_store.json"
SCHEMA_VERSION = 2
_LEGACY_RECORD_FIELDS = {
    "stock_code",
    "target_quarter",
    "revenue_value",
    "revenue_unit",
    "revenue_krw",
    "accounting_basis",
    "source_name",
    "provider_name",
    "source_url",
    "checked_on",
    "source_as_of",
    "is_estimate",
    "updated_at",
}
_RECORD_FIELDS = _LEGACY_RECORD_FIELDS | {
    "data_type",
    "estimate_marker",
    "collected_at",
}


class ConsensusStoreError(Exception):
    """로컬 컨센서스 저장소를 안전하게 읽거나 쓸 수 없을 때 발생한다."""


def list_records(data_dir: Path) -> list[dict]:
    """저장된 모든 레코드를 normalize_consensus 호환 dict로 반환한다."""
    return [_restore_record(record) for record in _read_records(data_dir)]


def get_record(
    data_dir: Path,
    *,
    stock_code: str,
    target_quarter: str,
    data_type: str = "consensus",
) -> dict | None:
    """종목·분기·자료 유형이 일치하는 레코드 하나를 반환한다."""
    return next(
        (
            record
            for record in list_records(data_dir)
            if record["stock_code"] == stock_code
            and record["target_quarter"] == target_quarter
            and record["data_type"] == data_type
        ),
        None,
    )


def save_record(
    data_dir: Path,
    *,
    stock_code: str,
    target_quarter: str,
    revenue_value: str,
    revenue_unit: str,
    accounting_basis: str,
    source_url: str,
    checked_on: str,
    source_name: str = "네이버 증권",
    provider_name: str | None = None,
    source_as_of: str | None = None,
    is_estimate: bool | None = None,
    data_type: str = "consensus",
    estimate_marker: str | None = None,
    collected_at: str | None = None,
) -> dict:
    """검증한 분기 매출 자료를 유형별로 등록하거나 수정한다."""
    if is_estimate is None:
        is_estimate = data_type == "consensus"
    normalized = normalize_consensus(
        stock_code=stock_code,
        target_quarter=target_quarter,
        revenue_value=revenue_value,
        revenue_unit=revenue_unit,
        accounting_basis=accounting_basis,
        source_name=source_name,
        provider_name=provider_name,
        source_url=source_url,
        checked_on=checked_on,
        source_as_of=source_as_of,
        is_estimate=is_estimate,
        data_type=data_type,
        estimate_marker=estimate_marker,
        collected_at=collected_at,
    )
    records = _read_records(data_dir)
    candidate = _stored_record(
        normalized,
        revenue_value=revenue_value.strip(),
        revenue_unit=revenue_unit,
        updated_at=_utc_now(),
    )
    for index, existing in enumerate(records):
        if (
            existing["stock_code"] == stock_code
            and existing["target_quarter"] == target_quarter
            and existing["data_type"] == data_type
        ):
            existing_normalized = _restore_record(existing)
            if _record_content_key(existing_normalized) == _record_content_key(normalized):
                return existing_normalized
            records[index] = candidate
            break
    else:
        records.append(candidate)

    _write_records(data_dir, records)
    return _restore_record(candidate)


def delete_record(
    data_dir: Path,
    *,
    stock_code: str,
    target_quarter: str,
    data_type: str = "consensus",
) -> bool:
    """지정한 종목·분기·자료 유형만 삭제하고 실제 삭제 여부를 반환한다."""
    records = _read_records(data_dir)
    remaining = [
        record
        for record in records
        if not (
            record["stock_code"] == stock_code
            and record["target_quarter"] == target_quarter
            and record["data_type"] == data_type
        )
    ]
    if len(remaining) == len(records):
        return False
    _write_records(data_dir, remaining)
    return True


def _read_records(data_dir: Path) -> list[dict]:
    path = Path(data_dir) / STORE_FILENAME
    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return []
    except json.JSONDecodeError as exc:
        raise ConsensusStoreError(
            "컨센서스 저장 JSON이 손상되었습니다. 파일을 확인하거나 복구한 뒤 다시 시도해 주세요."
        ) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ConsensusStoreError(
            "컨센서스 저장 파일을 읽을 수 없습니다. 파일 권한과 인코딩을 확인해 주세요."
        ) from exc

    if not isinstance(data, dict) or set(data) != {"schema_version", "records"}:
        raise ConsensusStoreError("컨센서스 저장 파일의 최상위 스키마가 올바르지 않습니다.")
    schema_version = data["schema_version"]
    if type(schema_version) is not int or schema_version not in {1, SCHEMA_VERSION}:
        raise ConsensusStoreError("지원하지 않는 컨센서스 저장 schema_version입니다.")
    if not isinstance(data["records"], list):
        raise ConsensusStoreError("컨센서스 저장 파일의 records 형식이 올바르지 않습니다.")

    records = (
        [_upgrade_legacy_record(record) for record in data["records"]]
        if schema_version == 1
        else data["records"]
    )
    keys = set()
    for record in records:
        _validate_stored_record(record)
        key = (
            record["stock_code"],
            record["target_quarter"],
            record["data_type"],
        )
        if key in keys:
            raise ConsensusStoreError("저장 파일에 중복된 종목·분기·자료 유형 레코드가 있습니다.")
        keys.add(key)
    return records


def _upgrade_legacy_record(record: object) -> dict:
    if not isinstance(record, dict) or set(record) != _LEGACY_RECORD_FIELDS:
        raise ConsensusStoreError("기존 컨센서스 저장 파일의 레코드 스키마가 올바르지 않습니다.")
    upgraded = {
        **record,
        "data_type": "consensus",
        "estimate_marker": None,
        "collected_at": None,
    }
    if record.get("is_estimate") is not True:
        raise ConsensusStoreError(
            "기존 저장 자료의 추정치 유형이 일치하지 않습니다. 원본 파일을 확인해 주세요."
        )
    return upgraded


def _validate_stored_record(record: object) -> None:
    if not isinstance(record, dict) or set(record) != _RECORD_FIELDS:
        raise ConsensusStoreError("컨센서스 저장 파일의 레코드 스키마가 올바르지 않습니다.")
    if not isinstance(record["revenue_value"], str) or not isinstance(record["revenue_unit"], str):
        raise ConsensusStoreError("컨센서스 저장 파일의 입력 금액 형식이 올바르지 않습니다.")
    if not isinstance(record["revenue_krw"], str):
        raise ConsensusStoreError("컨센서스 저장 파일의 원화 금액 형식이 올바르지 않습니다.")
    if not isinstance(record["updated_at"], str) or not record["updated_at"]:
        raise ConsensusStoreError("컨센서스 저장 파일의 갱신 시각이 올바르지 않습니다.")
    try:
        datetime.fromisoformat(record["updated_at"])
        normalized = normalize_consensus(
            stock_code=record["stock_code"],
            target_quarter=record["target_quarter"],
            revenue_value=record["revenue_value"],
            revenue_unit=record["revenue_unit"],
            accounting_basis=record["accounting_basis"],
            source_name=record["source_name"],
            provider_name=record["provider_name"],
            source_url=record["source_url"],
            source_as_of=record["source_as_of"],
            checked_on=record["checked_on"],
            is_estimate=record["is_estimate"],
            data_type=record["data_type"],
            estimate_marker=record["estimate_marker"],
            collected_at=record["collected_at"],
        )
    except (TypeError, ValueError) as exc:
        raise ConsensusStoreError("컨센서스 저장 파일에 유효하지 않은 레코드가 있습니다.") from exc
    if _decimal_text(normalized["revenue_krw"]) != record["revenue_krw"]:
        raise ConsensusStoreError("컨센서스 저장 파일의 원화 금액이 입력 금액과 일치하지 않습니다.")


def _restore_record(record: dict) -> dict:
    normalized = normalize_consensus(
        stock_code=record["stock_code"],
        target_quarter=record["target_quarter"],
        revenue_value=record["revenue_value"],
        revenue_unit=record["revenue_unit"],
        accounting_basis=record["accounting_basis"],
        source_name=record["source_name"],
        provider_name=record["provider_name"],
        source_url=record["source_url"],
        source_as_of=record["source_as_of"],
        checked_on=record["checked_on"],
        is_estimate=record["is_estimate"],
        data_type=record["data_type"],
        estimate_marker=record["estimate_marker"],
        collected_at=record["collected_at"],
    )
    return {
        **normalized,
        "revenue_value": record["revenue_value"],
        "revenue_unit": record["revenue_unit"],
        "updated_at": record["updated_at"],
    }


def _stored_record(
    normalized: dict,
    *,
    revenue_value: str,
    revenue_unit: str,
    updated_at: str,
) -> dict:
    return {
        "stock_code": normalized["stock_code"],
        "target_quarter": normalized["target_quarter"],
        "revenue_value": revenue_value,
        "revenue_unit": revenue_unit,
        "revenue_krw": _decimal_text(normalized["revenue_krw"]),
        "accounting_basis": normalized["accounting_basis"],
        "source_name": normalized["source_name"],
        "provider_name": normalized["provider_name"],
        "source_url": normalized["source_url"],
        "checked_on": normalized["checked_on"],
        "source_as_of": normalized["source_as_of"],
        "is_estimate": normalized["is_estimate"],
        "data_type": normalized["data_type"],
        "estimate_marker": normalized["estimate_marker"],
        "collected_at": normalized["collected_at"],
        "updated_at": updated_at,
    }


def _record_content_key(record: dict) -> tuple:
    revenue = record["revenue_krw"]
    if isinstance(revenue, Decimal):
        revenue_key = _decimal_key(revenue)
    else:
        revenue_key = revenue
    return (
        record["stock_code"],
        record["target_quarter"],
        revenue_key,
        record["accounting_basis"],
        record["source_name"],
        record["provider_name"],
        record["source_url"],
        record["checked_on"],
        record["source_as_of"],
        record["is_estimate"],
        record["data_type"],
        record["estimate_marker"],
        record["collected_at"],
    )


def _decimal_text(value: Decimal) -> str:
    return format(value, "f")


def _decimal_key(value: Decimal) -> tuple:
    sign, digits, exponent = value.as_tuple()
    normalized_digits = list(digits)
    if all(digit == 0 for digit in normalized_digits):
        return sign, (0,), 0
    while len(normalized_digits) > 1 and normalized_digits[-1] == 0:
        normalized_digits.pop()
        exponent += 1
    return sign, tuple(normalized_digits), exponent


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_records(data_dir: Path, records: list[dict]) -> None:
    path = Path(data_dir) / STORE_FILENAME
    temporary_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{STORE_FILENAME}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(
                {"schema_version": SCHEMA_VERSION, "records": records},
                file,
                ensure_ascii=False,
                indent=2,
            )
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, path)
    except OSError as exc:
        raise ConsensusStoreError(
            "컨센서스 저장에 실패했습니다. 기존 저장값은 유지되었습니다."
        ) from exc
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise ConsensusStoreError("컨센서스 임시 파일 정리에 실패했습니다.") from exc
