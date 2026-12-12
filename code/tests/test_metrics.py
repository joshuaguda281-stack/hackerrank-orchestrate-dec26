"""Primary/secondary metric computation tests against worked sample numbers."""
import pytest

from code import config
from code.agents.decision_agent import DecisionAgent
from code.analytics.text_signals import extract_signals
from code.data.loader import load_dataset


@pytest.fixture(scope="module")
def ds():
    return load_dataset(config.SAMPLE_REQUESTS_CSV, sample_mode=True)


@pytest.fixture(scope="module")
def agent(ds):
    return DecisionAgent(ds)


def _row(ds, case_id):
    return ds.request_by_case[case_id]


def test_case_01_metrics(agent, ds):
    result = agent.decide(_row(ds, "case_01"))
    by_pair = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in result.decision_metrics}
    assert by_pair[("ad_13", "scope_110")]["primary"]["value"] == 6
    assert by_pair[("ad_12", "scope_110")]["primary"]["value"] == 9
    assert by_pair[("ad_13", "scope_29")]["secondary"]["value"] == 3.33
    assert by_pair[("ad_12", "scope_29")]["secondary"]["status"] == "pending"
    assert by_pair[("ad_12", "scope_29")]["secondary"]["meets_limit"] is None
    assert by_pair[("ad_13", "scope_110")]["secondary"]["meets_limit"] is False
    assert by_pair[("ad_12", "scope_110")]["secondary"]["meets_limit"] is True


def test_case_12_net_value_formula(agent, ds):
    result = agent.decide(_row(ds, "case_12"))
    by_pair = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in result.decision_metrics}
    assert by_pair[("ad_53", "scope_46")]["primary"]["value"] == 343
    assert by_pair[("ad_51", "scope_46")]["primary"]["value"] == 436
    assert by_pair[("ad_53", "scope_101")]["primary"]["value"] == 329
    assert by_pair[("ad_52", "scope_101")]["secondary"]["status"] == "pending"


def test_case_636_metrics_include_counts(agent, ds):
    result = agent.decide(_row(ds, "case_636"))
    for metric in result.decision_metrics:
        secondary = metric["secondary"]
        assert secondary["status"] == "confirmed"
        assert isinstance(secondary["numerator"], int)
        assert isinstance(secondary["denominator"], int)
    values = {(m["ad_variant_id"]): m["primary"]["value"] for m in result.decision_metrics}
    assert values["ad_139"] == 4.21 and values["ad_142"] == 3.64


def test_secondary_operator_ge_is_respected(agent, ds):
    row = dict(_row(ds, "case_01"))
    row["case_id"] = "synthetic_ge"
    row["secondary_operator"] = ">="
    row["secondary_limit_pct"] = "11"
    result = agent.decide(row)
    for metric in result.decision_metrics:
        assert metric["secondary"]["operator"] == ">="
        assert metric["secondary"]["limit"] == 11
        if metric["secondary"]["value"] is not None:
            expected = metric["secondary"]["value"] >= 11
            assert metric["secondary"]["meets_limit"] is expected


def test_text_signal_extraction():
    question = ("The signed contribution terms published and effective on 2026-12-15 are "
                "$22 per qualifying unit for ad_09 and $25 for ad_11. The team can reserve an "
                "experiment at $25 of media for each arm and the readout setup is $6 once, "
                "with the result needed by January 5.")
    signals = extract_signals(question, "2026-12-16")
    assert signals.unit_value_by_ad == {"ad_09": 22.0, "ad_11": 25.0}
    assert signals.arm_price_usd == 25.0
    assert signals.one_time_fee_usd == 6.0
    assert signals.result_date == "2027-01-05"  # Jan 5 resolves to the next year
    late = extract_signals(question, "2026-12-14")
    assert late.unit_value_by_ad == {}  # terms not yet effective are ignored


def test_future_dated_evidence_excluded(agent, ds):
    row = dict(_row(ds, "case_01"))
    row["case_id"] = "synthetic_early"
    row["as_of"] = "2026-05-25"
    result = agent.decide(row)
    assert result.decision_metrics == []
    assert result.allocations == []
    assert float(result.unallocated_budget_usd) == float(row["budget_usd"])
