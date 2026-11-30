"""The 422 answer echoes the rejected input; it must stay renderable whatever that input contains."""
from fastapi.testclient import TestClient

from app import main


def _login(raw: str):
    return TestClient(main.app).post("/api/auth/login", content=raw, headers={"content-type": "application/json"})


def test_lone_surrogate_in_rejected_body_is_422_not_500(temp_db):
    # `username` is invalid too, but only the error for the missing `password` echoes the whole body
    resp = _login('{"username": "a\\ud800"}')
    assert resp.status_code == 422
    missing = [e for e in resp.json()["detail"] if e["loc"] == ["body", "password"]]
    assert [e["input"] for e in missing] == [{"username": "a\ud800"}]


def test_validation_error_keeps_fastapi_format(temp_db):
    resp = _login('{"username": "Jürgen"}')
    assert resp.status_code == 422 and resp.headers["content-type"] == "application/json"
    assert resp.json() == {"detail": [{"type": "missing", "loc": ["body", "password"], "msg": "Field required",
                                       "input": {"username": "Jürgen"}}]}
