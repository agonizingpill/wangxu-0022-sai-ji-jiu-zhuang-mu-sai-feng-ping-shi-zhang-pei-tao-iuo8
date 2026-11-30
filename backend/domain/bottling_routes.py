"""Open, load, switch necks and seal traceable bottling runs."""
from fastapi import APIRouter, Body, Depends

from core.access import allow
from core.db import transaction
from domain import bottling_runs, catalog, hopper_ledger, neck_changes

router = APIRouter(prefix="/bottling", tags=["Bottling traceability"])


def _change(code, data, user):
    with transaction() as conn:
        record = neck_changes.run_row(conn, code)
        result, _replayed = neck_changes.submit(conn, record, data, user["username"])
        return result


def _change_view(code):
    with transaction() as conn:
        return neck_changes.view(conn, code)


@router.post("", status_code=201)
def plan(data: bottling_runs.BottlingPlan, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return bottling_runs.create(conn, data)


@router.get("/{code}")
def run(code: catalog.Code, _user=Depends(allow())):
    with transaction() as conn:
        record = bottling_runs.fetch(conn, code)
        return {
            "run": record,
            "loads": hopper_ledger.loads(conn, code),
            "segments": neck_changes.segments(conn, code),
        }


@router.post("/{code}/loads", status_code=201)
def load(code: catalog.Code, data: hopper_ledger.TrayScan, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return hopper_ledger.load(conn, bottling_runs.fetch(conn, code, change=True), data, user["username"])


@router.post("/{code}/neck-change", status_code=201)
def change_neck(code: catalog.Code, data: neck_changes.NeckChangePlan,
                user=Depends(allow("admin"))):
    """File the run's one bottle-neck switch together with its first new trays."""
    return _change(code, data, user)


@router.post("/{code}/neck-changes", status_code=201, include_in_schema=False)
def change_neck_alias(code: catalog.Code, data: neck_changes.NeckChangePlan,
                      user=Depends(allow("admin"))):
    return _change(code, data, user)


@router.post("/{code}/switch-neck", status_code=201, include_in_schema=False)
def switch_neck(code: catalog.Code, data: neck_changes.NeckChangePlan,
                user=Depends(allow("admin"))):
    return _change(code, data, user)


@router.get("/{code}/neck-change")
def neck_change(code: catalog.Code, _user=Depends(allow())):
    return _change_view(code)


@router.get("/{code}/neck-changes")
def neck_changes_view(code: catalog.Code, _user=Depends(allow())):
    return _change_view(code)


@router.post("/{code}/seal")
def seal(code: catalog.Code, data: hopper_ledger.SealInput | None = Body(default=None),
         user=Depends(allow("admin"))):
    with transaction() as conn:
        return hopper_ledger.seal(
            conn, bottling_runs.fetch(conn, code, change=True),
            data or hopper_ledger.SealInput(), user["username"],
        )
