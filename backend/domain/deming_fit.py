"""Estimate pull force with errors in both conditioned gap and test force."""
from hashlib import sha256
import json
import math

import numpy as np

from core.errors import DomainError


def fit(samples, gap):
    if len(samples) < 8:
        raise DomainError(409, "Eight paired gauge coupons are required for this material and humidity band")
    xa, xb, ya, yb = (np.array([item[key] for item in samples]) for key in ("gap_a", "gap_b", "force_a", "force_b"))
    x, y = (xa + xb) / 2, (ya + yb) / 2
    if not x.min() <= gap <= x.max():
        raise DomainError(409, "Conditioned gap is outside observed calibration span")
    vx = float(np.mean(np.square(xa-xb))) / 2
    vy = float(np.mean(np.square(ya-yb))) / 2
    if vx <= 1e-10 or vy <= 1e-10:
        raise DomainError(409, "Both measurement systems need nonzero repeatability evidence")
    ratio = vy / vx
    sxx, sxy, syy = np.cov(x, y, ddof=0)[[0, 0, 1], [0, 1, 1]]
    if sxy <= 1e-9:
        raise DomainError(409, "Gauge coupons have no usable positive pull-force relationship")
    center = syy-ratio*sxx
    slope = (center + math.hypot(center, 2 * math.sqrt(ratio) * sxy)) / (2 * sxy)
    prediction = y.mean() + slope * (gap - x.mean())
    if prediction <= 0:
        raise DomainError(409, "Model predicted a nonphysical pull force")
    digest = sha256(json.dumps(samples, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return float(prediction), float(slope), ratio, len(samples), digest
