"""Bind a conditioned cork specimen to exactly one supplier lot and neck group."""
from decimal import Decimal

from pydantic import BaseModel, Field

from core.errors import DomainError
from core.jobs import enqueue
from domain import calibration_book, catalog, deming_fit


class TrialInput(BaseModel):
    code: catalog.Code
    lot_code: catalog.Code
    neck_code: catalog.Code
    humidity_pct: int = Field(ge=40, le=80, strict=True)
    measured_cork_mm: Decimal = Field(ge=16, le=35, decimal_places=2)


def fetch(conn, code, *, lock=False):
    suffix = " FOR UPDATE" if lock else ""
    row = conn.execute("SELECT * FROM cork_trials WHERE code=%s" + suffix, (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Conditioned fit trial not found")
    return row


def submit(conn, data):
    lot = catalog.lot(conn, data.lot_code, lock=True)
    catalog.require_clear(lot)
    neck = catalog.neck(conn, data.neck_code)
    if data.measured_cork_mm <= neck["bore_mm"]:
        raise DomainError(409, "Conditioned cork must exceed the measured neck bore")
    # Reject missing calibration before queuing because the underlying trial is immutable.
    references = calibration_book.samples(conn, lot["material"], data.humidity_pct)
    if len(references) < 8:
        raise DomainError(409, "Eight paired gauge coupons are required for this material and humidity band")
    trial = conn.execute(
        "INSERT INTO cork_trials(code,lot_code,neck_code,humidity_pct,measured_cork_mm) VALUES (%s,%s,%s,%s,%s) "
        "RETURNING *",
        (data.code, data.lot_code, data.neck_code, data.humidity_pct, data.measured_cork_mm),
    ).fetchone()
    job = enqueue(conn, "predict_cork_pull", {"code": data.code})
    return {"trial": trial, "job": job}


def screen(conn, code):
    trial = fetch(conn, code, lock=True)
    lot = catalog.lot(conn, trial["lot_code"], lock=True)
    neck = catalog.neck(conn, trial["neck_code"])
    references = calibration_book.samples(conn, lot["material"], trial["humidity_pct"])
    gap = float(trial["measured_cork_mm"] - neck["bore_mm"])
    prediction, slope, ratio, count, digest = deming_fit.fit(references, gap)
    passed = float(neck["min_pull_n"]) <= prediction <= float(neck["max_pull_n"]) and not lot["quarantine_note"]
    phase = "screened" if passed else "held"
    conn.execute("UPDATE cork_trials SET phase=%s WHERE code=%s", (phase, code))
    evidence = conn.execute(
        "INSERT INTO fitting_predictions(trial_code,estimated_pull_n,slope,noise_ratio,n,training_digest) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *", (code, prediction, slope, ratio, count, digest),
    ).fetchone()
    return {"phase": phase, **evidence}
