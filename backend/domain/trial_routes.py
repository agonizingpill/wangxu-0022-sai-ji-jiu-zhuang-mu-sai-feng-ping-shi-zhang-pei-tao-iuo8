"""Submit a conditioned fit, add bench pulls and sign the fit release."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import catalog, compatibility_release, compatibility_trials, physical_pulls

router = APIRouter(prefix="/trials", tags=["Conditioning and neck fitting"])


@router.post("", status_code=202)
def submit(data: compatibility_trials.TrialInput, _user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return compatibility_trials.submit(conn, data)


@router.get("/{code}")
def trial(code: catalog.Code, _user=Depends(allow())):
    with transaction() as conn:
        record = compatibility_trials.fetch(conn, code)
        prediction = conn.execute("SELECT * FROM fitting_predictions WHERE trial_code=%s", (code,)).fetchone()
        release = conn.execute("SELECT * FROM lot_fit_releases WHERE trial_code=%s", (code,)).fetchone()
        return {"trial": record, "prediction": prediction, "pulls": physical_pulls.observations(conn, code),
                "release": release}


@router.post("/{code}/pulls", status_code=201)
def pull(code: catalog.Code, data: physical_pulls.PullCheck, _user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return physical_pulls.observe(conn, code, data)


@router.post("/{code}/release", status_code=201)
def release(code: catalog.Code, data: compatibility_release.ReleaseInput, user=Depends(allow("admin"))):
    with transaction() as conn:
        return compatibility_release.issue(conn, code, data, user["username"])
