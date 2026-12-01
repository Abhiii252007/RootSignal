import pytest

from conftest import PASSWORD, USER_FIELDS, error, result


def test_account_lifecycle(accounts):
    citizen = accounts.clients["anonymous"]
    second = accounts.clients["second_session"]
    me = "/api/auth/me"
    register = "/api/auth/register"
    email = accounts.users["citizen"]["email"].replace("citizen", "new-citizen")
    body = {"email": f"  {email.upper()}  ", "name": "  New Citizen  ", "password": PASSWORD}
    error(citizen.get(me), 401)
    error(citizen.post("/api/auth/logout"), 401)
    error(citizen.post(register, json=body, headers={"X-RootSignal-Request": "0"}), 403, "origin_denied")
    error(citizen.post(register, json=body | {"password": "short"}), 422, "invalid_input")
    registration = citizen.post(register, json=body)
    assert registration.status_code in (200, 201), registration.text
    user = registration.json()
    assert set(user) == USER_FIELDS
    assert (user["email"], user["name"], user["role"], user["active"]) == (email, "New Citizen", "citizen", True)
    error(citizen.post(register, json=body | {"email": email}), 409, "email_taken")
    error(citizen.get(me), 401)
    login = {"email": email, "password": PASSWORD}
    error(citizen.post("/api/auth/login", json=login | {"password": "incorrect"}), 401, "invalid_credentials")
    response = citizen.post("/api/auth/login", json=login)
    assert result(response) == user
    cookie = response.headers["set-cookie"].lower()
    assert all(attribute in cookie for attribute in ("httponly", "samesite=strict", "path=/"))
    assert result(second.post("/api/auth/login", json=login)) == user
    error(citizen.patch(me, json={"name": " "}), 422, "invalid_input")
    assert result(citizen.patch(me, json={"name": "  Updated Citizen  "})) == user | {"name": "Updated Citizen"}
    change = "/api/auth/password"
    new_password = "RootSignal-QA-rotated-52!"
    rotation = {"current_password": PASSWORD, "new_password": new_password}
    error(citizen.post(change, json=rotation | {"current_password": "incorrect"}), 401, "invalid_credentials")
    error(citizen.post(change, json=rotation | {"new_password": PASSWORD}), 422, "invalid_input")
    assert citizen.post(change, json=rotation).status_code == 204
    assert result(citizen.get(me))["name"] == "Updated Citizen"
    error(second.get(me), 401)
    error(second.post("/api/auth/login", json=login), 401, "invalid_credentials")
    assert result(second.post("/api/auth/login", json=login | {"password": new_password}))["id"] == user["id"]
    logout = citizen.post("/api/auth/logout")
    assert logout.status_code == 204
    assert "max-age=0" in logout.headers["set-cookie"].lower()
    error(citizen.get(me), 401)
    assert result(second.get(me))["id"] == user["id"]


def test_login_attempt_limit(accounts):
    client = accounts.clients["anonymous"]
    login = {"email": accounts.users["citizen"]["email"], "password": "incorrect"}
    for _ in range(5):
        error(client.post("/api/auth/login", json=login), 401, "invalid_credentials")
    error(client.post("/api/auth/login", json=login), 429, "rate_limited")


@pytest.mark.parametrize("collection,new_name", [("wards", "Ward 15"), ("departments", "Roads")])
def test_admin_reference_lifecycle(accounts, collection, new_name):
    admin, citizen, officer = (accounts.clients[role] for role in ("admin", "citizen", "officer"))
    for role in ("admin", "citizen", "officer"):
        result(accounts.sign_in(role))
    path = f"/api/admin/{collection}"
    error(citizen.get(path), 403)
    error(officer.post(path, json={"name": new_name}), 403)
    error(admin.post(path, json={}), 422, "invalid_input")
    new = result(admin.post(path, json={"name": new_name}), 201)
    assert new == {"id": new["id"], "name": new_name, "active": True}
    item_path = f"{path}/{new['id']}"
    error(admin.post(path, json={"name": new_name}), 409, "duplicate_name")
    renamed = new | {"name": f"{new_name} North"}
    assert result(admin.patch(item_path, json={"name": renamed["name"]})) == renamed
    assert renamed in result(citizen.get("/api/reference"))[collection]
    assert admin.delete(item_path).status_code == 204
    assert renamed | {"active": False} in result(admin.get(path))["items"]
    reference = result(citizen.get("/api/reference"))
    assert all(item["id"] != new["id"] for item in reference[collection])
    assert reference["officers"] == []
    assert {"id": accounts.users["officer"]["id"], "name": "Officer"} in result(officer.get("/api/reference"))["officers"]
    key = {"wards": "ward_id", "departments": "department_id"}[collection]
    error(citizen.post("/api/complaints", json=accounts.reference | {key: new["id"], "text": "Road flooded."}), 422)
    assert result(admin.patch(item_path, json={"active": True})) == renamed


def test_admin_user_changes_and_audit(accounts):
    admin, citizen, officer = (accounts.clients[role] for role in ("admin", "citizen", "officer"))
    for role in ("admin", "citizen", "officer"):
        result(accounts.sign_in(role))
    users, audit = "/api/admin/users", "/api/admin/audit"
    target = accounts.users["citizen"]
    path = f"{users}/{target['id']}"
    for client in (citizen, officer):
        error(client.get(users), 403)
        error(client.get(audit), 403)
    error(officer.patch(path, json={"active": False}), 403)
    assert all(set(item) == USER_FIELDS for item in result(admin.get(users))["items"])
    error(admin.patch(f"{users}/{accounts.users['admin']['id']}", json={"active": False}), 409, "account_conflict")
    error(admin.patch(path, json={"role": "invalid"}), 422)
    error(admin.patch(f"{users}/999999", json={"active": False}), 404)
    assert result(admin.patch(path, json={"role": "officer"})) == target | {"role": "officer"}
    error(citizen.get("/api/auth/me"), 401)
    assert result(accounts.sign_in("citizen"))["role"] == "officer"
    assert result(admin.patch(path, json={"active": False}))["active"] is False
    error(citizen.get("/api/auth/me"), 401)
    error(accounts.sign_in("citizen"), 401, "invalid_credentials")
    assert result(admin.patch(path, json={"active": True, "role": "citizen"})) == target
    first = result(admin.get(audit, params={"page": 1, "page_size": 2}))
    second = result(admin.get(audit, params={"page": 2, "page_size": 2}))
    assert first["total"] == second["total"] >= 4
    assert (first["page"], second["page"], first["page_size"]) == (1, 2, 2)
    entries = first["items"] + second["items"]
    assert [item["id"] for item in entries] == sorted({item["id"] for item in entries}, reverse=True)
    assert entries[0]["action"] == "user.updated"
    assert entries[0]["actor_id"] == accounts.users["admin"]["id"]
    assert entries[0]["entity_type"] == "user"
    assert str(entries[0]["entity_id"]) == str(target["id"])
    error(admin.get(audit, params={"page_size": 101}), 422, "invalid_input")
