"""Dataset, relationship, and validation tests."""
import pytest

from code import config
from code.data import validation
from code.data.loader import load_dataset


@pytest.fixture(scope="module")
def ds():
    return load_dataset(config.REQUESTS_CSV)


def test_scored_request_inventory(ds):
    assert len(ds.requests) == 500
    assert len({r["case_id"] for r in ds.requests}) == 500
    assert len({r["campaign_id"] for r in ds.requests}) == 30


def test_briefs_cover_campaigns(ds):
    assert len(ds.briefs) == 30
    for request in ds.requests:
        assert request["campaign_id"] in ds.briefs


def test_identifier_relationships(ds):
    ad_ids = {a["ad_id"] for a in ds.ads}
    scope_ids = {s["scope_id"] for s in ds.scopes}
    for delivery in ds.deliveries:
        assert delivery["ad_id"] in ad_ids
        assert delivery["scope_id"] in scope_ids
    for report in ds.outcome_reports + ds.secondary_reports:
        assert report["delivery_id"] in ds.delivery_by_id
    for row in ds.ad_limits:
        assert row["scope_id"] in scope_ids
        assert row["ad_id"] in ad_ids


def test_client_vs_peer_scope_separation(ds):
    for scope in ds.scopes:
        if scope["case_id"]:
            assert scope["eligible"] is not None
        else:
            assert scope["eligible"] is None and scope["max_spend_usd"] is None


def test_media_assets_exist(ds):
    missing = [a["ad_id"] for a in ds.ads if a["media_path"] and not a["media_exists"]]
    assert missing == [], f"ads referencing missing media: {missing[:5]}"


def test_validation_clean(ds):
    issues = validation.run_all(ds)
    assert issues == [], issues[:10]


def test_dataset_integrity_notes(ds):
    assert ds.integrity_issues == []
