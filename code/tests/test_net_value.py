"""Signed-reservation net-value tests over the scored corpus.

The scored set contains requests whose economics live in signed ad-limit
reasons: a full-budget reservation price, a contribution per qualifying order,
and a per-order incentive in the request. These tests recompute the projection
independently and compare it with the agent's output.
"""
import csv
import json
from pathlib import Path

import pytest

from code import config
from code.agents.decision_agent import DecisionAgent
from code.data.loader import load_dataset


RESERVATION_CASES = ["case_59", "case_145", "case_245", "case_282", "case_291",
                     "case_343", "case_346", "case_470", "case_518", "case_626"]


@pytest.fixture(scope="module")
def ds():
    return load_dataset(config.REQUESTS_CSV)


@pytest.fixture(scope="module")
def outputs(ds, tmp_path_factory):
    agent = DecisionAgent(ds)
    results = {}
    for case_id in RESERVATION_CASES:
        results[case_id] = agent.decide(ds.request_by_case[case_id])
    return results


def test_reservation_primary_values_recompute(ds, outputs):
    for case_id, result in outputs.items():
        request = ds.request_by_case[case_id]
        by_pair = {(m["ad_variant_id"], m["scope"]["scope_id"]): m
                   for m in result.decision_metrics}
        assert by_pair, case_id
        for (ad_id, scope_id), row in by_pair.items():
            limit = next(
                (l for l in ds.ad_limits_by_scope_ad.get((scope_id, ad_id), [])
                 if l["reported_on"] <= request["as_of"]
                 and l["effective_on"] <= request["as_of"]
                 and "Contribution is $" in (l["reason"] or "")), None)
            assert limit is not None, (case_id, ad_id, scope_id)
            reservation = float(limit["max_spend_usd"])
            contribution = float(limit["reason"].split("Contribution is $")[1].split(" per")[0])
            metric = result.trace["pair_metrics"]
            pair = next(m for m in metric if m["ad_id"] == ad_id and m["scope_id"] == scope_id)
            outcomes = pair["qualifying_outcomes"]
            spend = pair["spend_usd"]
            projected = int((reservation * outcomes / spend) // 1)
            expected = round(projected * (contribution - float(request["incentive_cost_usd"]))
                             - reservation, 2)
            assert row["primary"]["status"] == "confirmed", (case_id, ad_id)
            assert row["primary"]["name"] == "net_value"
            assert row["primary"]["value"] == expected, (case_id, ad_id, expected,
                                                          row["primary"]["value"])
            assert row["projected_qualifying_outcomes"] == projected


def test_reservation_books_at_most_one_positive_booking(ds, outputs):
    for case_id, result in outputs.items():
        allocations = result.allocations
        assert len(allocations) <= 1, case_id
        total = sum(a["allocation_usd"] for a in allocations)
        assert total <= float(ds.request_by_case[case_id]["budget_usd"]) + 1e-9
        assert abs(total + float(result.unallocated_budget_usd)
                   - float(ds.request_by_case[case_id]["budget_usd"])) < 0.02
        if allocations:
            funded = allocations[0]["ad_variant_id"]
            row = next(m for m in result.decision_metrics
                       if m["ad_variant_id"] == funded)
            assert row["primary"]["value"] > 0
            assert row["secondary"]["meets_limit"] is True
            assert row["secondary"]["status"] == "confirmed"
        else:
            assert float(result.unallocated_budget_usd) == float(
                ds.request_by_case[case_id]["budget_usd"])
            assert all(m["primary"]["value"] is None or m["primary"]["value"] <= 0
                       or m["secondary"]["meets_limit"] is not True
                       for m in result.decision_metrics), case_id
