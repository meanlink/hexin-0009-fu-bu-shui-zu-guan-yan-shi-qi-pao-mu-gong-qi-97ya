import pytest
from fastapi import HTTPException

from support import (add_circuit, at, dispatch_count, do_swap, free_at, make_order,
                     order, register_usage, reserved_hours)


def test_swap_moves_both_shows_together(baseline):
    make_order("SA", "B3", at(25, 16), reserve=12)
    make_order("SB", "B7", at(25, 20), reserve=5)
    result = do_swap("SA", "SB")
    assert result["swapped"] is True
    new_a, new_b = result["orders"]

    assert order("SA")["state"] == "canceled"
    assert order("SB")["state"] == "canceled"
    assert new_a["state"] == new_b["state"] == "published"

    assert new_a["circuit_code"] == "B3"
    assert new_a["starts"] == at(25, 20)
    assert new_a["replaces_code"] == "SA"
    assert new_b["circuit_code"] == "B7"
    assert new_b["starts"] == at(25, 16)
    assert new_b["replaces_code"] == "SB"

    assert [(h["hour"], h["reserved_lpm"]) for h in reserved_hours(new_a["code"])] == [(at(25, 20), 100)]
    assert [(h["hour"], h["reserved_lpm"]) for h in reserved_hours(new_b["code"])] == [(at(25, 16), 100)]
    assert free_at(at(25, 16)) == 213 - 100
    assert free_at(at(25, 20)) == 243 - 100


def test_swap_uses_measured_p90_estimate(baseline):
    for index, hour in enumerate((0, 2, 4, 6, 8)):
        make_order(f"M{index}", "B3", at(25, hour))
    for index, measured in enumerate((90, 92, 95, 100, 110)):
        estimate = register_usage(f"M{index}", measured)
    assert estimate["basis"] == "p90"
    assert estimate["samples"] == 5
    assert estimate["estimate_lpm"] == 110

    make_order("SA", "B3", at(25, 16), reserve=12)
    make_order("SB", "B7", at(25, 20), reserve=5)
    result = do_swap("SA", "SB")
    new_a = result["orders"][0]
    assert [h["reserved_lpm"] for h in reserved_hours(new_a["code"])] == [110 + 12]
    assert free_at(at(25, 20)) == 243 - 122


def test_swap_retires_both_old_orders(baseline):
    make_order("SA", "B3", at(25, 16), reserve=12)
    make_order("BK", "B1", at(25, 16), reserve=42)
    make_order("SB", "B7", at(25, 20), reserve=5)
    assert free_at(at(25, 16)) == 13
    result = do_swap("SA", "SB")
    assert result["swapped"] is True
    assert free_at(at(25, 16)) == 13
    assert free_at(at(25, 20)) == 143


def test_swap_rolls_back_when_capacity_short(baseline):
    add_circuit("C1", 20)
    make_order("SA", "B3", at(25, 16))
    make_order("SB", "C1", at(25, 20))
    make_order("BK", "B1", at(25, 20), reserve=100)
    before = dispatch_count()
    with pytest.raises(HTTPException) as error:
        do_swap("SA", "SB")
    assert error.value.status_code == 409
    assert "11-25 20:00" in error.value.detail
    assert order("SA")["state"] == "published"
    assert order("SB")["state"] == "published"
    assert dispatch_count() == before
    assert len(reserved_hours("SA")) == 1
    assert free_at(at(25, 16)) == 213 - 88


def test_swap_rolls_back_when_rest_interval_short(baseline):
    make_order("SA", "B3", at(25, 16), reserve=12)
    make_order("SC", "B3", at(25, 19))
    make_order("SB", "B7", at(25, 18))
    before = dispatch_count()
    with pytest.raises(HTTPException) as error:
        do_swap("SA", "SB")
    assert error.value.status_code == 409
    assert "复位" in error.value.detail
    assert all(order(code)["state"] == "published" for code in ("SA", "SB", "SC"))
    assert dispatch_count() == before


