"""Cork specification, fit trials and production traceability APIs."""
from fastapi import APIRouter

from domain import bench_routes, bottling_routes, catalog_routes, trial_routes

router = APIRouter()
for module in (catalog_routes, bench_routes, trial_routes, bottling_routes):
    router.include_router(module.router)
