"""POST /api/billing/webhook through the real app (main.app), with Stripe's own signature check.

Events are signed with the SDK's generate_signature_header and verified by the real
stripe.Webhook.construct_event, so the SDK's object types reach the handler as in production.
Only stripe.Subscription.retrieve (the one network call) is faked, returning real SDK objects.
The database is the in-memory Supabase fake from tests/invariants/test_ownership.py, loaded under
its own module name as tests/test_ownership_gaps.py does.
"""

import importlib.util
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
import stripe

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_billing_webhook",
    Path(__file__).parent / "invariants" / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

SECRET = "whsec_test_secret"
PATH = "/api/billing/webhook"
PERIOD_END = 1798761600  # 2027-01-01T00:00:00Z
def iso(timestamp):
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


PERIOD_END_ISO = iso(PERIOD_END)
CUSTOMERS = {"user-a": "cus_a", "user-b": "cus_b"}  # the admin profile has no Stripe customer


@pytest.fixture
def stripe_state(world, monkeypatch):
    import routers.billing as billing

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(billing, "_stripe", None)
    monkeypatch.setattr(stripe, "api_key", None)
    for row in world.db.tables["user_profiles"]:
        row.update({"stripe_customer_id": CUSTOMERS.get(row["id"]), "stripe_subscription_id": None,
                    "subscription_plan": "free", "subscription_status": None, "current_period_end": None})
    state = Stripe()
    monkeypatch.setattr(stripe.Subscription, "retrieve", state.retrieve)
    return state


class Stripe:
    """Stripe's current view of each subscription. Retrieving an unknown one is a test error."""

    def __init__(self):
        self.subscriptions, self.retrieved, self.error = {}, [], None

    def retrieve(self, subscription_id, **_kwargs):
        self.retrieved.append(subscription_id)
        if self.error:
            raise self.error
        if subscription_id not in self.subscriptions:
            raise AssertionError(f"no network in tests: unexpected retrieve({subscription_id!r})")
        return stripe.Subscription.construct_from(self.subscriptions[subscription_id], "sk_test_dummy")


def subscription(sub_id="sub_a", customer="cus_a", status="active", period_end=PERIOD_END, on_item=True):
    sub = {"id": sub_id, "object": "subscription", "customer": customer, "status": status,
           "items": {"object": "list", "data": [{"id": f"si_{sub_id}", "object": "subscription_item"}]}}
    if period_end is not None:
        if on_item:
            sub["items"]["data"][0]["current_period_end"] = period_end
        else:
            sub["current_period_end"] = period_end
    return sub


def send(app, event_type, obj, secret=SECRET, timestamp=None, signature=None):
    payload = json.dumps({"id": "evt_1", "object": "event", "type": event_type, "data": {"object": obj}})
    header = signature or stripe.WebhookSignature.generate_signature_header(payload, secret, timestamp=timestamp)
    return inv.call(app, "POST", PATH, content=payload.encode(),
                    headers={"stripe-signature": header, "content-type": "application/json"})


def deliver(app, stripe_state, event_type, event_sub, current=None, **kwargs):
    """Send `event_sub` in an event while Stripe holds `current` (by default the same) for it."""
    stripe_state.subscriptions[event_sub["id"]] = current or event_sub
    return send(app, event_type, event_sub, **kwargs)


def profile(world, user_id):
    row = next(r for r in world.db.tables["user_profiles"] if r["id"] == user_id)
    return {k: row.get(k) for k in ("subscription_plan", "subscription_status", "stripe_subscription_id",
                                    "current_period_end")}


def profile_writes(world):
    return [w for w in world.db.writes if w.table == "user_profiles"]


FREE = {"subscription_plan": "free", "subscription_status": None, "stripe_subscription_id": None,
        "current_period_end": None}


# ---------------------------------------------------------------------------
# Subscriptions reach the right profile, as Stripe has them now
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("event_type", ["customer.subscription.created", "customer.subscription.updated"])
def test_an_active_subscription_upgrades_only_its_customer(app, world, stripe_state, event_type):
    response = deliver(app, stripe_state, event_type, subscription())

    assert response.status_code == 200, response.text
    assert stripe_state.retrieved == ["sub_a"]
    assert profile(world, "user-a") == {"subscription_plan": "pro", "subscription_status": "active",
                                        "stripe_subscription_id": "sub_a", "current_period_end": PERIOD_END_ISO}
    assert profile(world, "user-b") == FREE
    assert [w.matched[0]["id"] for w in profile_writes(world)] == ["user-a"]


def test_a_late_active_event_does_not_undo_a_cancellation(app, world, stripe_state):
    # Stripe already has sub_a canceled; the "active" event was delivered after the cancellation.
    response = deliver(app, stripe_state, "customer.subscription.updated", subscription(status="active"),
                       current=subscription(status="canceled", period_end=PERIOD_END + 86400))

    assert response.status_code == 200, response.text
    assert stripe_state.retrieved == ["sub_a"]
    p = profile(world, "user-a")
    assert (p["subscription_plan"], p["subscription_status"], p["current_period_end"]) == (
        "free", "canceled", iso(PERIOD_END + 86400))


