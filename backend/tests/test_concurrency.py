import threading

from fastapi import HTTPException

from support import (add_circuit, at, do_swap, free_at, make_order, publish_order,
                     wipe_dispatches)


def test_swap_and_publish_never_share_one_budget(baseline):
    add_circuit("C1", 80)
    for round_no in range(5):
        wipe_dispatches()
        tag = str(round_no)
        make_order("SA" + tag, "B3", at(25, 16), reserve=10)
        make_order("SB" + tag, "B7", at(25, 20))
        make_order("BK" + tag, "B1", at(25, 20))
        make_order("D" + tag, "C1", at(25, 20), reserve=10, publish=False)
        assert free_at(at(25, 20)) == 90

        barrier = threading.Barrier(2)
        outcomes = {}

        def run(name, fn):
            def wrapper():
                barrier.wait()
                try:
                    outcomes[name] = ("ok", fn())
                except HTTPException as error:
                    outcomes[name] = ("conflict", error.status_code)
            return wrapper

        threads = [
            threading.Thread(target=run("swap", lambda: do_swap("SA" + tag, "SB" + tag))),
            threading.Thread(target=run("publish", lambda: publish_order("D" + tag))),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert sorted(outcome[0] for outcome in outcomes.values()) == ["conflict", "ok"]
        loser = [outcome for outcome in outcomes.values() if outcome[0] == "conflict"][0]
        assert loser[1] == 409
        assert 0 <= free_at(at(25, 20)) <= 243
