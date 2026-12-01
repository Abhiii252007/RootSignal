from conftest import error, result


def test_admin_reference_patch_without_body_does_not_deactivate(accounts):
    admin = accounts.clients["admin"]
    result(accounts.sign_in("admin"))
    path = "/api/admin/wards"
    ward_id = accounts.reference["ward_id"]
    response = admin.patch(f"{path}/{ward_id}")
    current = result(admin.get(path))["items"]
    assert current == [{"id": ward_id, "name": "Ward 12", "active": True}], (
        f"A bodyless PATCH returned HTTP {response.status_code} and changed the ward: {current}"
    )
    error(response, 422, "invalid_input")
