"""Match physical trays to one released supplier lot, account stock and seal the run."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import catalog


class TrayScan(BaseModel):
    tray_ref: catalog.Code
    lot_code: catalog.Code
    units: int = Field(ge=1, le=100_000, strict=True)


def loads(conn, code):
    return conn.execute("SELECT * FROM hopper_loads WHERE run_code=%s ORDER BY tray_ref", (code,)).fetchall()


def load(conn, run, data, actor):
    if data.lot_code != run["lot_code"]:
        raise DomainError(409, "Cross-lot commingling is prohibited even for the same cork material")
    lot = catalog.lot(conn, data.lot_code, lock=True)
    catalog.require_clear(lot)
    remaining = run["bottles"] - sum(tray["units"] for tray in loads(conn, run["code"]))
    if data.units > min(remaining, lot["available"]):
        raise DomainError(409, "Tray quantity exceeds run balance or available cork stock")
    row = conn.execute(
        "INSERT INTO hopper_loads(tray_ref,run_code,lot_code,units,scanned_by) VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (data.tray_ref, run["code"], data.lot_code, data.units, actor),
    ).fetchone()
    conn.execute("UPDATE cork_lots SET available=available-%s WHERE code=%s", (data.units, data.lot_code))
    return row


def seal(conn, run, actor):
    catalog.require_clear(catalog.lot(conn, run["lot_code"], lock=True))
    if sum(tray["units"] for tray in loads(conn, run["code"])) != run["bottles"]:
        raise DomainError(409, "Scanned trays must cover exactly the planned bottle count")
    return conn.execute(
        "UPDATE bottling_runs SET sealed_by=%s WHERE code=%s RETURNING *", (actor, run["code"])
    ).fetchone()
