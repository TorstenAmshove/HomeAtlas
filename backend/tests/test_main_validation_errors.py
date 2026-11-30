"""The 422 answer echoes the rejected input; it must stay renderable whatever that input contains."""
import json

import pytest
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


def _login_bytes(raw: bytes, content_type: str):
    return TestClient(main.app).post("/api/auth/login", content=raw, headers={"content-type": content_type})


# FastAPI only parses JSON content types; any other body reaches Pydantic, and so the 422, as raw bytes.
@pytest.mark.parametrize("content_type", [
    "text/plain", "application/octet-stream", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x",
])
@pytest.mark.parametrize("raw, echoed", [
    (b"a\xffb", "a\ufffdb"),
    (b"\xed\xa0\x80", "\ufffd\ufffd\ufffd"),  # a lone surrogate as raw bytes
])
def test_body_that_is_not_utf8_is_422_not_500(temp_db, content_type, raw, echoed):
    resp = _login_bytes(raw, content_type)
    assert resp.status_code == 422 and resp.headers["content-type"] == "application/json"
    assert resp.json() == {"detail": [{"type": "model_attributes_type", "loc": ["body"], "input": echoed,
                                       "msg": "Input should be a valid dictionary or object to extract fields from"}]}


def test_valid_utf8_in_non_json_body_is_echoed_unchanged(temp_db):
    resp = _login_bytes("Jürgen 😀".encode(), "text/plain")
    assert resp.status_code == 422
    assert [e["input"] for e in resp.json()["detail"]] == ["Jürgen 😀"]


def test_invalid_utf8_declared_as_json_stays_400(temp_db):
    assert _login_bytes(b"\xff", "application/json").status_code == 400


def _strict_json(resp):
    """Like a browser: `NaN`/`Infinity` are not JSON (Python's parser would accept them)."""
    def reject(constant):
        raise AssertionError(f"not valid JSON: {constant}")
    return json.loads(resp.text, parse_constant=reject)


# Python's JSON parser accepts these, but they cannot be written back as JSON.
@pytest.mark.parametrize("number, echoed", [
    ("NaN", "nan"), ("Infinity", "inf"), ("-Infinity", "-inf"), ("1e999", "inf"),
])
@pytest.mark.parametrize("template", ["%s", '{"a": [%s]}'])
def test_non_finite_number_in_rejected_body_is_422_not_500(temp_db, template, number, echoed):
    resp = _login('{"username": %s, "password": "x"}' % (template % number))
    assert resp.status_code == 422 and resp.headers["content-type"] == "application/json"
    value = json.loads(template % f'"{echoed}"')
    assert _strict_json(resp) == {"detail": [{"type": "string_type", "loc": ["body", "username"], "input": value,
                                              "msg": "Input should be a valid string"}]}


def test_finite_numbers_are_echoed_unchanged(temp_db):
    resp = _login('{"username": [1.5, -0.25, 3, true, null], "password": "x"}')
    assert resp.status_code == 422
    # compare the text: in Python 1 == 1.0 == True
    assert '"input": [1.5, -0.25, 3, true, null]' in resp.text
