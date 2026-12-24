from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from cervitas.api import app
from cervitas.items import Item, upsert

client = TestClient(app)


def _seed():
    soon = (datetime.now(UTC) + timedelta(days=7)).isoformat()
    upsert(
        [
            Item(
                source_id="test",
                external_id="c1",
                type="consultation",
                title="Rural bus timetable review",
                url="https://example.org/c1",
                summary="Have your say on buses",
                closes_at=soon,
                no_geocode=True,
            ),
            Item(
                source_id="test",
                external_id="p1",
                type="planning",
                title="Two-storey extension",
                url="https://example.org/p1",
                lat=54.8634,
                lng=-6.2768,
                published_at=datetime.now(UTC).isoformat(),
            ),
        ]
    )


def test_items_filter_and_search():
    _seed()
    r = client.get("/api/items", params={"type": "consultation", "status": "closing_soon"})
    assert r.status_code == 200
    assert any(i["title"].startswith("Rural bus") for i in r.json()["items"])
    r = client.get("/api/items", params={"q": "timetable"})
    assert r.json()["total"] >= 1


def test_near_radius():
    _seed()
    r = client.get("/api/items", params={"type": "planning", "near": "54.86,-6.28", "radius_km": 2})
    items = r.json()["items"]
    assert items and items[0]["council"]["slug"] == "mid-east-antrim"
    assert items[0]["distance_km"] < 2
    r = client.get("/api/items", params={"type": "planning", "near": "54.59,-5.93", "radius_km": 2})
    assert r.json()["total"] == 0


def test_item_detail_and_404():
    _seed()
    first = client.get("/api/items", params={"type": "consultation"}).json()["items"][0]
    assert client.get(f"/api/items/{first['id']}").json()["title"] == first["title"]
    assert client.get("/api/items/doesnotexist").status_code == 404


def test_reports_and_admin_auth():
    assert client.post("/api/reports", json={"message": "The date is wrong"}).json()["ok"]
    assert client.get("/api/admin/queue").status_code == 401
    r = client.get("/api/admin/queue", headers={"Authorization": "Bearer test-admin"})
    assert r.status_code == 200 and len(r.json()["reports"]) >= 1


def test_councils_and_boundaries():
    cs = client.get("/api/councils").json()
    assert len(cs) == 11
    fc = client.get("/api/boundaries/councils").json()
    assert len(fc["features"]) == 11


def test_sample_email_sends_to_outbox_and_rate_limits(monkeypatch, tmp_path):
    from cervitas import config, digest

    monkeypatch.setattr(config, "EMAIL_BACKEND", "file")
    monkeypatch.setattr(config, "OUTBOX_DIR", tmp_path)
    monkeypatch.setattr(
        digest, "for_postcode", lambda pc, **kw: ("Subject", "<html>hi</html>", "hi", {"item_count": 1})
    )
    body = {"email": "someone@example.org", "postcode": "BT42 1AA"}
    r = client.post("/api/digest/sample", json=body)
    assert r.status_code == 200 and r.json()["backend"] == "file"
    client.post("/api/digest/sample", json=body)
    assert client.post("/api/digest/sample", json=body).status_code == 429


def test_event_contact_email_is_private():
    admin_headers = {"Authorization": "Bearer test-admin"}
    r = client.post(
        "/api/events",
        json={
            "title": "Coffee morning",
            "starts_at": "2030-05-01T10:00:00+00:00",
            "location": {"lat": 54.86, "lng": -6.28, "label": "Church hall"},
            "description": "Tea and scones for everyone.",
            "contact_email": "organiser@example.com",
            "organiser": "Friends of the hall",
        },
    )
    assert r.status_code == 200, r.text
    item_id = r.json()["id"]
    queue = client.get("/api/admin/queue", headers=admin_headers).json()
    assert any(e["extra"].get("contact_email") == "organiser@example.com" for e in queue["pending_events"])
    client.post(f"/api/admin/items/{item_id}", json={"action": "approve"}, headers=admin_headers)
    public = client.get(f"/api/items/{item_id}")
    assert public.status_code == 200
    assert "organiser@example.com" not in public.text
