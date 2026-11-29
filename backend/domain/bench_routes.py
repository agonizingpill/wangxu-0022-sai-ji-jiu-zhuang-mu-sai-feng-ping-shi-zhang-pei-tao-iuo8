"""Gauge-pair maintenance and reference coverage."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.calibration_book import MeterPair, add

router = APIRouter(prefix="/bench", tags=["Paired gauges"])


@router.post("/coupons", status_code=201)
def register(data: MeterPair, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return add(conn, data)


@router.get("/coverage")
def coverage(_user=Depends(allow())):
    with transaction() as conn:
        return {"bands": conn.execute(
            "SELECT material,humidity_band,count(*) AS coupons FROM paired_gauge_samples "
            "GROUP BY material,humidity_band ORDER BY material,humidity_band"
        ).fetchall()}
