import pytest
from playwright.sync_api import sync_playwright

from leadtester.__main__ import launch
from leadtester.models import Lead
from leadtester.runner import DealerRun


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = launch(p, headless=True)
        yield b
        b.close()


@pytest.fixture
def go(browser, dealer, tmp_path):
    def _go(kind, **kw):
        url, leads = dealer(kind)
        ctx = browser.new_context(viewport={"width": 1366, "height": 900})
        r = DealerRun(ctx.new_page(), url, tmp_path, Lead(), **kw).run()
        ctx.close()
        return r, leads
    return _go


def test_popup_form_with_unmarked_consent(go):
    r, leads = go("modal_consent")
    assert r.status == "CONFIRMED", r
    assert len(leads) == 1
    d = leads[0]
    assert (d["input_1"], d["input_2"], d["input_3"], d["input_4"]) == ("Test", "Lead", "test@gmail.com", "847-654-3210")
    assert d["pref"] == "Email" and d["consent"] == "1"
    assert "input_99" not in d  # honeypot untouched
    assert "used" not in r.vehicle_url


def test_iframe_form_redirect_and_dealer_zip(go):
    r, leads = go("iframe_redirect")
    assert r.status == "CONFIRMED", r
    assert len(leads) == 1 and leads[0]["contact.postalCode"] == "60504"


def test_model_overview_and_two_step_form(go):
    r, leads = go("overview_steps")
    assert r.status == "CONFIRMED", r
    assert len(leads) == 1 and leads[0]["input_4"] == "847-654-3210"


def test_shadow_dom_and_phone_mask(go):
    r, leads = go("shadow_mask")
    assert r.status == "CONFIRMED", r
    assert leads == [{"fullName": "Test Lead", "email": "test@gmail.com", "phone": "(847) 654-3210"}]


def test_inventory_found_through_sitemap(go):
    r, leads = go("hidden_menu")
    assert r.status == "CONFIRMED" and len(leads) == 1, r


def test_no_receipt_is_unconfirmed_and_sent_once(go):
    r, leads = go("silent")
    assert r.status == "UNCONFIRMED" and len(leads) == 1, r
    assert "-> 200" in r.lead_request


def test_unrelated_thank_you_is_not_a_receipt(go):
    r, leads = go("chat_thanks")
    assert r.status == "UNCONFIRMED" and leads == [], r


def test_server_error_is_rejected(go):
    assert go("server_error")[0].status == "REJECTED"


def test_captcha_is_reported_not_attempted(go):
    r, leads = go("captcha")
    assert r.status == "BLOCKED" and "reCAPTCHA" in r.reason and leads == [], r


def test_bot_wall(go):
    r, _ = go("wall")
    assert r.status == "BLOCKED" and "Access Denied" in r.reason


def test_empty_inventory_fails_clearly(go):
    r, _ = go("no_vehicles")
    assert r.status == "FAILED" and "no individual new vehicles" in r.reason


def test_dry_run_sends_nothing(go):
    r, leads = go("silent", dry_run=True)
    assert r.status == "DRY_RUN" and leads == []


def test_submit_button_outside_the_form(go):
    r, leads = go("button_outside")
    assert r.status == "CONFIRMED", r
    assert len(leads) == 1 and leads[0]["zip"] == "60504"  # ZIP box is optional here, still filled


def test_dry_run_reports_a_missing_submit_button(go):
    r, leads = go("button_outside", dry_run=True)
    assert r.status == "DRY_RUN" and '"Schedule"' in r.reason and leads == []


def test_widget_footer_button_and_consent_box(go):
    r, leads = go("panel_footer")
    assert r.status == "CONFIRMED", r
    assert len(leads) == 1 and leads[0]["sms"] == "1" and leads[0]["first"] == "Test"


def test_sms_choice_picks_no(go):
    r, leads = go("sms_choice")
    assert r.status == "CONFIRMED", r
    assert len(leads) == 1 and leads[0].get("sms_no") == "1" and "sms_mkt" not in leads[0] and "sms_info" not in leads[0]


def test_vehicle_cards_without_links(go):
    r, leads = go("vin_cards")
    assert r.status == "CONFIRMED" and "vin=" in r.vehicle_url, r
    assert len(leads) == 1


def test_parked_domain(go):
    r, leads = go("parked")
    assert r.status == "FAILED" and "redirected to another site" in r.reason, r


def test_smartpath_models_then_cards(go):
    r, leads = go("smartpath")
    assert r.status == "CONFIRMED" and "vin=" in r.vehicle_url, r
    assert len(leads) == 1


def test_receipt_when_request_is_unreadable(go):
    r, leads = go("hidden_post")
    assert r.status == "CONFIRMED", r
    assert len(leads) == 1 and any("not visible in the network log" in n for n in r.notes)


def test_phone_box_that_wants_digits(go):
    r, leads = go("phone_pattern")
    assert r.status == "CONFIRMED", r
    assert leads[0]["input_4"] == "8476543210"


def test_recaptcha_rejection_is_blocked_after_one_retry(go, dealer):
    r, leads = go("recaptcha_reject")
    assert r.status == "BLOCKED" and "reCAPTCHA" in r.reason, r
    assert len(dealer.attempts) == 2 and leads == []
