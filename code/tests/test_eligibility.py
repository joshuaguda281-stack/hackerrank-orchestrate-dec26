"""Eligibility, cutoff, and comparison-design tests."""
import pytest

from code import config
from code.agents import evidence_agent
from code.agents.decision_agent import DecisionAgent
from code.analytics import statistics as stats
from code.data.loader import load_dataset


@pytest.fixture(scope="module")
def ds():
    return load_dataset(config.SAMPLE_REQUESTS_CSV, sample_mode=True)


def test_eligible_scopes_only(ds):
    for request in ds.requests:
        package = evidence_agent.retrieve(ds, request)
        assert all(scope["eligible"] == 1 for scope in package.scopes)
        assert all(scope["case_id"] == request["case_id"] for scope in package.scopes)


def test_pairs_respect_cutoff_and_campaign(ds):
    for request in ds.requests:
        package = evidence_agent.retrieve(ds, request)
        client_ids = {a["ad_id"] for a in package.client_ads}
        for pair in package.pairs:
            for delivery in pair.deliveries:
                assert str(delivery["delivery_date"]) <= request["as_of"]
                assert delivery["ad_id"] in client_ids
                assert delivery["scope_id"] in {s["scope_id"] for s in package.scopes}


def test_future_effective_ad_limits_are_ignored(ds):
    request = ds.request_by_case["case_02"]
    package = evidence_agent.retrieve(ds, request)
    for pair in package.pairs:
        limit = pair.ad_limit
        if limit is not None:
            assert str(limit["effective_on"]) <= request["as_of"]
            assert str(limit["reported_on"]) <= request["as_of"]


def test_ab_test_pooling_matches_worked_numbers(ds):
    agent = DecisionAgent(ds)
    result = agent.decide(ds.request_by_case["case_01"])
    analyzed = [c for c in result.comparisons if c["status"] == "analyzed"]
    assert analyzed and analyzed[0]["comparison_id"] == "ab-test_01"
    stat = stats.build_comparison_stats(ds, package_request(ds, "case_01"),
                                        package_comparison(ds, "case_01"))
    cpos = {arm.arm_id: arm.cost_per_outcome for arm in stat.arms}
    assert sorted(cpos.values()) == [6, 9]
    secondary = {arm.arm_id: arm.secondary_value for arm in stat.arms}
    assert sorted(secondary.values()) == [4, 12]
    cheap_arm = min(stat.arms, key=lambda a: a.cost_per_outcome)
    assert stats.arm_meets_limit(cheap_arm, "<=", 10) is False


def package_request(ds, case_id):
    from code.data.relationships import parse_request
    return parse_request(ds.request_by_case[case_id])


def package_comparison(ds, case_id):
    package = evidence_agent.retrieve(ds, ds.request_by_case[case_id])
    return package.comparisons[0]
