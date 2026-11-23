def test_liveness(client):
    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_checks_database_and_archive(client):
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "database": "ok",
        "archive": "ok",
    }


def test_system_info_enables_ocr_and_disables_ai(client):
    response = client.get("/api/v1/system/info")
    body = response.json()

    assert response.status_code == 200
    assert body["name"] == "Personal Archive"
    assert body["ready"] is True
    assert body["features"] == {"ocr": True, "ai": False}
