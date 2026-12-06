import pytest
from pydantic import ValidationError

from app.marketplace import (
    ListingCreateInput,
    ListingStatusInput,
    ListingUpdateInput,
    _normalize_location,
)


def _valid_create_data(**overrides):
    base = {
        "title": "Mechanical Keyboard",
        "description": "Clean tactile switches with USB-C cable.",
        "price_cents": 6500,
        "currency": "EUR",
        "category": "electronics",
        "condition": "like_new",
        "location": "Heilbronn Campus",
        "media_ids": [1, 2],
    }
    base.update(overrides)
    return base


def test_normalize_location():
    assert _normalize_location(None) is None
    assert _normalize_location("   ") is None
    assert _normalize_location("  Campus Library  ") == "Campus Library"
    assert _normalize_location("x" * 120) == "x" * 120
    with pytest.raises(ValueError, match="120"):
        _normalize_location("x" * 121)


def test_listing_create_input_accepts_valid_boundaries():
    item = ListingCreateInput(**_valid_create_data(
        title="  Free Cable  ",
        description="  Works fine  ",
        price_cents=0,
        currency="USD",
        location="   ",
        media_ids=[],
    ))
    assert item.title == "Free Cable"
    assert item.description == "Works fine"
    assert item.price_cents == 0
    assert item.currency == "USD"
    assert item.location is None
    assert item.media_ids == []

    max_price = ListingCreateInput(**_valid_create_data(price_cents=100_000_000, media_ids=[1, 2, 3, 4]))
    assert max_price.price_cents == 100_000_000
    assert len(max_price.media_ids) == 4


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "a" * 121},
        {"description": ""},
        {"description": "   "},
        {"description": "a" * 2001},
        {"price_cents": -1},
        {"price_cents": 100_000_001},
        {"currency": "CNY"},
        {"category": "invalid_cat"},
        {"condition": "broken"},
        {"location": "x" * 121},
        {"media_ids": [1, 2, 3, 4, 5]},
        {"unknown_field": "forbid"},
    ],
)
def test_listing_create_input_rejects_invalid_payloads(overrides):
    with pytest.raises(ValidationError):
        ListingCreateInput(**_valid_create_data(**overrides))


def test_listing_update_input_tracks_explicit_fields_and_forbids_extras():
    partial = ListingUpdateInput(price_cents=4200, location="   ")
    assert partial.model_fields_set == {"price_cents", "location"}
    assert partial.price_cents == 4200
    assert partial.location is None

    with pytest.raises(ValidationError):
        ListingUpdateInput(extra_key="nope")


def test_listing_status_input_validation():
    for status in ("AVAILABLE", "RESERVED", "SOLD"):
        assert ListingStatusInput(status=status).status == status

    with pytest.raises(ValidationError):
        ListingStatusInput(status="ARCHIVED")
    with pytest.raises(ValidationError):
        ListingStatusInput(status="SOLD", extra="nope")
