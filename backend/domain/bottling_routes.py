"""Open, load and seal traceable bottling runs."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import bottling_runs, catalog, hopper_ledger

router = APIRouter(prefix="/bottling", tags=["Bottling traceability"])


@router.post("", status_code=201)
def plan(data: bottling_runs.BottlingPlan, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return bottling_runs.create(conn, data)


@router.get("/{code}")
def run(code: catalog.Code, _user=Depends(allow())):
    with transaction() as conn:
        record = bottling_runs.fetch(conn, code)
        return {"run": record, "loads": hopper_ledger.loads(conn, code)}


@router.post("/{code}/loads", status_code=201)
def load(code: catalog.Code, data: hopper_ledger.TrayScan, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return hopper_ledger.load(conn, bottling_runs.fetch(conn, code, change=True), data, user["username"])


@router.post("/{code}/seal")
def seal(code: catalog.Code, user=Depends(allow("admin"))):
    with transaction() as conn:
        return hopper_ledger.seal(conn, bottling_runs.fetch(conn, code, change=True), user["username"])
