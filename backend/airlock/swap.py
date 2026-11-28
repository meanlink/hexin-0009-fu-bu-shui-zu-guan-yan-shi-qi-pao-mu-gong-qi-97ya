from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from airlock.dispatch import by_code, dispatcher_query
from airlock.forecasting import load_at
from airlock.models import DispatchState
from airlock.telemetry import control
from airlock.usage import estimate

LOCAL = ZoneInfo("Asia/Shanghai")


def clock(hour):
    return hour.astimezone(LOCAL).strftime("%m-%d %H:%M")


def span_hours(starts, duration_hours):
    return [starts + timedelta(hours=step) for step in range(duration_hours)]


def check_spacing(plan, others):
    starts = plan["starts"]
    ends = starts + timedelta(hours=plan["duration_hours"])
    rest = timedelta(hours=plan["rest_hours"])
    within_rest = False
    for other in others:
        other_end = other["starts"] + timedelta(hours=other["duration_hours"])
        if starts < other_end and other["starts"] < ends:
            raise HTTPException(409, f"同一回路已有开阀令（{other['code']}）")
        if starts < other_end + rest and other["starts"] < ends + rest:
            within_rest = True
    if within_rest:
        raise HTTPException(409, f"同一回路需保留 {plan['rest_hours']} 小时停阀复位")


def derive_code(db, base):
    for attempt in range(1, 20):
        suffix = "R" if attempt == 1 else f"R{attempt}"
        candidate = base[: 20 - len(suffix)] + suffix
        if not db.one("SELECT code FROM dispatches WHERE code = %s", (candidate,)):
            return candidate
    raise HTTPException(409, "无法为对调派生新档号")


def build_plans(first, second, estimates):
    return [
        {
            "replaces": first["code"],
            "circuit_code": first["circuit_code"],
            "title": first["title"],
            "starts": second["starts"],
            "duration_hours": first["duration_hours"],
            "reserve_lpm": first["reserve_lpm"],
            "rest_hours": first["rest_hours"],
            "claim_lpm": estimates[first["circuit_code"]] + first["reserve_lpm"],
        },
        {
            "replaces": second["code"],
            "circuit_code": second["circuit_code"],
            "title": second["title"],
            "starts": first["starts"],
            "duration_hours": second["duration_hours"],
            "reserve_lpm": second["reserve_lpm"],
            "rest_hours": second["rest_hours"],
            "claim_lpm": estimates[second["circuit_code"]] + second["reserve_lpm"],
        },
    ]


def check_capacity(db, revision, plans, retired):
    claim_at = {}
    for plan in plans:
        for hour in span_hours(plan["starts"], plan["duration_hours"]):
            claim_at[hour] = claim_at.get(hour, 0) + plan["claim_lpm"]
    for hour in sorted(claim_at):
        forecast = db.one(
            "SELECT headroom_lpm FROM flow_forecast WHERE revision = %s AND hour = %s", (revision, hour),
        )
        if not forecast:
            raise HTTPException(409, f"{clock(hour)} 暂无当前版本的预测，请先刷新预测或调整档期")
        bookings = [item for item in load_at(db, hour) if item["code"] not in retired]
        free = max(0, forecast["headroom_lpm"] - sum(item["reserved_lpm"] for item in bookings))
        if claim_at[hour] > free:
            raise HTTPException(
                409, f"{clock(hour)} 总管仅剩 {free} L/min，对调后需要 {claim_at[hour]} L/min",
            )


def replay(db, first, second):
    if first["state"] != DispatchState.CANCELED or second["state"] != DispatchState.CANCELED:
        return None
    orders = db.all(
        dispatcher_query() + " WHERE d.replaces_code IN (%s, %s) ORDER BY d.code",
        (first["code"], second["code"]),
    )
    if len(orders) != 2 or {order["replaces_code"] for order in orders} != {first["code"], second["code"]}:
        return None
    if any(order["state"] != DispatchState.PUBLISHED for order in orders):
        return None
    return orders


def swap(db, form, actor):
    if form.first == form.second:
        raise HTTPException(422, "对调需要两张不同的开阀令")
    revision = control(db, lock=True)
    pair = tuple(sorted([form.first, form.second]))
    db.all("SELECT code FROM dispatches WHERE code IN (%s, %s) ORDER BY code FOR UPDATE", pair)
    first, second = by_code(db, form.first), by_code(db, form.second)
    if first["state"] != DispatchState.PUBLISHED or second["state"] != DispatchState.PUBLISHED:
        orders = replay(db, first, second)
        if orders:
            return {"swapped": False, "orders": orders}
        raise HTTPException(409, "只有两场均已发布的演出才能对调开场时间")
    if first["starts"] == second["starts"]:
        raise HTTPException(409, "两场演出开场时间相同，无需对调")

    estimates = {
        code: estimate(db, code)["estimate_lpm"]
        for code in {first["circuit_code"], second["circuit_code"]}
    }
    plans = build_plans(first, second, estimates)
    for plan in plans:
        plan["code"] = derive_code(db, plan["replaces"])

    retired = {first["code"], second["code"]}
    others = db.all(
        """SELECT code, circuit_code, starts, duration_hours FROM dispatches
           WHERE state = 'published' AND code NOT IN (%s, %s)""",
        tuple(retired),
    )
    for plan, sibling in ((plans[0], plans[1]), (plans[1], plans[0])):
        relevant = [item for item in others if item["circuit_code"] == plan["circuit_code"]]
        if sibling["circuit_code"] == plan["circuit_code"]:
            relevant.append(sibling)
        check_spacing(plan, relevant)
    check_capacity(db, revision, plans, retired)

    for old in (first, second):
        db.execute(
            "UPDATE dispatches SET state = %s, canceled_at = CURRENT_TIMESTAMP WHERE code = %s",
            (DispatchState.CANCELED, old["code"]),
        )
    for plan in plans:
        db.execute(
            """INSERT INTO dispatches(code,circuit_code,title,starts,duration_hours,reserve_lpm,
               state,published_by,published_at,replaces_code)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP,%s)""",
            (
                plan["code"], plan["circuit_code"], plan["title"], plan["starts"],
                plan["duration_hours"], plan["reserve_lpm"],
                DispatchState.PUBLISHED, actor, plan["replaces"],
            ),
        )
        for hour in span_hours(plan["starts"], plan["duration_hours"]):
            db.execute(
                "INSERT INTO dispatched_hours(dispatch_code,hour,revision,reserved_lpm) VALUES (%s,%s,%s,%s)",
                (plan["code"], hour, revision, plan["claim_lpm"]),
            )
    return {"swapped": True, "orders": [by_code(db, plan["code"]) for plan in plans]}
