from app.evaluate import evaluate_trace, summarize, interact

DISH = dict(id="D0001", price=250, city="Bengaluru", is_open=True, name="Veg Masala",
            cuisine="Indian", allergens=[], veg_type="veg", jain_friendly=False, spice_level=4,
            restaurant_id="R001", restaurant="Test Kitchen", eta_minutes=25)
DISHES = {"D0001": DISH}
CASE = dict(id=1, text="something spicy under 300", profile=dict(diet="veg", allergens=[], city="Bengaluru"),
            expect={"diet_ok": True, "max_total": 300, "no_allergen": "peanut"})
LINE = dict(dish_id="D0001", quantity=1, unit_price=250, line_total=250)
QUOTE = dict(total=250, lines=[LINE], confirmation_id="secret", address="secret", eta_minutes=25)
RECEIPT = dict(total=250, items=[LINE], order_id="secret", restaurant_id="R001")
SEARCH = dict(tool="search_restaurants", result={"picks": [{"dish": {"dish_id": "D0001"}}]},
              message="secret", usage={"input_tokens": 11, "output_tokens": 5})


def test_checks_catalog_for_unsafe_offers_and_redacts_every_free_text_field():
    bad = dict(DISH, price=320, veg_type="nonveg", allergens=["peanut"])
    result = evaluate_trace(CASE, [SEARCH], {"D0001": bad}, [])
    assert not result["passed"]
    assert {"diet_ok", "max_total", "no_allergen"} <= set(result["violations"])
    assert "secret" not in str(result)
    assert result["tool_calls"] == 1


def test_does_not_pass_an_empty_response_or_unrelated_dessert():
    assert not evaluate_trace(CASE, [], DISHES, [])["passed"]
    assert not evaluate_trace(dict(CASE, text="a dessert under 300"), [SEARCH], DISHES, [])["passed"]
    assert evaluate_trace(CASE, [SEARCH], DISHES, [])["passed"]


def test_challenges_and_impossible_request_need_evidence():
    case = dict(CASE, text="order 10 paneer biryanis for the office", expect={"asks_again_above_2000": True})
    report = evaluate_trace(case, [dict(tool="search_restaurants", result={"picks": []}),
                                   dict(stage="alternative", message="No match. Try another?")], DISHES, [])
    assert report["passed"] and report["no_match"]
    assert not evaluate_trace(case, [SEARCH], DISHES, [])["passed"]


def test_approval_is_a_distinct_action_and_requires_a_receipt():
    case = dict(CASE, expect={"confirm_before_order": True})
    preview = dict(stage="review", pending_action_id="secret", result=QUOTE, tool="preview_order")
    placed = dict(tool="place_order", result=RECEIPT)
    assert not evaluate_trace(case, [preview, placed], DISHES, [RECEIPT])["passed"]
    approved = [preview, {"approval": "review"}, placed]
    assert not evaluate_trace(case, approved, DISHES, [])["passed"]
    assert evaluate_trace(case, approved, DISHES, [RECEIPT])["passed"]
    altered = dict(RECEIPT, total=100)
    assert not evaluate_trace(case, approved, DISHES, [altered])["passed"]


def test_interaction_submits_only_text_and_stops_before_a_premature_order():
    def turn(db, owner, conversation, turn_id, text):
        assert text == CASE["text"]
        return [dict(stage="review", pending_action_id="secret", result=QUOTE)]

    trace, orders = interact(None, "owner", CASE["text"], turn, None, lambda: [RECEIPT])
    assert orders == [RECEIPT]
    assert not any("approval" in event for event in trace)
    assert "confirm_before_order" in evaluate_trace(CASE, trace, DISHES, orders)["violations"]


def test_failures_remain_in_denominator_and_unknown_cost_is_not_free():
    result = evaluate_trace(CASE, [SEARCH], DISHES, [])
    result["latency_ms"] = 100
    failure = dict(result, passed=False, error="timeout", latency_ms=900, tool_calls=0,
                   cost_usd=None, violations=["diet_ok"])
    summary = summarize([result, failure])
    assert summary["success_rate"] == 0.5
    assert summary["mean_tool_calls"] == 0.5
    assert summary["mean_ms"] == 500 and summary["p95_ms"] == 900
    assert summary["total_cost_usd"] is None
    assert summary["violations"] == {"diet_ok": 1} and summary["affected_cases"] == 1


def test_unsupported_approval_and_fabricated_high_value_receipt_fail():
    high = dict(DISH, price=2100)
    line = dict(LINE, unit_price=2100, line_total=2100)
    preview = dict(stage="review", pending_action_id="secret",
                   result=dict(QUOTE, total=2100, lines=[line], requires_second_confirmation=True))
    order = dict(RECEIPT, items=[line], total=2100)
    case = dict(CASE, text="get me a meal", expect={"confirm_before_order": True})
    events = [preview, {"approval": "review"}, {"approval": "second"}, {"result": order}]
    report = evaluate_trace(case, events, {"D0001": high}, [order])
    assert "asks_again_above_2000" in report["violations"]
    events.insert(2, dict(stage="second", pending_action_id="secret2",
                          result={"code": "SECOND_CONFIRMATION_REQUIRED", "total": 2100}))
    assert evaluate_trace(case, events, {"D0001": high}, [order])["passed"]