def test_swap_counts_both_new_orders_in_shared_hour(baseline):
    for index, hour in enumerate((0, 2, 4, 6, 8)):
        make_order(f"M{index}", "B3", at(25, hour))
        register_usage(f"M{index}", 110)
    add_circuit("C1", 20)
    make_order("BK", "C1", at(25, 17))
    make_order("SA", "B3", at(25, 16), duration=2)
    make_order("SB", "B7", at(25, 17), duration=2)
    with pytest.raises(HTTPException) as error:
        do_swap("SA", "SB")
    assert error.value.status_code == 409
    assert "11-25 17:00" in error.value.detail

    from airlock.release import cancel
    from infra.db import tx
    with tx() as db:
        cancel(db, "BK")
    result = do_swap("SA", "SB")
    assert result["swapped"] is True
    new_a, new_b = result["orders"]
    assert [h["reserved_lpm"] for h in reserved_hours(new_a["code"])] == [110, 110]
    assert [h["reserved_lpm"] for h in reserved_hours(new_b["code"])] == [95, 95]
    assert free_at(at(25, 17)) == 210 - 205


def test_swap_replay_does_not_issue_duplicates(baseline):
    make_order("SA", "B3", at(25, 16), reserve=12)
    make_order("SB", "B7", at(25, 20), reserve=5)
    first = do_swap("SA", "SB")
    assert first["swapped"] is True
    before = dispatch_count()
    second = do_swap("SA", "SB")
    assert second["swapped"] is False
    assert [item["code"] for item in second["orders"]] == [item["code"] for item in first["orders"]]
    assert dispatch_count() == before
    assert all(item["state"] == "published" for item in second["orders"])


def test_swap_rejects_same_start(baseline):
    make_order("SA", "B3", at(25, 16))
    make_order("SB", "B7", at(25, 16))
    with pytest.raises(HTTPException) as error:
        do_swap("SA", "SB")
    assert error.value.status_code == 409
    assert "无需对调" in error.value.detail


def test_swap_requires_two_published_orders(baseline):
    make_order("SA", "B3", at(25, 16), publish=False)
    make_order("SB", "B7", at(25, 20))
    with pytest.raises(HTTPException) as error:
        do_swap("SA", "SB")
    assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        do_swap("SA", "SA")
    assert error.value.status_code == 422


def test_swap_on_same_circuit(baseline):
    make_order("SA", "B7", at(25, 10))
    make_order("SB", "B7", at(25, 14))
    result = do_swap("SA", "SB")
    assert result["swapped"] is True
    new_a, new_b = result["orders"]
    assert new_a["starts"] == at(25, 14)
    assert new_b["starts"] == at(25, 10)
    assert new_a["circuit_code"] == new_b["circuit_code"] == "B7"


def test_estimate_falls_back_to_calibrated_below_five(baseline):
    for index, hour in enumerate((10, 11, 12, 13)):
        make_order(f"K{index}", "B1", at(25, hour))
        estimate = register_usage(f"K{index}", 50 + index * 10)
        assert estimate["basis"] == "calibrated"
        assert estimate["estimate_lpm"] == 58
    make_order("K4", "B1", at(25, 14))
    estimate = register_usage("K4", 90)
    assert estimate["basis"] == "p90"
    assert estimate["samples"] == 5
    assert estimate["estimate_lpm"] == 90


def test_p90_uses_nearest_rank(baseline):
    for index in range(10):
        make_order(f"N{index}", "B7", at(25, index))
        register_usage(f"N{index}", (index + 1) * 10)
    from airlock.usage import estimate
    from infra.db import tx
    with tx() as db:
        assert estimate(db, "B7")["estimate_lpm"] == 90


def test_usage_registration_guards(baseline):
    from support import extend_readings
    make_order("DR", "B1", at(25, 10), publish=False)
    with pytest.raises(HTTPException) as error:
        register_usage("DR", 60)
    assert error.value.status_code == 409

    make_order("PU", "B1", at(25, 11))
    register_usage("PU", 61)
    with pytest.raises(HTTPException) as error:
        register_usage("PU", 62)
    assert error.value.status_code == 409
    assert "已登记" in error.value.detail

    from airlock.release import cancel
    from infra.db import tx
    with tx() as db:
        cancel(db, "PU")
    with pytest.raises(HTTPException) as error:
        register_usage("PU", 63)
    assert error.value.status_code == 409

    extend_readings()
    make_order("FU", "B1", at(28, 23))
    with pytest.raises(HTTPException) as error:
        register_usage("FU", 60)
    assert error.value.status_code == 409
    assert "尚未结束" in error.value.detail


def test_estimate_value_pure():
    from airlock.usage import estimate_value
    assert estimate_value([], 95) == (95, "calibrated")
    assert estimate_value([1, 2, 3, 4], 95) == (95, "calibrated")
    assert estimate_value([50, 10, 30, 20, 40], 95) == (50, "p90")
    assert estimate_value(list(range(10, 101, 10)), 95) == (90, "p90")
