"""Needs the local database (same as the other integration tests)."""

import uuid

from fastapi.testclient import TestClient

from backend.app.auth import hash_password, verify_password
from backend.app.main import app


def test_passwords_are_salted_and_verified():
    a, b = hash_password("correct horse"), hash_password("correct horse")
    assert a != b and verify_password("correct horse", a) and not verify_password("wrong", a)


def test_one_user_cannot_touch_anothers_plan():
    alice, bob = TestClient(app), TestClient(app)
    for client in (alice, bob):
        body = {"email": f"{uuid.uuid4().hex[:10]}@example.com", "password": "a-long-password"}
        assert client.post("/api/auth/signup", json=body).status_code == 201
    res = alice.post("/api/plan", json={"constraints": {"brief_text": "sunscreen for students, 10 lakh"}},
                     headers={"Idempotency-Key": uuid.uuid4().hex})
    assert res.status_code == 200
    plan = res.json()["plan_id"]
    assert [p["plan_id"] for p in alice.get("/api/my/plans").json()] == [plan]
    assert bob.get("/api/my/plans").json() == []
    assert alice.get(f"/api/plan/export-csv/{plan}").status_code == 200
    assert bob.get(f"/api/plan/export-csv/{plan}").status_code == 404
    assert TestClient(app).get(f"/api/plan/reveal-outcomes/{plan}").status_code == 404
    alice.post("/api/auth/logout")
    assert alice.get("/api/my/plans").status_code == 401


def test_every_plan_route_answers():
    client = TestClient(app)
    res = client.post("/api/plan", json={"constraints": {"brief_text": "earbuds for coding students, 6 lakh"}},
                      headers={"Idempotency-Key": uuid.uuid4().hex})
    plan = res.json()
    body = {"constraints": plan["constraints"]}
    stress = client.post("/api/plan/stress-test", json={**body, "scenario": "cfo_cut_40pct"})
    assert stress.status_code == 200, stress.text
    cf = client.post("/api/plan/counterfactual", json={**body, "candidate_creator_id": "CR-019"})
    assert cf.status_code == 200, cf.text
    again = client.post("/api/plan/reoptimize", headers={"Idempotency-Key": uuid.uuid4().hex},
                        json={"plan_id": plan["plan_id"], "expected_version": 1, "command_text": "cap any creator at 20%"})
    assert again.status_code == 200, again.text
    child = again.json()["plan_id"]
    assert client.post("/api/plan/undo", params={"plan_id": child}).status_code == 200
    assert client.get(f"/api/plan/reveal-outcomes/{child}").status_code == 200
    assert "X-Request-ID" in res.headers
