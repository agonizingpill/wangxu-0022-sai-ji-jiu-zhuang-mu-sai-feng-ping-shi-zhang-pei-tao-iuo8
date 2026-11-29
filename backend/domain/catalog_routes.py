"""Physical traceability and neck specifications."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import catalog

router = APIRouter(tags=["Supplier lots and bottle necks"])


@router.get("/cork-lots")
def lots(_user=Depends(allow())):
    with transaction() as conn:
        return {"lots": conn.execute("SELECT * FROM cork_lots ORDER BY code").fetchall()}


@router.post("/cork-lots", status_code=201)
def add_lot(data: catalog.LotInput, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return catalog.add_lot(conn, data)


@router.post("/cork-lots/{code}/quarantine")
def quarantine(code: catalog.Code, data: catalog.LotIsolation, _user=Depends(allow("admin"))):
    with transaction() as conn:
        catalog.lot(conn, code, lock=True)
        return conn.execute(
            "UPDATE cork_lots SET quarantine_note=COALESCE(quarantine_note,%s) WHERE code=%s RETURNING *",
            (data.note, code),
        ).fetchone()


@router.get("/neck-groups")
def necks(_user=Depends(allow())):
    with transaction() as conn:
        return {"neck_groups": conn.execute("SELECT * FROM neck_groups ORDER BY code").fetchall()}


@router.post("/neck-groups", status_code=201)
def add_neck(data: catalog.NeckInput, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return catalog.add_neck(conn, data)
