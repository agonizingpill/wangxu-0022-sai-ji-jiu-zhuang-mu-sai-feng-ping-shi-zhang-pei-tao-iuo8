"""Split a bottling run onto a second bottle neck, carrying hopper corks over."""
from decimal import Decimal
from hashlib import sha256
import json

from pydantic import BaseModel, Field, model_validator

from core.errors import DomainError
from domain import calibration_book, catalog, deming_fit

PULL_KEYS = ("sample_code", "sample", "sample_ref", "pull_sample", "code")
FORCE_KEYS = ("actual_pull_n", "pull_n", "pull_force_n", "force_n", "actual_pull", "pull")
HUMIDITY_KEYS = ("humidity_pct", "humidity")

TRAY_KEYS = ("tray_ref", "tray", "tray_code", "tray_id", "ref")
UNIT_KEYS = ("units", "count", "quantity", "qty", "corks")
LOT_KEYS = ("lot_code", "lot")

CHANGE_KEYS = ("change_ref", "change_id", "change_code", "switch_ref", "ref", "code")
NECK_KEYS = ("neck_code", "new_neck", "new_neck_code", "to_neck", "neck")
STOPPED_KEYS = ("stopped_filled", "filled_bottles", "actual_filled", "filled",
                "stopped_bottles", "stop_filled", "bottles_filled")
PULLS_KEYS = ("pulls", "physical_pulls", "pull_checks", "checks")
LOADS_KEYS = ("loads", "trays", "tray_loads", "hopper_loads", "scans")
TRIAL_KEYS = ("trial_code", "new_trial", "new_trial_code", "released_trial", "to_trial")
RELEASE_KEYS = ("release_ref", "new_release", "new_release_ref", "to_release", "release")
CORK_KEYS = ("measured_cork_mm", "cork_mm", "conditioned_mm")


def _canonical(value, keys):
    """Map the first present alternative key onto the canonical (first) one."""
    if not isinstance(value, dict):
        return value
    merged = dict(value)
    for key in keys[1:]:
        if key not in merged:
            continue
        merged.setdefault(keys[0], merged[key])
        merged.pop(key, None)
    return merged


class NewPull(BaseModel):
    """One physical pull made against the replacement bottle neck."""

    sample_code: catalog.Code
    actual_pull_n: catalog.Force
    humidity_pct: int | None = Field(default=None, ge=40, le=80, strict=True)

    @model_validator(mode="before")
    @classmethod
    def accept_aliases(cls, value):
        if isinstance(value, dict):
            value = _canonical(value, PULL_KEYS)
            value = _canonical(value, FORCE_KEYS)
            value = _canonical(value, HUMIDITY_KEYS)
        return value


class SegmentLoad(BaseModel):
    """One tray of corks scanned onto the new line segment."""

    tray_ref: catalog.Code
    units: int = Field(ge=1, le=100_000, strict=True)
    lot_code: catalog.Code | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_aliases(cls, value):
        if isinstance(value, dict):
            value = _canonical(value, TRAY_KEYS)
            value = _canonical(value, UNIT_KEYS)
            value = _canonical(value, LOT_KEYS)
        return value


class NeckChangePlan(BaseModel):
    """The run's one bottle-neck switch, filed together with its first new trays."""

    change_ref: catalog.Code
    neck_code: catalog.Code
    stopped_filled: int = Field(ge=0, le=100_000, strict=True)
    pulls: list[NewPull] = Field(default_factory=list)
    loads: list[SegmentLoad] = Field(default_factory=list)
    trial_code: catalog.Code | None = None
    release_ref: catalog.Code | None = None
    measured_cork_mm: Decimal | None = Field(default=None, ge=16, le=35, decimal_places=2)

    @model_validator(mode="before")
    @classmethod
    def accept_aliases(cls, value):
        """Accept the change nested under its own key and with everyday field names."""
        if not isinstance(value, dict):
            return value
        for wrapper in ("neck_change", "change", "neck_change_plan", "switch"):
            inner = value.get(wrapper)
            if isinstance(inner, dict):
                merged = {**value, **inner}
                for key in ("neck_change", "change", "neck_change_plan", "switch"):
                    merged.pop(key, None)
                value = merged
                break
        for keys in (CHANGE_KEYS, NECK_KEYS, STOPPED_KEYS, PULLS_KEYS, LOADS_KEYS,
                     TRIAL_KEYS, RELEASE_KEYS, CORK_KEYS):
            value = _canonical(value, keys)
        return value

    @model_validator(mode="after")
    def distinct_pull_samples(self):
        codes = [pull.sample_code for pull in self.pulls]
        if len(set(codes)) != len(codes):
            raise ValueError("Each physical pull needs its own bottle")
        return self


