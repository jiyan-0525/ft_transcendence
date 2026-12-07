from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.models import MediaFile, User
from tests.mailbox import verify_account
from tests.test_auth import account, auth, credentials  # noqa: F401
from tests.test_media import image_bytes, image_storage  # noqa: F401


def _make_account() -> dict[str, str]:
    suffix = uuid4().hex[:12]
    return {
        "email": f"{suffix}@example.com",
        "username": f"u_{suffix}",
        "password": "Aa1!aaaa",
    }


def _register_and_login(client: TestClient, acc: dict[str, str] | None = None) -> dict:
    payload = acc or _make_account()
    reg = client.post("/api/auth/register", json=payload)
    assert reg.status_code == 201
    verify_account(client, payload["email"])
    login_res = client.post("/api/auth/login", json=credentials(payload))
    assert login_res.status_code == 200
    return login_res.json()


def test_listing_auth_origin_validation_and_crud(auth, account):
    seller_client, _ = auth

    assert seller_client.get("/api/listings").status_code == 401
    assert seller_client.post("/api/listings", json={}).status_code == 401

    seller = _register_and_login(seller_client, account)

    valid_payload = {
        "title": "  Mechanical Keyboard Keychron K2  ",
        "description": "  Barely used brown switches, includes USB-C cable.  ",
        "price_cents": 6500,
        "currency": "EUR",
        "category": "electronics",
        "condition": "like_new",
        "location": "  Heilbronn Campus  ",
    }

    untrusted = seller_client.post(
        "/api/listings",
        headers={"Origin": "https://evil.example"},
        json=valid_payload,
    )
    assert untrusted.status_code == 403

    for bad_payload in (
        {**valid_payload, "title": "   "},
        {**valid_payload, "description": ""},
        {**valid_payload, "price_cents": -1},
        {**valid_payload, "category": "cars"},
        {**valid_payload, "condition": "broken"},
        {**valid_payload, "currency": "JPY"},
        {**valid_payload, "extra_field": "nope"},
    ):
        res = seller_client.post("/api/listings", json=bad_payload)
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "INVALID_PAYLOAD"

    created_res = seller_client.post("/api/listings", json=valid_payload)
    assert created_res.status_code == 201
    listing = created_res.json()
    assert listing["seller_id"] == seller["id"]
    assert listing["seller_username"] == seller["username"]
    assert listing["title"] == "Mechanical Keyboard Keychron K2"
    assert listing["description"] == "Barely used brown switches, includes USB-C cable."
    assert listing["price_cents"] == 6500
    assert listing["currency"] == "EUR"
    assert listing["category"] == "electronics"
    assert listing["condition"] == "like_new"
    assert listing["location"] == "Heilbronn Campus"
    assert listing["status"] == "AVAILABLE"
    assert listing["is_mine"] is True
    assert listing["media"] == []

    with TestClient(app, base_url="https://testserver") as buyer_client:
        _register_and_login(buyer_client)
        detail = buyer_client.get(f"/api/listings/{listing['id']}")
        assert detail.status_code == 200
        assert detail.json()["is_mine"] is False

        assert (
            buyer_client.patch(f"/api/listings/{listing['id']}", json={"price_cents": 100})
            .status_code
            == 403
        )
        assert (
            buyer_client.post(f"/api/listings/{listing['id']}/status", json={"status": "SOLD"})
            .status_code
            == 403
        )
        assert buyer_client.delete(f"/api/listings/{listing['id']}").status_code == 403

    updated = seller_client.patch(
        f"/api/listings/{listing['id']}",
        json={"price_cents": 5500, "location": "   "},
    )
    assert updated.status_code == 200
    assert updated.json()["price_cents"] == 5500
    assert updated.json()["location"] is None

    status_res = seller_client.post(
        f"/api/listings/{listing['id']}/status",
        json={"status": "RESERVED"},
    )
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "RESERVED"

    sold_res = seller_client.post(
        f"/api/listings/{listing['id']}/status",
        json={"status": "SOLD"},
    )
    assert sold_res.status_code == 200
    assert sold_res.json()["status"] == "SOLD"

    assert seller_client.delete(f"/api/listings/{listing['id']}").status_code == 204
    assert seller_client.get(f"/api/listings/{listing['id']}").status_code == 404


