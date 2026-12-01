import pytest
from fastapi.testclient import TestClient

ADMIN_ARTICLES_URL = "/api/v1/admin/articles"
COVER_URL = "https://img.example.com/articles/2026/11/cover.png"


def _create_article(
    client: TestClient,
    auth_headers: dict[str, str],
    *,
    slug: str = "cover-article",
    status: str = "draft",
    cover_url: str | None = None,
) -> dict:
    payload: dict[str, object] = {
        "title": "Cover Article",
        "slug": slug,
        "content_markdown": "# Body",
        "status": status,
    }
    if cover_url is not None:
        payload["cover_url"] = cover_url
    response = client.post(ADMIN_ARTICLES_URL, json=payload, headers=auth_headers)
    assert response.status_code == 201, response.text
    return response.json()


def _detail(client: TestClient, auth_headers: dict[str, str], article_id: int) -> dict:
    response = client.get(f"{ADMIN_ARTICLES_URL}/{article_id}", headers=auth_headers)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("scheme", ["https://", "http://"])
def test_create_article_with_cover_returns_it_everywhere(
    client: TestClient, auth_headers: dict[str, str], scheme: str
) -> None:
    cover = f"{scheme}img.example.com/cover.png"
    article = _create_article(client, auth_headers, cover_url=cover)

    assert article["cover_url"] == cover
    assert _detail(client, auth_headers, article["id"])["cover_url"] == cover
    listing = client.get(ADMIN_ARTICLES_URL, headers=auth_headers).json()
    assert listing["items"][0]["cover_url"] == cover


def test_create_article_without_cover_defaults_to_null(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    article = _create_article(client, auth_headers)

    assert article["cover_url"] is None
    assert _detail(client, auth_headers, article["id"])["cover_url"] is None


@pytest.mark.parametrize(
    "bad_cover",
    ["ftp://img.example.com/a.png", "javascript:alert(1)", "images/a.png", "", "  "],
)
def test_create_article_rejects_non_http_cover_without_writing(
    client: TestClient, auth_headers: dict[str, str], bad_cover: str
) -> None:
    response = client.post(
        ADMIN_ARTICLES_URL,
        json={"title": "Bad Cover", "slug": "bad-cover", "cover_url": bad_cover},
        headers=auth_headers,
    )

    assert response.status_code == 422
    assert "cover_url" in response.json()["detail"]
    listing = client.get(ADMIN_ARTICLES_URL, headers=auth_headers).json()
    assert listing["total"] == 0


def test_create_article_rejects_overlong_cover(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        ADMIN_ARTICLES_URL,
        json={
            "title": "Long Cover",
            "slug": "long-cover",
            "cover_url": "https://img.example.com/" + "a" * 500,
        },
        headers=auth_headers,
    )

    assert response.status_code == 422


def test_patch_article_sets_cover(client: TestClient, auth_headers: dict[str, str]) -> None:
    article = _create_article(client, auth_headers)

    response = client.patch(
        f"{ADMIN_ARTICLES_URL}/{article['id']}",
        json={"cover_url": COVER_URL},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()["cover_url"] == COVER_URL
    assert _detail(client, auth_headers, article["id"])["cover_url"] == COVER_URL


def test_patch_article_clears_cover_with_null(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    article = _create_article(client, auth_headers, cover_url=COVER_URL)

    response = client.patch(
        f"{ADMIN_ARTICLES_URL}/{article['id']}",
        json={"cover_url": None},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()["cover_url"] is None


def test_patch_article_without_cover_keeps_it(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    article = _create_article(client, auth_headers, cover_url=COVER_URL)

    response = client.patch(
        f"{ADMIN_ARTICLES_URL}/{article['id']}",
        json={"title": "Only title changed"},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()["cover_url"] == COVER_URL


def test_patch_article_rejects_invalid_cover_without_changing(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    article = _create_article(client, auth_headers, cover_url=COVER_URL)

    response = client.patch(
        f"{ADMIN_ARTICLES_URL}/{article['id']}",
        json={"cover_url": "ftp://img.example.com/a.png"},
        headers=auth_headers,
    )

    assert response.status_code == 422
    assert _detail(client, auth_headers, article["id"])["cover_url"] == COVER_URL


def test_public_list_and_detail_include_cover(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    _create_article(
        client, auth_headers, slug="published-cover", status="published", cover_url=COVER_URL
    )

    listing = client.get("/api/v1/articles").json()
    assert listing["items"][0]["cover_url"] == COVER_URL

    detail = client.get("/api/v1/articles/published-cover")
    assert detail.status_code == 200
    assert detail.json()["cover_url"] == COVER_URL


def test_public_list_cover_null_when_unset(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    _create_article(client, auth_headers, slug="published-no-cover", status="published")

    listing = client.get("/api/v1/articles").json()
    assert listing["items"][0]["cover_url"] is None
