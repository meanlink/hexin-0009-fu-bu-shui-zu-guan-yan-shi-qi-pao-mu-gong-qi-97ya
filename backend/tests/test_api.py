import pytest


@pytest.fixture()
def client(baseline):
    from fastapi.testclient import TestClient
    from main import app
    with TestClient(app) as test_client:
        yield test_client


def login(client, email):
    result = client.post("/auth/login", json={"email": email, "password": "Demo2026!"})
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["token"]}


def make(client, headers, code, circuit, hour, reserve=0):
    result = client.post("/dispatch", json={
        "code": code, "circuit_code": circuit, "title": "测试演出",
        "starts": f"2026-11-25T{hour:02d}:00:00+08:00",
        "duration_hours": 1, "reserve_lpm": reserve,
    }, headers=headers)
    assert result.status_code == 201
    return result.json()


def test_swap_flow_over_http(client):
    admin = login(client, "admin@demo.test")
    make(client, admin, "HA", "B3", 16, reserve=12)
    make(client, admin, "HB", "B7", 20, reserve=5)
    assert client.post("/dispatch/HA/publish", headers=admin).status_code == 200
    assert client.post("/dispatch/HB/publish", headers=admin).status_code == 200

    result = client.post("/dispatch/swap", json={"first": "HA", "second": "HB"}, headers=admin)
    assert result.status_code == 201
    body = result.json()
    assert body["swapped"] is True
    new_a, new_b = body["orders"]
    assert new_a["replaces_code"] == "HA"
    assert new_b["replaces_code"] == "HB"
    from datetime import datetime
    from support import at
    assert datetime.fromisoformat(new_a["starts"]) == at(25, 20)
    assert datetime.fromisoformat(new_b["starts"]) == at(25, 16)

    retry = client.post("/dispatch/swap", json={"first": "HA", "second": "HB"}, headers=admin)
    assert retry.status_code == 201
    assert retry.json()["swapped"] is False
    assert [item["code"] for item in retry.json()["orders"]] == [new_a["code"], new_b["code"]]

    card = client.get(f"/opening/{new_a['code']}", headers=admin).json()
    assert card["lineage"]["replaces"]["code"] == "HA"
    old_card = client.get("/opening/HA", headers=admin).json()
    assert old_card["dispatch"]["state"] == "canceled"
    assert old_card["lineage"]["replaced_by"]["code"] == new_a["code"]


def test_swap_requires_admin(client):
    admin = login(client, "admin@demo.test")
    operator = login(client, "operator@demo.test")
    make(client, admin, "HA", "B3", 16)
    make(client, admin, "HB", "B7", 20)
    client.post("/dispatch/HA/publish", headers=admin)
    client.post("/dispatch/HB/publish", headers=admin)
    result = client.post("/dispatch/swap", json={"first": "HA", "second": "HB"}, headers=operator)
    assert result.status_code == 403


def test_usage_over_http(client):
    admin = login(client, "admin@demo.test")
    operator = login(client, "operator@demo.test")
    viewer = login(client, "viewer@demo.test")
    make(client, admin, "HU", "B1", 10)
    client.post("/dispatch/HU/publish", headers=admin)

    board = client.get("/usage", headers=viewer).json()
    assert len(board) == 4
    assert all(row["basis"] == "calibrated" for row in board)

    denied = client.post("/usage", json={"dispatch_code": "HU", "measured_lpm": 60}, headers=viewer)
    assert denied.status_code == 403
    result = client.post("/usage", json={"dispatch_code": "HU", "measured_lpm": 60}, headers=operator)
    assert result.status_code == 201
    assert result.json()["circuit_code"] == "B1"
    duplicate = client.post("/usage", json={"dispatch_code": "HU", "measured_lpm": 60}, headers=operator)
    assert duplicate.status_code == 409
