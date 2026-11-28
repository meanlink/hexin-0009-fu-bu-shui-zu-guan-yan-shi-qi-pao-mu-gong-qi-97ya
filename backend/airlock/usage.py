from datetime import datetime, timezone
from math import ceil

from fastapi import HTTPException

from airlock.circuits import circuit_by_code
from airlock.dispatch import by_code
from airlock.models import USAGE_MIN_SAMPLES, USAGE_QUANTILE, DispatchState


def estimate_value(measured, calibrated):
    if len(measured) < USAGE_MIN_SAMPLES:
        return calibrated, "calibrated"
    rank = max(1, ceil(USAGE_QUANTILE * len(measured)))
    return sorted(measured)[rank - 1], "p90"


def estimate(db, circuit_code):
    circuit = circuit_by_code(db, circuit_code)
    measured = [row["measured_lpm"] for row in db.all(
        "SELECT measured_lpm FROM usage_log WHERE circuit_code = %s", (circuit_code,),
    )]
    value, basis = estimate_value(measured, circuit["demand_lpm"])
    return {
        "circuit_code": circuit_code,
        "samples": len(measured),
        "basis": basis,
        "estimate_lpm": value,
        "calibrated_lpm": circuit["demand_lpm"],
    }


def record_usage(db, form, actor):
    dispatch = by_code(db, form.dispatch_code)
    if dispatch["state"] != DispatchState.PUBLISHED:
        raise HTTPException(409, "只有已发布的场次才能登记演后实测用气")
    ends = dispatch["starts"].timestamp() + dispatch["duration_hours"] * 3600
    if ends > datetime.now(timezone.utc).timestamp():
        raise HTTPException(409, "演出尚未结束，演后才能登记实测用气")
    count = db.execute(
        """INSERT INTO usage_log(dispatch_code,circuit_code,measured_lpm,recorded_by)
           VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (form.dispatch_code, dispatch["circuit_code"], form.measured_lpm, actor),
    )
    if not count:
        raise HTTPException(409, "该场次已登记实测用气，避免重复入表")
    return estimate(db, dispatch["circuit_code"])


def board(db):
    rows = []
    for circuit in db.all("SELECT * FROM air_circuits ORDER BY code"):
        recent = db.all(
            """SELECT u.dispatch_code, u.measured_lpm, u.recorded_by, u.recorded_at
               FROM usage_log u WHERE u.circuit_code = %s
               ORDER BY u.recorded_at DESC, u.id DESC LIMIT 5""",
            (circuit["code"],),
        )
        rows.append({
            **estimate(db, circuit["code"]),
            "name": circuit["name"],
            "recent": recent,
        })
    return rows
