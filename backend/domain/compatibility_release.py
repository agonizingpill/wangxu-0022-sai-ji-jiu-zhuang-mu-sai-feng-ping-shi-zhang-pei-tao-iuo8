"""Individual compatibility release after direct bench pull sampling."""
from pydantic import BaseModel

from core.errors import DomainError
from domain import catalog, compatibility_trials, physical_pulls


class ReleaseInput(BaseModel):
    release_ref: catalog.Code


def issue(conn, code, data, actor):
    trial = compatibility_trials.fetch(conn, code, lock=True)
    catalog.require_clear(catalog.lot(conn, trial["lot_code"], lock=True))
    if trial["phase"] != "screened" or len(physical_pulls.observations(conn, code)) < 3:
        raise DomainError(409, "Release needs a screened trial and three passing physical pull checks")
    record = conn.execute(
        "INSERT INTO lot_fit_releases(trial_code,release_ref,signed_by) VALUES (%s,%s,%s) RETURNING *",
        (code, data.release_ref, actor),
    ).fetchone()
    conn.execute("UPDATE cork_trials SET phase='released' WHERE code=%s", (code,))
    return record