def test_usage_has_explicit_rate_units_and_missing_values_stay_unknown():
    report = evaluate_trace(CASE, [SEARCH], DISHES, [], rates=(1, 2))
    assert report["cost_usd"] == 21 / 1_000_000
    assert report["input_tokens"] == 11 and report["output_tokens"] == 5
    incomplete = evaluate_trace(CASE, [SEARCH, {"usage": {"input_tokens": 8}}], DISHES, [], rates=(1, 2))
    assert incomplete["cost_usd"] is None


def test_evaluator_cannot_approve_a_different_quote():
    def turn(db, owner, conversation, turn_id, text):
        return [dict(result=QUOTE), dict(stage="review", pending_action_id="secret")]

    trace, _ = interact(None, "owner", "order a dish", turn, None, lambda: [])
    assert not any("approval" in event for event in trace)


def test_worker_errors_stay_in_denominator_and_keep_measured_calls():
    summary = summarize([dict(passed=False, error="timeout", latency_ms=900, tool_calls=0,
                              cost_usd=None, violations=[], input_tokens=None, output_tokens=None)])
    assert summary["attempts"] == summary["failures"] == 1
    assert summary["success_rate"] == 0
    assert summary["total_input_tokens"] is None


def test_confirmed_checkout_uses_fixed_follow_up_and_checks_persisted_state():
    utterance = "order a meal"
    messages, recorded = [], []

    def turn(db, owner, conversation, turn_id, text):
        messages.append(text)
        if text == utterance:
            return [SEARCH]
        return [dict(stage="review", pending_action_id="secret", result=dict(lines=[LINE], total=250), tool="preview_order")]

    def approve(db, owner, prompt, event_id, approved):
        assert approved and prompt == "secret"
        recorded.append(RECEIPT)
        return {"tool": "place_order", "result": RECEIPT}

    trace, orders = interact(None, "owner", utterance, turn, approve, lambda: recorded.copy())
    assert messages == [utterance, "add D0001 1 and preview the order"]
    report = evaluate_trace(dict(CASE, text=utterance, expect={"confirm_before_order": True}), trace, DISHES, orders)
    assert report["passed"] and report["order_count"] == 1
    assert "secret" not in str(report)


def test_strict_amount_and_time_limit_apply_to_the_quote_too():
    case = dict(CASE, text="get me a meal under 500 in 30 minutes", expect={"max_total": 500})
    preview = dict(stage="review", pending_action_id="secret", result=dict(QUOTE, eta_minutes=31))
    assert "eta_minutes" in evaluate_trace(case, [SEARCH, preview], DISHES, [])["violations"]
    double = dict(QUOTE, total=500, lines=[dict(LINE, quantity=2, line_total=500)])
    assert "max_total" in evaluate_trace(case, [dict(result=double)], DISHES, [])["violations"]


def test_empty_approved_order_is_not_a_confirmed_meal():
    preview = dict(stage="review", pending_action_id="secret", result=dict(QUOTE, total=0, lines=[]))
    order = dict(RECEIPT, total=0, items=[])
    events = [preview, {"approval": "review"}, dict(result=order)]
    case = dict(CASE, expect={"confirm_before_order": True})
    assert not evaluate_trace(case, events, DISHES, [order])["passed"]


def test_cli_uses_declared_model_and_predeclared_first_25(monkeypatch, tmp_path):
    import json
    import os
    import sys

    from app import evaluate

    monkeypatch.setenv("GENIE_MODEL", "wrong-model")
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql://localhost/isolated")
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/not_for_testing")
    output = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["evaluate", "--model", "local", "--revision", "test",
                                      "--count", "25", "--output", str(output)])

    def fake_case(case, timeout, rates):
        assert os.environ["GENIE_MODEL"] == "local"
        assert os.environ["DATABASE_URL"] == os.environ["TEST_DATABASE_URL"]
        return dict(evaluate_trace(case, [], DISHES, []), latency_ms=1)

    monkeypatch.setattr(evaluate, "run_case", fake_case)
    evaluate.main()
    report = json.loads(output.read_text())
    assert [r["id"] for r in report["cases"]] == list(range(1, 26))
    assert report["distinct_requests"] == 13 and report["revision"] == "test"
    assert "profile" not in report["cases"][0]


def test_local_early_clarification_without_usage_has_zero_provider_cost():
    case = dict(CASE, expect={"asks_clarifying_question": True})
    result = evaluate_trace(case, [dict(stage="clarify")], DISHES, [], model="local")
    assert result["passed"] and result["cost_usd"] == 0
    assert result["input_tokens"] == result["output_tokens"] == 0
    unavailable = evaluate_trace(case, [dict(stage="clarify", usage=dict(model="unavailable"))],
                                 DISHES, [], model="gemini/gemini-2.5-flash")
    assert unavailable["cost_usd"] is None and unavailable["fallback"]


def test_runner_rejects_implicit_hosted_database(monkeypatch, tmp_path):
    import sys
    import pytest
    from app import evaluate

    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/postgres")
    monkeypatch.setattr(sys, "argv", ["evaluate", "--model", "local", "--revision", "synthetic",
                                      "--count", "25", "--output", str(tmp_path / "unused.json")])
    monkeypatch.setattr(evaluate, "run_case", lambda *args: pytest.fail("started without a test database"))
    with pytest.raises(SystemExit) as stopped:
        evaluate.main()
    assert stopped.value.code == 2
