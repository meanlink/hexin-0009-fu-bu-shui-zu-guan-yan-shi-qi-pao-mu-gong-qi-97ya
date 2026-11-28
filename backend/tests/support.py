from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Shanghai")
ACTOR = "admin@demo.test"


def at(day, hour):
    return datetime(2026, 11, day, hour, tzinfo=LOCAL)


def make_order(code, circuit, starts, duration=1, reserve=0, title="测试演出", publish=True):
    from airlock.dispatch import add
    from airlock.release import publish as release
    from airlock.schemas import DispatchForm
    from infra.db import tx
    form = DispatchForm(code=code, circuit_code=circuit, title=title,
                        starts=starts, duration_hours=duration, reserve_lpm=reserve)
    with tx() as db:
        add(db, form)
    if publish:
        with tx() as db:
            release(db, code, ACTOR)


def publish_order(code):
    from airlock.release import publish
    from infra.db import tx
    with tx() as db:
        return publish(db, code, ACTOR)


def do_swap(first, second):
    from airlock.schemas import SwapForm
    from airlock.swap import swap
    from infra.db import tx
    with tx() as db:
        return swap(db, SwapForm(first=first, second=second), ACTOR)


def register_usage(code, measured):
    from airlock.schemas import UsageForm
    from airlock.usage import record_usage
    from infra.db import tx
    with tx() as db:
        return record_usage(db, UsageForm(dispatch_code=code, measured_lpm=measured), "operator@demo.test")


def order(code):
    from airlock.dispatch import by_code
    from infra.db import tx
    with tx() as db:
        return by_code(db, code)


def reserved_hours(code):
    from infra.db import tx
    with tx() as db:
        return db.all("SELECT * FROM dispatched_hours WHERE dispatch_code = %s ORDER BY hour", (code,))


def free_at(hour):
    from airlock.forecasting import load_at
    from airlock.telemetry import control
    from infra.db import tx
    with tx() as db:
        revision = control(db)
        forecast = db.one("SELECT headroom_lpm FROM flow_forecast WHERE revision = %s AND hour = %s",
                          (revision, hour))
        booked = sum(item["reserved_lpm"] for item in load_at(db, hour))
        return forecast["headroom_lpm"] - booked


def dispatch_count():
    from infra.db import tx
    with tx() as db:
        return db.one("SELECT COUNT(*) AS n FROM dispatches")["n"]


def wipe_dispatches():
    from infra.db import tx
    with tx() as db:
        db.execute("DELETE FROM dispatched_hours")
        db.execute("DELETE FROM usage_log")
        db.execute("DELETE FROM dispatches")


def add_circuit(code, demand, rest=0):
    from airlock.circuits import add_circuit as register
    from airlock.schemas import CircuitForm
    from infra.db import tx
    with tx() as db:
        return register(db, CircuitForm(code=code, name=f"测试回路{code}", cabinet="测试柜",
                                        demand_lpm=demand, rest_hours=rest))


def extend_readings(days=3, headroom=250.0):
    from airlock.forecasting import calculate
    from airlock.telemetry import control
    from infra.db import tx
    with tx() as db:
        last = db.one("SELECT MAX(hour) AS hour FROM pressure_log")["hour"]
        rows = 0
        for step in range(1, days * 24 + 1):
            rows += db.execute(
                """INSERT INTO pressure_log(hour,gauge_kpa,headroom_lpm) VALUES (%s,%s,%s)
                   ON CONFLICT (hour) DO NOTHING""",
                (last + timedelta(hours=step), 190.0, headroom),
            )
        db.execute("UPDATE feed_control SET revision = revision + %s WHERE id = 1", (rows,))
        revision = control(db)
    calculate({"revision": revision})
    return revision
