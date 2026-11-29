"""Cork inventory and neck specification intake."""
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from core.errors import DomainError

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{2,35}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)]
Force = Annotated[Decimal, Field(gt=0, le=800, decimal_places=2)]


class Material(StrEnum):
    natural = "natural"
    agglomerate = "agglomerate"


class LotInput(BaseModel):
    code: Code
    supplier: Label
    material: Material
    available: int = Field(ge=1, le=100_000, strict=True)


class NeckInput(BaseModel):
    code: Code
    bore_mm: Decimal = Field(ge=15, le=25, decimal_places=2)
    min_pull_n: Force
    max_pull_n: Force


class LotIsolation(BaseModel):
    note: Label


def lot(conn, code, *, lock=False):
    suffix = " FOR UPDATE" if lock else ""
    row = conn.execute("SELECT * FROM cork_lots WHERE code=%s" + suffix, (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Cork supplier lot not found")
    return row


def require_clear(row):
    if row["quarantine_note"]:
        raise DomainError(409, "Cork supplier lot is quarantined")


def neck(conn, code):
    row = conn.execute("SELECT * FROM neck_groups WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Bottle neck group not found")
    return row


def add_lot(conn, data):
    return conn.execute(
        "INSERT INTO cork_lots(code,supplier,material,available) VALUES (%s,%s,%s,%s) RETURNING *",
        (data.code, data.supplier, data.material.value, data.available),
    ).fetchone()


def add_neck(conn, data):
    if data.max_pull_n <= data.min_pull_n:
        raise DomainError(422, "Upper pull tolerance must exceed lower tolerance")
    return conn.execute(
        "INSERT INTO neck_groups(code,bore_mm,min_pull_n,max_pull_n) VALUES (%s,%s,%s,%s) RETURNING *",
        (data.code, data.bore_mm, data.min_pull_n, data.max_pull_n),
    ).fetchone()
