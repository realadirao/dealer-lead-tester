import pytest
from leadtester import rules as r

B = "https://www.dealer.com/"


@pytest.mark.parametrize("href,text", [
    ("/new-vehicles/", "New Vehicles"), ("/new-inventory/index.htm", "New Inventory"),
    ("/searchnew.aspx", "Search New"), ("/inventory/new", "Shop New"),
    ("/VehicleSearchResults?search=new", "All New Vehicles"),
    ("https://smartpath.dealer.com/inventory?type=new", "New"),
])
def test_inventory_links(href, text):
    assert r.score_inventory_link(href, text, B) >= 5


@pytest.mark.parametrize("href,text", [
    ("/used-vehicles/", "Used"), ("/new-car-specials/", "New Specials"), ("/service/", "Service"),
    ("https://other.com/new-vehicles/", "New Vehicles"), ("/", "Home"), ("/certified/", "Certified"),
    ("/inventory/new-2027-honda-civic-2hgfe2f80vh511863/", "New 2027 Honda Civic"),
])
def test_not_inventory_links(href, text):
    assert r.score_inventory_link(href, text, B) == 0


def test_full_list_beats_model_page():
    assert r.score_inventory_link("/new-vehicles/", "New Vehicles", B) > r.score_inventory_link("/new-vehicles/accord/sport/", "New Honda Accord", B)


@pytest.mark.parametrize("href", [
    "/inventory/new-2027-honda-civic-sedan-sport-2hgfe2f80vh511863/",
    "/new/Honda/2027-Honda-Civic-aurora-il-8f1c0c0b0a0e0a6b7c.htm",
    "/viewdetails/new/2HGFE2F80VH511863/2027-honda-civic", "/auto/new-2027-ford-f150-chicago-il/10998231/",
])
def test_vehicle_links(href):
    assert r.score_vehicle_link(href, "2027 Honda Civic", B)


@pytest.mark.parametrize("href", [
    "/inventory/used-2022-honda-civic-2hgfe2f80nh511863/", "/new-vehicles/accord/",
    "/inventory/new-2027-honda-civic-2hgfe2f80vh511863/printvdp", "/blog/2027-honda-civic-review/",
])
def test_not_vehicle_links(href):
    assert r.score_vehicle_link(href, "x", B) == 0


def test_cta_order():
    s = r.score_cta
    assert s("Check Availability") > s("Get E-Price") > s("Schedule Test Drive") > 0
    for bad in ("Get Pre-Approved", "Value Your Trade", "Payment Calculator", "Chat With Us", "Share"):
        assert s(bad) == 0
    assert s("Contact Us", "tel:555") == 0


@pytest.mark.parametrize("f,want", [
    ({"label": "First Name*", "name": "input_1"}, "first"), ({"name": "contact.lastName"}, "last"),
    ({"label": "Email*", "type": "email"}, "email"), ({"placeholder": "Mobile Phone"}, "phone"),
    ({"label": "Zip Code"}, "zip"), ({"label": "Preferred Method of Contact*", "type": "select"}, "contact_method"),
    ({"label": "Phone This field is for validation purposes and should be left unchanged."}, "honeypot"),
    ({"label": "Name"}, "full"), ({"type": "textarea"}, "message"), ({"label": "Social Security Number"}, "sensitive"),
])
def test_fields(f, want):
    assert r.classify_field(f) == want


@pytest.mark.parametrize("line", [
    "Thank you! We have received your request.", "Thanks for contacting us! We will get in touch with you shortly.",
    "Your message has been sent.", "Thank you, Test. A team member will reach out.", "Request received",
])
def test_confirmation(line):
    assert r.find_confirmation([line]) == line


@pytest.mark.parametrize("line", [
    "Thanks for visiting! How can we help?", "Thank you for choosing Valley Honda", "Your info will be sent to the dealer",
    "No thanks", "Your request could not be submitted", "Check Availability", "A verification code was sent",
])
def test_not_confirmation(line):
    assert r.find_confirmation([line]) == ""


def test_errors():
    assert r.find_errors(["This field is required.", "Please enter a valid phone number", "2027 Honda Civic"]) == [
        "This field is required.", "Please enter a valid phone number"]


def test_wall():
    assert r.looks_like_wall("Just a moment...", "", 403)
    assert r.looks_like_wall("", "Forbidden", 403)
    assert not r.looks_like_wall("Valley Honda", "New Vehicles " * 300, 200)


def test_zip():
    assert r.find_zip('{"postalCode":"60504"}', "") == "60504"
    assert r.find_zip("", "4173 Ogden Avenue, Aurora, IL 60504 Stock 96161") == "60504"
    assert r.find_zip("", "stock 96161 only") == ""


def test_same_site():
    assert r.same_site("https://smartpath.dealer.com/x", "https://www.dealer.com")
    assert not r.same_site("https://dealer.com.evil.net", "https://dealer.com")


@pytest.mark.parametrize("text", ["Schedule", "Submit", "Check Availability", "Get E-Price", "Send your message", "Request a Call", "Let's do it"])
def test_submit_wording(text):
    btns = [{"text": t, "visible": True, "type": "button"} for t in (text, "close")]
    assert r.pick_submit(btns)["text"] == text


def test_consent_choice():
    sms = ["Yes, I agree to receive marketing and promotional SMS messages",
           "Yes, I agree to receive informational SMS messages. Please review our Privacy Policy and Terms of Service.",
           "No, I do not want to receive SMS notifications from Chicago Northside Toyota."]
    assert r.consent_choice(sms) == [2]
    assert r.consent_choice(["I have read and agree to the Privacy Policy", "Subscribe to our newsletter", "Email"]) == [0]
    assert r.consent_choice(["Email", "Phone"]) == []