def _digest(data, run):
    """Fingerprint the submitted change so a replayed request cannot silently alter it."""
    payload = {
        "change_ref": data.change_ref,
        "neck_code": data.neck_code,
        "stopped_filled": int(data.stopped_filled),
        "pulls": sorted(
            (
                {
                    "sample_code": pull.sample_code,
                    "actual_pull_n": format(Decimal(pull.actual_pull_n).quantize(Decimal("0.01")), "f"),
                    "humidity_pct": pull.humidity_pct,
                }
                for pull in data.pulls
            ),
            key=lambda pull: pull["sample_code"],
        ),
        "loads": sorted(
            (
                {
                    "tray_ref": load.tray_ref,
                    "units": int(load.units),
                    "lot_code": load.lot_code or run["lot_code"],
                }
                for load in data.loads
            ),
            key=lambda load: load["tray_ref"],
        ),
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def run_row(conn, code):
    row = conn.execute(
        "SELECT b.code,b.bottles,b.released_trial,b.sealed_by,t.lot_code,t.neck_code,"
        "t.measured_cork_mm,t.humidity_pct,l.material,l.available,l.quarantine_note "
        "FROM bottling_runs b JOIN cork_trials t ON b.released_trial=t.code "
        "JOIN cork_lots l ON t.lot_code=l.code WHERE b.code=%s", (code,)
    ).fetchone()
    if row is None:
        raise DomainError(404, "Bottling run not found")
    return row


def release_ref(conn, trial_code):
    row = conn.execute(
        "SELECT release_ref FROM lot_fit_releases WHERE trial_code=%s", (trial_code,)
    ).fetchone()
    if row is None:
        raise DomainError(409, "Lot release is not on file for this trial")
    return row["release_ref"]


def loaded(conn, code, seq=None):
    query = "SELECT units FROM hopper_loads WHERE run_code=%s"
    params = [code]
    if seq is not None:
        query += " AND segment=%s"
        params.append(seq)
    return sum(row["units"] for row in conn.execute(query, tuple(params)).fetchall())


def change_row(conn, code):
    return conn.execute("SELECT * FROM run_neck_changes WHERE run_code=%s", (code,)).fetchone()


def has_change(conn, code):
    return change_row(conn, code) is not None


def current_segment(conn, code):
    return 2 if has_change(conn, code) else 1


def segment_seals(conn, code):
    return {
        row["seq"]: row for row in conn.execute(
            "SELECT * FROM bottling_segment_seals WHERE run_code=%s", (code,)
        ).fetchall()
    }


def segments(conn, code):
    """Every line segment with the lot release in force for it."""
    run = run_row(conn, code)
    change = change_row(conn, code)
    seals = segment_seals(conn, code)
    rows = [_segment(conn, code, 1, run["neck_code"], run["released_trial"], seals.get(1))]
    if change:
        rows.append(_segment(conn, code, 2, change["neck_code"], change["to_trial"], seals.get(2)))
    return rows


def _segment(conn, code, seq, neck_code, trial_code, seal):
    hopper = loaded(conn, code, seq)
    filled = seal["filled_bottles"] if seal else None
    return {
        "seq": seq,
        "segment": seq,
        "neck_code": neck_code,
        "trial_code": trial_code,
        "release_ref": release_ref(conn, trial_code),
        "units_loaded": hopper,
        "hopper_units": hopper,
        "filled_bottles": filled,
        "bottles": filled,
        "sealed_by": seal["sealed_by"] if seal else None,
        "sealed_at": seal["sealed_at"] if seal else None,
    }


def fill_totals(conn, code):
    rows = segments(conn, code)
    filled = [row["filled_bottles"] for row in rows]
    complete = all(value is not None for value in filled)
    order = run_row(conn, code)["bottles"]
    total = sum(value for value in filled if value is not None)
    return {
        "segment_bottles": filled,
        "filled_total": total if complete else None,
        "order_bottles": order,
        "match": complete and total == order,
    }


def view(conn, code):
    change = change_row(conn, code)
    if change is None:
        raise DomainError(409, "No neck change was filed for this run")
    run = conn.execute(
        "SELECT code,bottles,released_trial,sealed_by FROM bottling_runs WHERE code=%s", (code,)
    ).fetchone()
    rows = conn.execute(
        "SELECT * FROM hopper_loads WHERE run_code=%s ORDER BY segment,tray_ref", (code,)
    ).fetchall()
    second = [row for row in rows if row["segment"] == 2]
    totals = fill_totals(conn, code)
    return {
        "run_code": code,
        "run": run,
        "change": change,
        "neck_change": change,
        "change_ref": change["change_ref"],
        "stopped_filled": change["stopped_filled"],
        "hopper_carry": change["hopper_carry"],
        "carry_over": change["hopper_carry"],
        "segments": segments(conn, code),
        "loads": rows,
        "tray_loads": second,
        "second_segment_loads": second,
        "bottles": run["bottles"],
        **totals,
    }


def _pull_ok(neck, force):
    return float(neck["min_pull_n"]) <= float(force) <= float(neck["max_pull_n"])


def _supplied_checks(data, run, neck):
    checks = []
    for pull in data.pulls:
        humidity = pull.humidity_pct if pull.humidity_pct is not None else int(run["humidity_pct"])
        if calibration_book.band(humidity) != calibration_book.band(run["humidity_pct"]):
            raise DomainError(409, "Replacement neck pulls must stay in the conditioning humidity band")
        forced = Decimal(pull.actual_pull_n).quantize(Decimal("0.01"))
        if not _pull_ok(neck, forced):
            raise DomainError(409, "A replacement neck pull check falls outside the neck pull range")
        checks.append({"sample_code": pull.sample_code, "humidity_pct": humidity, "actual_pull_n": forced})
    return checks


def _screen(conn, run, neck):
    """Estimate the new neck's pull from the original cork and original paired readings."""
    gap = float(run["measured_cork_mm"]) - float(neck["bore_mm"])
    if gap <= 0:
        raise DomainError(409, "The conditioned cork would not exceed the replacement neck bore")
    references = calibration_book.samples(conn, run["material"], run["humidity_pct"])
    if len(references) < 8:
        raise DomainError(
            409, "The original paired gauge readings do not cover this material and humidity band"
        )
    try:
        prediction, slope, ratio, count, digest = deming_fit.fit(references, gap)
    except DomainError as exc:
        raise DomainError(409, f"Replacement neck screening failed: {exc.detail}") from None
    if not _pull_ok(neck, prediction):
        raise DomainError(409, "Replacement neck prediction falls outside its pull range")
    return prediction, slope, ratio, count, digest


def _check_loads(conn, run, data, available, remaining):
    """Stage at most the bottles not already covered by segment one, so totals reconcile."""
    total = sum(int(load.units) for load in data.loads)
    seen = set()
    for load in data.loads:
        if (load.lot_code or run["lot_code"]) != run["lot_code"]:
            raise DomainError(409, "Cross-lot commingling is prohibited even for the same cork material")
        if load.tray_ref in seen or conn.execute(
            "SELECT 1 FROM hopper_loads WHERE tray_ref=%s", (load.tray_ref,)
        ).fetchone():
            raise DomainError(409, "Tray already scanned for a bottling run")
        seen.add(load.tray_ref)
    if total > available:
        raise DomainError(409, "New segment trays exceed available cork stock")
    if total > remaining:
        raise DomainError(409, "New segment trays exceed the bottles not covered by segment one")
    return total


def _already_changed(conn, run_code, change_ref, digest):
    """A same-run, same-content reuse of the reference is a retry of the original filing."""
    prior = conn.execute(
        "SELECT * FROM run_neck_changes WHERE change_ref=%s", (change_ref,)
    ).fetchone()
    if prior is None:
        return prior
    if prior["run_code"] != run_code:
        raise DomainError(409, "Neck change reference was already used for a different run")
    if prior["request_digest"] != digest:
        raise DomainError(409, "Neck change reference was already used for a different request")
    return prior


def _find_trial(conn, data, run, neck):
    """Reuse a trial for this lot, cork and neck if one exists; a named code may start fresh."""
    if data.trial_code:
        trial = conn.execute("SELECT * FROM cork_trials WHERE code=%s", (data.trial_code,)).fetchone()
        if trial is not None:
            return trial
    return conn.execute(
        "SELECT t.* FROM cork_trials t LEFT JOIN lot_fit_releases r ON r.trial_code=t.code "
        "WHERE t.lot_code=%s AND t.neck_code=%s AND t.humidity_pct/5*5=%s "
        "AND abs(t.measured_cork_mm-%s)<=0.005 AND t.phase IN ('screened','released','held') "
        "ORDER BY (r.release_ref IS NOT NULL) DESC, t.code DESC LIMIT 1",
        (run["lot_code"], neck["code"], calibration_book.band(run["humidity_pct"]),
         run["measured_cork_mm"]),
    ).fetchone()


def _verify_trial(conn, run, neck, trial):
    if trial["lot_code"] != run["lot_code"]:
        raise DomainError(409, "Replacement neck trial must use the run's own supplier lot")
    if trial["neck_code"] != neck["code"]:
        raise DomainError(409, "Replacement neck trial is for a different bottle neck")
    if calibration_book.band(trial["humidity_pct"]) != calibration_book.band(run["humidity_pct"]):
        raise DomainError(409, "Replacement neck trial left the conditioning humidity band")
    if abs(Decimal(trial["measured_cork_mm"]) - Decimal(run["measured_cork_mm"])) > Decimal("0.005"):
        raise DomainError(409, "Replacement neck trial must use the original conditioned cork diameter")
    prediction = conn.execute(
        "SELECT estimated_pull_n FROM fitting_predictions WHERE trial_code=%s", (trial["code"],)
    ).fetchone()
    if prediction is None:
        raise DomainError(409, "Replacement neck trial was never screened")
    if not _pull_ok(neck, prediction["estimated_pull_n"]):
        raise DomainError(409, "Replacement neck prediction falls outside its pull range")
    if any(
        not _pull_ok(neck, row["actual_pull_n"])
        for row in conn.execute(
            "SELECT actual_pull_n FROM physical_pull_checks WHERE trial_code=%s", (trial["code"],)
        ).fetchall()
    ):
        raise DomainError(409, "A failing physical pull against the replacement neck still stands")


def _record_checks(conn, trial_code, checks):
    for check in checks:
        if conn.execute(
            "SELECT 1 FROM physical_pull_checks WHERE trial_code=%s AND sample_code=%s",
            (trial_code, check["sample_code"]),
        ).fetchone():
            continue
        conn.execute(
            "INSERT INTO physical_pull_checks(trial_code,sample_code,humidity_pct,actual_pull_n) "
            "VALUES (%s,%s,%s,%s)",
            (trial_code, check["sample_code"], check["humidity_pct"], check["actual_pull_n"]),
        )


def _passing_pulls(conn, trial_code, neck):
    rows = conn.execute(
        "SELECT actual_pull_n FROM physical_pull_checks WHERE trial_code=%s", (trial_code,)
    ).fetchall()
    if any(not _pull_ok(neck, row["actual_pull_n"]) for row in rows):
        raise DomainError(409, "A failing physical pull against the replacement neck still stands")
    if len(rows) < 3:
        raise DomainError(409, "Replacement neck needs three passing physical pull checks")


def _resolve(conn, data, run, neck, actor, trial):
    """Return (trial_code, release_ref); adopt the run's trial or issue a fresh one."""
    if trial is not None:
        _verify_trial(conn, run, neck, trial)
        _record_checks(conn, trial["code"], _supplied_checks(data, run, neck))
        _passing_pulls(conn, trial["code"], neck)
        if trial["phase"] == "released":
            return trial["code"], release_ref(conn, trial["code"])
        if trial["phase"] != "screened":
            raise DomainError(409, "Replacement neck trial is not eligible for release")
        release = data.release_ref or trial["code"]
        if conn.execute("SELECT 1 FROM lot_fit_releases WHERE release_ref=%s", (release,)).fetchone():
            raise DomainError(409, "Release reference already exists")
        conn.execute(
            "INSERT INTO lot_fit_releases(trial_code,release_ref,signed_by) VALUES (%s,%s,%s)",
            (trial["code"], release, actor),
        )
        conn.execute("UPDATE cork_trials SET phase='released' WHERE code=%s", (trial["code"],))
        return trial["code"], release

    checks = _supplied_checks(data, run, neck)
    if len(checks) < 3:
        raise DomainError(409, "Replacement neck needs three passing physical pull checks")
    prediction, slope, ratio, count, training_digest = _screen(conn, run, neck)
    trial_code = data.trial_code or data.release_ref or data.change_ref
    release = data.release_ref or data.trial_code or data.change_ref
    if conn.execute("SELECT 1 FROM cork_trials WHERE code=%s", (trial_code,)).fetchone():
        raise DomainError(409, "Replacement neck trial code already exists")
    if conn.execute("SELECT 1 FROM lot_fit_releases WHERE release_ref=%s", (release,)).fetchone():
        raise DomainError(409, "Release reference already exists")
    conn.execute(
        "INSERT INTO cork_trials(code,lot_code,neck_code,humidity_pct,measured_cork_mm,phase) "
        "VALUES (%s,%s,%s,%s,%s,'released')",
        (trial_code, run["lot_code"], neck["code"], run["humidity_pct"], run["measured_cork_mm"]),
    )
    conn.execute(
        "INSERT INTO fitting_predictions(trial_code,estimated_pull_n,slope,noise_ratio,n,training_digest) "
        "VALUES (%s,%s,%s,%s,%s,%s)",
        (trial_code, prediction, slope, ratio, count, training_digest),
    )
    _record_checks(conn, trial_code, checks)
    conn.execute(
        "INSERT INTO lot_fit_releases(trial_code,release_ref,signed_by) VALUES (%s,%s,%s)",
        (trial_code, release, actor),
    )
    return trial_code, release


def submit(conn, run, data, actor):
    """Book the switch and its trays in one transaction; a replay books nothing."""
    digest = _digest(data, run)
    prior = _already_changed(conn, run["code"], data.change_ref, digest)
    if prior is not None:
        return view(conn, run["code"]), True

    locked = conn.execute(
        "SELECT sealed_by FROM bottling_runs WHERE code=%s FOR UPDATE", (run["code"],)
    ).fetchone()
    if locked is None:
        raise DomainError(404, "Bottling run not found")
    if _already_changed(conn, run["code"], data.change_ref, digest) is not None:
        return view(conn, run["code"]), True
    if locked["sealed_by"]:
        raise DomainError(409, "Bottling run is already sealed")
    if has_change(conn, run["code"]):
        raise DomainError(409, "Bottling run already changed bottle necks once")
    if data.neck_code == run["neck_code"]:
        raise DomainError(409, "Replacement neck must differ from the run's current neck")
    lot = catalog.lot(conn, run["lot_code"], lock=True)
    catalog.require_clear(lot)
    neck = catalog.neck(conn, data.neck_code)
    if data.measured_cork_mm is not None and abs(
        Decimal(data.measured_cork_mm) - Decimal(run["measured_cork_mm"])
    ) > Decimal("0.005"):
        raise DomainError(409, "The change must use the original conditioned cork diameter")

    stopped = int(data.stopped_filled)
    first = loaded(conn, run["code"], 1)
    if stopped > first:
        raise DomainError(409, "Filled bottles exceed the corks already loaded into the hopper")
    if stopped >= run["bottles"]:
        raise DomainError(409, "No bottles remain for a second neck segment")
    carry = first - stopped

    total = _check_loads(conn, run, data, lot["available"], run["bottles"] - first)
    trial = _find_trial(conn, data, run, neck)
    to_trial, to_release = _resolve(conn, data, run, neck, actor, trial)

    for load in data.loads:
        conn.execute(
            "INSERT INTO hopper_loads(tray_ref,run_code,lot_code,units,scanned_by,segment) "
            "VALUES (%s,%s,%s,%s,%s,2)",
            (load.tray_ref, run["code"], run["lot_code"], load.units, actor),
        )
    if total:
        # Corks already in the hopper stay deducted; the carry-over returns no stock.
        conn.execute(
            "UPDATE cork_lots SET available=available-%s WHERE code=%s", (total, run["lot_code"])
        )

    from_release = release_ref(conn, run["released_trial"])
    conn.execute(
        "INSERT INTO run_neck_changes(run_code,change_ref,request_digest,from_trial,from_release_ref,"
        "to_trial,to_release_ref,neck_code,stopped_filled,hopper_carry,changed_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (run["code"], data.change_ref, digest, run["released_trial"], from_release,
         to_trial, to_release, data.neck_code, stopped, carry, actor),
    )
    conn.execute(
        "INSERT INTO bottling_segment_seals(run_code,seq,trial_code,release_ref,filled_bottles,sealed_by) "
        "VALUES (%s,1,%s,%s,%s,%s)",
        (run["code"], run["released_trial"], from_release, stopped, actor),
    )
    return view(conn, run["code"]), False
