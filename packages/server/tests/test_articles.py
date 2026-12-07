from fastapi.testclient import TestClient

from app.main import app
from tests.test_auth import account, auth  # noqa: F401
from tests.test_friends import login, new_account
from tests.test_media import image_bytes, image_storage  # noqa: F401


def test_article_draft_publish_edit_cover_and_delete(auth, account):
    owner, _ = auth
    login(owner, account)
    cover = owner.post("/api/media", files={"file": ("cover.png", image_bytes())}).json()

    created = owner.post(
        "/api/articles",
        json={
            "title": "Hello Markdown",
            "summary": "Short intro",
            "body_markdown": "# Title\n\nBody text",
            "tags": ["Python", "python", "FastAPI"],
            "cover_media_id": cover["id"],
            "publish": False,
        },
    )
    assert created.status_code == 201
    article = created.json()
    assert article["is_draft"] is True
    assert article["tags"] == ["python", "fastapi"]
    assert article["cover_url"] == cover["url"]

    with TestClient(app, base_url="https://testserver") as other:
        login(other, new_account())
        # Drafts and draft cover images are hidden from other users.
        assert all(a["id"] != article["id"] for a in other.get("/api/articles").json())
        assert other.get(f"/api/articles/{article['slug']}").status_code == 404
        assert other.get(cover["url"]).status_code == 404
        assert other.patch(f"/api/articles/{article['id']}", json={"title": "Hack"}).status_code == 403
        assert other.post(f"/api/articles/{article['id']}/publish").status_code == 403
        assert other.delete(f"/api/articles/{article['id']}").status_code == 403

        # Author sees draft under scope=mine and by slug.
        assert any(a["id"] == article["id"] for a in owner.get("/api/articles?scope=mine").json())
        assert owner.get(f"/api/articles/{article['slug']}").status_code == 200

        # Publish makes article and cover visible to other users.
        pub = owner.post(f"/api/articles/{article['id']}/publish")
        assert pub.status_code == 200
        assert pub.json()["is_draft"] is False
        assert any(a["id"] == article["id"] for a in other.get("/api/articles").json())
        assert other.get(f"/api/articles/{article['slug']}").status_code == 200
        assert other.get(cover["url"]).status_code == 200

        # Edit and remove cover image.
        edited = owner.patch(
            f"/api/articles/{article['id']}",
            json={
                "title": "Updated Markdown",
                "body_markdown": "## Updated\n\nMore text",
                "cover_media_id": None,
            },
        )
        assert edited.status_code == 200
        assert edited.json()["title"] == "Updated Markdown"
        assert edited.json()["cover_media_id"] is None
        assert edited.json()["cover_url"] is None
        assert other.get(cover["url"]).status_code == 404

        # Delete article.
        assert owner.delete(f"/api/articles/{article['id']}").status_code == 204
        assert other.get(f"/api/articles/{article['slug']}").status_code == 404
        assert all(a["id"] != article["id"] for a in owner.get("/api/articles?scope=mine").json())


def test_read_article_long_digits_returns_404_and_prefers_slug_over_id(auth, account):
    owner, _ = auth
    login(owner, account)

    # 30-digit numeric string must return 404 instead of overflowing PostgreSQL INTEGER (500).
    assert owner.get(f"/api/articles/{'9' * 30}").status_code == 404
    assert owner.get("/api/articles/2147483648").status_code == 404

    first = owner.post(
        "/api/articles",
        json={"title": "First Article", "body_markdown": "Body one", "publish": True},
    )
    assert first.status_code == 201
    first_id = first.json()["id"]

    # Create a second article whose slug matches the first article's numeric ID.
    second = owner.post(
        "/api/articles",
        json={"title": str(first_id), "body_markdown": "Body two", "publish": True},
    )
    assert second.status_code == 201
    assert second.json()["slug"] == str(first_id)

    # Exact slug match takes precedence over numeric ID fallback.
    resolved = owner.get(f"/api/articles/{first_id}")
    assert resolved.status_code == 200
    assert resolved.json()["id"] == second.json()["id"]

    # Non-colliding numeric ID still resolves via fallback.
    by_id = owner.get(f"/api/articles/{second.json()['id']}")
    assert by_id.status_code == 200
    assert by_id.json()["id"] == second.json()["id"]

