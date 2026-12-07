import os
import tempfile

# Point the app at an isolated test DB before importing anything.
_tmp = tempfile.mkdtemp(prefix="audit-test-")
os.environ["APP_DB_PATH"] = os.path.join(_tmp, "test.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.seed import init_db  # noqa: E402


@pytest.fixture(scope="session")
def client():
    init_db()
    with TestClient(app) as c:
        yield c


def login(client, username: str, password: str = "123456") -> dict:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['token']}"}


@pytest.fixture(scope="session")
def auth(client):
    return {
        "linxiao": login(client, "linxiao"),
        "wangmian": login(client, "wangmian"),
        "counselor": login(client, "sudao"),
        "college": login(client, "chenadmin"),
        "found_reviewer": login(client, "zhoufj"),
        "elec_reviewer": login(client, "wuxx"),
        "sub_reviewer": login(client, "sunqt"),
        "registrar": login(client, "zhengjw"),
        # internship module
        "counselor_a": login(client, "counselor_a"),
        "counselor_b": login(client, "counselor_b"),
        "qi": login(client, "qicontact"),
        "tong": login(client, "tongcontact"),
        "hanmei": login(client, "hanmei"),
        "luoyan": login(client, "luoyan"),
        "shenbo": login(client, "shenbo"),
        "tangyue": login(client, "tangyue"),
    }


@pytest.fixture(scope="session")
def ids(client) -> dict:
    users = client.get("/api/users", headers=login(client, "sudao")).json()
    out = {u["username"]: u["id"] for u in users}
    return out


INTERNSHIP_STUDENTS = ["linxiao", "wangmian", "hanmei", "luoyan", "shenbo", "tangyue"]


@pytest.fixture(scope="session")
def intern_ids(ids) -> dict:
    return {name: ids[name] for name in INTERNSHIP_STUDENTS}


def file_report(client, headers, payload):
    return client.post("/api/internship/reports", headers=headers, json=payload)


def advance(client, headers, minutes):
    return client.post("/api/internship/clock/advance", headers=headers,
                       json={"minutes": minutes})


def set_mode(client, headers, mode):
    return client.post("/api/internship/mode", headers=headers, json={"mode": mode})
