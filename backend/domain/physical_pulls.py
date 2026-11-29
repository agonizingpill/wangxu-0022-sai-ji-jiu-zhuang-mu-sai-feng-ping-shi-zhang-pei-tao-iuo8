"""Independent conditioned pull evidence for the observed lot and neck group."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import calibration_book, catalog, compatibility_trials


class PullCheck(BaseModel):
    sample_code: catalog.Code
    lot_code: catalog.Code
    humidity_pct: int = Field(ge=40, le=80, strict=True)
    actual_pull_n: catalog.Force


def observations(conn, code):
    return conn.execute(
        "SELECT * FROM physical_pull_checks WHERE trial_code=%s ORDER BY sample_code", (code,)
    ).fetchall()


def observe(conn, code, data):
    trial = compatibility_trials.fetch(conn, code, lock=True)
    if trial["phase"] != "screened":
        raise DomainError(409, "Pull checks require a screened and unsealed fit trial")
    catalog.require_clear(catalog.lot(conn, trial["lot_code"], lock=True))
    if data.lot_code != trial["lot_code"]:
        raise DomainError(409, "Physical pull sample must come from the trial supplier lot")
    if calibration_book.band(data.humidity_pct) != calibration_book.band(trial["humidity_pct"]):
        raise DomainError(409, "Pull-test humidity must remain in the conditioning band")
    neck = catalog.neck(conn, trial["neck_code"])
    pull = conn.execute(
        "INSERT INTO physical_pull_checks(trial_code,sample_code,humidity_pct,actual_pull_n) "
        "VALUES (%s,%s,%s,%s) RETURNING *", (code, data.sample_code, data.humidity_pct, data.actual_pull_n),
    ).fetchone()
    if not neck["min_pull_n"] <= data.actual_pull_n <= neck["max_pull_n"]:
        conn.execute("UPDATE cork_trials SET phase='held' WHERE code=%s", (code,))
    return pull
