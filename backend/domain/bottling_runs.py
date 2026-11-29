"""Scope a production bottling run to the lot and glass neck approved in the trial."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import catalog, compatibility_trials


class BottlingPlan(BaseModel):
    code: catalog.Code
    released_trial: catalog.Code
    neck_code: catalog.Code
    bottles: int = Field(ge=1, le=100_000, strict=True)


def create(conn, data):
    trial = compatibility_trials.fetch(conn, data.released_trial)
    if trial["phase"] != "released" or trial["neck_code"] != data.neck_code:
        raise DomainError(409, "The run needs an issued lot release for its own bottle neck group")
    catalog.require_clear(catalog.lot(conn, trial["lot_code"], lock=True))
    return conn.execute(
        "INSERT INTO bottling_runs(code,released_trial,bottles) VALUES (%s,%s,%s) RETURNING *",
        (data.code, data.released_trial, data.bottles),
    ).fetchone()


def fetch(conn, code, *, change=False):
    lock = " FOR UPDATE OF b" if change else ""
    record = conn.execute(
        "SELECT b.*,t.lot_code,t.neck_code FROM bottling_runs b JOIN cork_trials t ON b.released_trial=t.code "
        "WHERE b.code=%s" + lock, (code,),
    ).fetchone()
    if record is None:
        raise DomainError(404, "Bottling run not found")
    if change and record["sealed_by"]:
        raise DomainError(409, "Bottling run is already sealed")
    return record
