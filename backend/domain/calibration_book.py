"""Matched specimens from two gauges at the same controlled humidity band."""
from pydantic import BaseModel, Field

from domain.catalog import Code, Material

Humidity = int


class MeterPair(BaseModel):
    coupon: Code
    material: Material
    humidity_pct: Humidity = Field(ge=40, le=80, strict=True)
    gap_a: float = Field(ge=.1, le=10)
    gap_b: float = Field(ge=.1, le=10)
    force_a: float = Field(ge=10, le=800)
    force_b: float = Field(ge=10, le=800)


def band(humidity):
    return humidity // 5 * 5


def add(conn, data):
    return conn.execute(
        "INSERT INTO paired_gauge_samples(coupon,material,humidity_band,gap_a,gap_b,force_a,force_b) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.coupon, data.material.value, band(data.humidity_pct), data.gap_a, data.gap_b, data.force_a, data.force_b),
    ).fetchone()


def samples(conn, material, humidity):
    return conn.execute(
        "SELECT coupon,gap_a,gap_b,force_a,force_b FROM paired_gauge_samples "
        "WHERE material=%s AND humidity_band=%s ORDER BY coupon LIMIT 160",
        (material, band(humidity)),
    ).fetchall()
