"""Match physical trays to one released supplier lot, account stock and close the line."""
from pydantic import BaseModel, Field, model_validator

from core.errors import DomainError
from domain import catalog, neck_changes

TRAY_KEYS = ("tray_ref", "tray", "tray_code", "tray_id", "ref")
LOT_KEYS = ("lot_code", "lot", "supplier_lot")
UNIT_KEYS = ("units", "count", "quantity", "qty", "corks")
SEGMENT_KEYS = ("segment", "segment_no", "line_segment")
SEGMENTS_KEYS = ("segments", "segment_bottles", "seals", "bottle_counts")
FILLED_KEYS = ("filled_bottles", "actual_bottles", "filled")
FIRST_KEYS = ("first_segment_bottles", "first_segment", "stopped_filled")
SECOND_KEYS = ("second_segment_bottles", "second_segment", "segment_2_filled", "remainder")


def _canonical(value, keys):
    if not isinstance(value, dict):
        return value
    merged = dict(value)
    for key in keys[1:]:
        if key not in merged:
            continue
        merged.setdefault(keys[0], merged[key])
        merged.pop(key, None)
    return merged


class TrayScan(BaseModel):
    tray_ref: catalog.Code
    lot_code: catalog.Code
    units: int = Field(ge=1, le=100_000, strict=True)
    segment: int | None = Field(default=None, ge=1, le=2, strict=True)

    @model_validator(mode="before")
    @classmethod
    def accept_aliases(cls, value):
        if isinstance(value, dict):
            value = _canonical(value, TRAY_KEYS)
            value = _canonical(value, LOT_KEYS)
            value = _canonical(value, UNIT_KEYS)
            value = _canonical(value, SEGMENT_KEYS)
        return value


class SealInput(BaseModel):
    """Bottle counts actually filled per line segment; these must total the original order."""

    segments: list[int] | None = None
    filled_bottles: list[int] | None = None
    first_segment_bottles: int | None = Field(default=None, ge=0, le=100_000, strict=True)
    second_segment_bottles: int | None = Field(default=None, ge=0, le=100_000, strict=True)

    @model_validator(mode="before")
    @classmethod
    def accept_aliases(cls, value):
        if isinstance(value, dict):
            value = _canonical(value, SEGMENTS_KEYS)
            value = _canonical(value, FILLED_KEYS)
            value = _canonical(value, FIRST_KEYS)
            value = _canonical(value, SECOND_KEYS)
        return value

    def counts(self):
        if self.segments is not None:
            return [int(value) for value in self.segments]
        if self.filled_bottles is not None:
            return [int(value) for value in self.filled_bottles]
        if self.first_segment_bottles is not None and self.second_segment_bottles is not None:
            return [int(self.first_segment_bottles), int(self.second_segment_bottles)]
        return None


def loads(conn, code):
    return conn.execute(
        "SELECT * FROM hopper_loads WHERE run_code=%s ORDER BY segment,tray_ref", (code,)
    ).fetchall()


def load(conn, run, data, actor):
    if data.lot_code != run["lot_code"]:
        raise DomainError(409, "Cross-lot commingling is prohibited even for the same cork material")
    current = neck_changes.current_segment(conn, run["code"])
    if data.segment is not None and data.segment != current:
        raise DomainError(409, "Tray scan names a line segment that is not running")
    lot = catalog.lot(conn, data.lot_code, lock=True)
    catalog.require_clear(lot)
    remaining = run["bottles"] - sum(tray["units"] for tray in loads(conn, run["code"]))
    if data.units > min(remaining, lot["available"]):
        raise DomainError(409, "Tray quantity exceeds run balance or available cork stock")
    row = conn.execute(
        "INSERT INTO hopper_loads(tray_ref,run_code,lot_code,units,scanned_by,segment) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.tray_ref, run["code"], data.lot_code, data.units, actor, current),
    ).fetchone()
    conn.execute("UPDATE cork_lots SET available=available-%s WHERE code=%s", (data.units, data.lot_code))
    return row


def _second_count(conn, run, data, change):
    counts = data.counts()
    if counts is not None:
        if len(counts) != 2:
            raise DomainError(409, "A switched run closes on two counts: stopped bottles plus the remainder")
        if counts[0] != change["stopped_filled"]:
            raise DomainError(409, "The first segment is fixed at the bottles logged when its neck changed")
        return counts[1]
    if data.second_segment_bottles is not None:
        return int(data.second_segment_bottles)
    return run["bottles"] - change["stopped_filled"]


def _close(conn, run, actor):
    return conn.execute(
        "UPDATE bottling_runs SET sealed_by=%s WHERE code=%s RETURNING *", (actor, run["code"])
    ).fetchone()


def _require_live_release(conn, trial_code, neck_code):
    """Closing credentials: the segment's release must exist and match its neck."""
    row = conn.execute(
        "SELECT r.release_ref,t.neck_code,t.phase FROM lot_fit_releases r "
        "JOIN cork_trials t ON t.code=r.trial_code WHERE r.trial_code=%s", (trial_code,)
    ).fetchone()
    if row is None or row["phase"] != "released":
        raise DomainError(409, "Segment has no live lot release to seal against")
    if row["neck_code"] != neck_code:
        raise DomainError(409, "Segment release belongs to a different bottle neck")
    return row["release_ref"]


def seal(conn, run, data, actor):
    catalog.require_clear(catalog.lot(conn, run["lot_code"], lock=True))
    seals = neck_changes.segment_seals(conn, run["code"])
    if not neck_changes.has_change(conn, run["code"]):
        if 1 in seals:
            raise DomainError(409, "The line segment was already sealed")
        if data.counts() not in (None, [run["bottles"]]):
            raise DomainError(409, "An unswitched run fills exactly its planned bottle count")
        if sum(tray["units"] for tray in loads(conn, run["code"])) != run["bottles"]:
            raise DomainError(409, "Scanned trays must cover exactly the planned bottle count")
        release = _require_live_release(conn, run["released_trial"], run["neck_code"])
        conn.execute(
            "INSERT INTO bottling_segment_seals(run_code,seq,trial_code,release_ref,filled_bottles,sealed_by) "
            "VALUES (%s,1,%s,%s,%s,%s)",
            (run["code"], run["released_trial"], release, run["bottles"], actor),
        )
        return _close(conn, run, actor)

    if 2 in seals:
        raise DomainError(409, "Both line segments were already sealed")
    change = neck_changes.change_row(conn, run["code"])
    filled = _second_count(conn, run, data, change)
    capacity = change["hopper_carry"] + neck_changes.loaded(conn, run["code"], 2)
    if filled > capacity:
        raise DomainError(409, "Second segment cannot fill more bottles than its hopper held")
    if change["stopped_filled"] + filled != run["bottles"]:
        raise DomainError(409, "The two segment bottle counts must total the original order")
    release = _require_live_release(conn, change["to_trial"], change["neck_code"])
    conn.execute(
        "INSERT INTO bottling_segment_seals(run_code,seq,trial_code,release_ref,filled_bottles,sealed_by) "
        "VALUES (%s,2,%s,%s,%s,%s)",
        (run["code"], change["to_trial"], release, filled, actor),
    )
    return _close(conn, run, actor)