def test_listing_media_sharing_reordering_replacement_and_moderator_delete(auth, account):
    seller_client, db = auth
    _register_and_login(seller_client, account)

    m1 = seller_client.post("/api/media", files={"file": ("one.png", image_bytes())}).json()
    m2 = seller_client.post("/api/media", files={"file": ("two.png", image_bytes())}).json()
    private_media = seller_client.post(
        "/api/media", files={"file": ("priv.png", image_bytes())}
    ).json()

    dup = seller_client.post(
        "/api/listings",
        json={
            "title": "Desk Lamp",
            "description": "Warm LED desk lamp",
            "price_cents": 1500,
            "category": "furniture",
            "condition": "good",
            "media_ids": [m1["id"], m1["id"]],
        },
    )
    assert dup.status_code == 422

    with TestClient(app, base_url="https://testserver") as other_client:
        other_user = _register_and_login(other_client)

        assert other_client.get(m1["url"]).status_code == 404
        steal = other_client.post(
            "/api/listings",
            json={
                "title": "Stolen photo",
                "description": "Should fail",
                "price_cents": 1000,
                "category": "other",
                "condition": "fair",
                "media_ids": [m1["id"]],
            },
        )
        assert steal.status_code == 404

        created = seller_client.post(
            "/api/listings",
            json={
                "title": "Desk Lamp",
                "description": "Warm LED desk lamp",
                "price_cents": 1500,
                "category": "furniture",
                "condition": "good",
                "media_ids": [m1["id"], m2["id"]],
            },
        )
        assert created.status_code == 201
        listing = created.json()
        assert [img["id"] for img in listing["media"]] == [m1["id"], m2["id"]]
        assert db.get(MediaFile, m1["id"]).unreferenced_since is None
        assert db.get(MediaFile, m2["id"]).unreferenced_since is None

        assert other_client.get(m1["url"]).status_code == 200
        assert other_client.get(m2["url"]).status_code == 200
        assert other_client.get(private_media["url"]).status_code == 404

        reordered = seller_client.patch(
            f"/api/listings/{listing['id']}",
            json={"media_ids": [m2["id"], m1["id"]]},
        )
        assert reordered.status_code == 200
        assert [img["id"] for img in reordered.json()["media"]] == [m2["id"], m1["id"]]
        assert db.get(MediaFile, m1["id"]).unreferenced_since is None
        assert db.get(MediaFile, m2["id"]).unreferenced_since is None

        reduced = seller_client.patch(
            f"/api/listings/{listing['id']}",
            json={"media_ids": [m2["id"]]},
        )
        assert reduced.status_code == 200
        assert [img["id"] for img in reduced.json()["media"]] == [m2["id"]]
        assert db.get(MediaFile, m1["id"]).unreferenced_since is not None
        assert other_client.get(m1["url"]).status_code == 404
        assert other_client.get(m2["url"]).status_code == 200

        mod_row = db.get(User, other_user["id"])
        mod_row.role = "MODERATOR"
        db.commit()

        assert other_client.delete(f"/api/listings/{listing['id']}").status_code == 204
        assert db.get(MediaFile, m2["id"]).unreferenced_since is not None
        assert other_client.get(m2["url"]).status_code == 404


def test_listing_filters_sorting_and_pagination(auth, account):
    seller_client, _ = auth
    seller = _register_and_login(seller_client, account)

    items_to_seed = [
        {
            "title": "C Programming Language Book",
            "description": "Classic K&R second edition, 100% clean pages",
            "price_cents": 2000,
            "category": "books",
            "condition": "good",
            "location": "Campus Library",
        },
        {
            "title": "27-inch 4K Monitor",
            "description": "IPS panel with USB-C hub",
            "price_cents": 18000,
            "category": "electronics",
            "condition": "like_new",
            "location": "Sontheim",
        },
        {
            "title": "Acoustic Guitar",
            "description": "Solid spruce top with gig bag",
            "price_cents": 9500,
            "category": "musical_instruments",
            "condition": "good",
            "location": "Downtown",
        },
    ]

    created_ids: list[int] = []
    for data in items_to_seed:
        res = seller_client.post("/api/listings", json=data)
        assert res.status_code == 201
        created_ids.append(res.json()["id"])

    seller_client.post(f"/api/listings/{created_ids[2]}/status", json={"status": "SOLD"})

    assert (
        seller_client.get("/api/listings?min_price_cents=5000&max_price_cents=1000").status_code
        == 422
    )

    by_seller_available = seller_client.get(
        f"/api/listings?seller_username={seller['username']}&status=AVAILABLE&sort=price_asc"
    ).json()
    assert by_seller_available["total"] == 2
    assert [it["price_cents"] for it in by_seller_available["items"]] == [2000, 18000]

    by_price_desc = seller_client.get(
        f"/api/listings?seller_username={seller['username']}&sort=price_desc"
    ).json()
    assert [it["price_cents"] for it in by_price_desc["items"]] == [18000, 9500, 2000]

    literal_pct = seller_client.get(
        f"/api/listings?seller_username={seller['username']}&q=100%25"
    ).json()
    assert literal_pct["total"] == 1
    assert literal_pct["items"][0]["title"] == "C Programming Language Book"

    page1 = seller_client.get(
        f"/api/listings?seller_username={seller['username']}&sort=oldest&page=1&limit=2"
    ).json()
    assert page1["total"] == 3
    assert page1["page"] == 1
    assert page1["limit"] == 2
    assert page1["has_more"] is True
    assert [it["id"] for it in page1["items"]] == created_ids[:2]

    page2 = seller_client.get(
        f"/api/listings?seller_username={seller['username']}&sort=oldest&page=2&limit=2"
    ).json()
    assert page2["has_more"] is False
    assert [it["id"] for it in page2["items"]] == [created_ids[2]]


def test_disabled_seller_hides_listing_and_its_media(auth, account):
    seller_client, db = auth
    seller = _register_and_login(seller_client, account)
    media = seller_client.post("/api/media", files={"file": ("item.png", image_bytes())}).json()

    created = seller_client.post(
        "/api/listings",
        json={
            "title": "Monitor Arm",
            "description": "Clamp mount VESA arm",
            "price_cents": 2500,
            "category": "furniture",
            "condition": "good",
            "media_ids": [media["id"]],
        },
    )
    assert created.status_code == 201
    listing_id = created.json()["id"]

    with TestClient(app, base_url="https://testserver") as buyer_client:
        _register_and_login(buyer_client)
        assert buyer_client.get(f"/api/listings/{listing_id}").status_code == 200
        assert buyer_client.get(media["url"]).status_code == 200

        seller_row = db.get(User, seller["id"])
        seller_row.is_active = False
        db.commit()

        assert buyer_client.get(f"/api/listings/{listing_id}").status_code == 404
        assert buyer_client.get(media["url"]).status_code == 404