def test_a_deleted_subscription_downgrades_from_the_events_own_copy(app, world, stripe_state):
    assert deliver(app, stripe_state, "customer.subscription.created", subscription()).status_code == 200
    stripe_state.retrieved.clear()

    response = send(app, "customer.subscription.deleted", subscription(status="canceled"))

    assert response.status_code == 200, response.text
    assert stripe_state.retrieved == []
    p = profile(world, "user-a")
    assert (p["subscription_plan"], p["subscription_status"]) == ("free", "canceled")


@pytest.mark.parametrize("status,plan", [
    ("active", "pro"), ("trialing", "pro"), ("past_due", "pro"),
    ("canceled", "free"), ("unpaid", "free"), ("incomplete", "free"),
    ("incomplete_expired", "free"), ("paused", "free"),
])
def test_every_stripe_status_maps_to_a_plan(app, world, stripe_state, status, plan):
    assert deliver(app, stripe_state, "customer.subscription.updated", subscription(status=status)).status_code == 200

    p = profile(world, "user-a")
    assert (p["subscription_plan"], p["subscription_status"]) == (plan, status)


def test_the_period_end_falls_back_to_the_subscription_level_field(app, world, stripe_state):
    assert deliver(app, stripe_state, "customer.subscription.updated", subscription(),
                   current=subscription(on_item=False)).status_code == 200

    assert profile(world, "user-a")["current_period_end"] == PERIOD_END_ISO


def test_an_old_subscription_ending_does_not_downgrade_a_newer_one(app, world, stripe_state):
    assert deliver(app, stripe_state, "customer.subscription.created", subscription(sub_id="sub_new")).status_code == 200
    writes = len(profile_writes(world))

    response = send(app, "customer.subscription.deleted", subscription(sub_id="sub_old", status="canceled"))

    assert response.status_code == 200, response.text
    assert len(profile_writes(world)) == writes
    p = profile(world, "user-a")
    assert (p["subscription_plan"], p["stripe_subscription_id"]) == ("pro", "sub_new")


def test_a_new_subscription_replaces_an_ended_one(app, world, stripe_state):
    send(app, "customer.subscription.deleted", subscription(sub_id="sub_old", status="canceled"))
    assert deliver(app, stripe_state, "customer.subscription.created", subscription(sub_id="sub_new")).status_code == 200

    p = profile(world, "user-a")
    assert (p["subscription_plan"], p["stripe_subscription_id"]) == ("pro", "sub_new")


# ---------------------------------------------------------------------------
# Nothing is written for anyone else
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("customer", ["cus_unknown", None], ids=["unknown-customer", "no-customer"])
def test_a_subscription_of_no_known_customer_changes_no_profile(app, world, stripe_state, customer):
    response = deliver(app, stripe_state, "customer.subscription.updated",
                       subscription(sub_id="sub_x", customer=customer))

    assert response.status_code == 200, response.text
    assert profile_writes(world) == []


@pytest.mark.parametrize("event_type", ["invoice.payment_failed", "checkout.session.completed"])
def test_other_events_are_acknowledged_and_change_nothing(app, world, stripe_state, event_type):
    response = send(app, event_type, {"id": "in_1", "object": "invoice", "customer": "cus_a"})

    assert response.status_code == 200, response.text
    assert profile_writes(world) == [] and stripe_state.retrieved == []


# ---------------------------------------------------------------------------
# Forged or stale deliveries are refused before anything is read or written
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kwargs", [
    pytest.param({"secret": "whsec_someone_else"}, id="another-secret"),
    pytest.param({"timestamp": int(time.time()) - 3600}, id="replayed-an-hour-later"),
    pytest.param({"signature": "t=1,v1=forged"}, id="forged"),
])
def test_an_unverifiable_delivery_is_refused(app, world, stripe_state, kwargs):
    response = deliver(app, stripe_state, "customer.subscription.created", subscription(), **kwargs)

    assert response.status_code == 400, response.text
    assert profile_writes(world) == [] and stripe_state.retrieved == []


def test_without_a_webhook_secret_nothing_is_accepted(app, world, stripe_state, monkeypatch):
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET")

    response = send(app, "customer.subscription.created", subscription())

    assert response.status_code == 503, response.text
    assert profile_writes(world) == [] and stripe_state.retrieved == []


# ---------------------------------------------------------------------------
# Stripe being unreachable: retry later; a subscription that's gone: acknowledge
# ---------------------------------------------------------------------------

def test_a_stripe_outage_is_a_500_so_stripe_retries_and_nothing_is_written(app, world, stripe_state):
    stripe_state.error = stripe.APIConnectionError("Stripe is unreachable")

    response = send(app, "customer.subscription.updated", subscription())

    assert response.status_code == 500
    assert stripe_state.retrieved == ["sub_a"] and profile_writes(world) == []


def test_a_subscription_stripe_no_longer_has_is_acknowledged(app, world, stripe_state):
    stripe_state.error = stripe.InvalidRequestError("No such subscription: 'sub_a'", "id", code="resource_missing")

    response = send(app, "customer.subscription.updated", subscription())

    assert response.status_code == 200, response.text
    assert stripe_state.retrieved == ["sub_a"] and profile_writes(world) == []
