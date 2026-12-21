"""Pure text/URL rules. No browser here, so everything is unit-testable."""
from __future__ import annotations

import re
from urllib.parse import unquote, urljoin, urlparse

VIN = re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-HJ-NPR-Za-hj-npr-z0-9]{11}[A-HJ-NPR-Za-hj-npr-z0-9]\d{5}(?![A-Za-z0-9])")
YEAR = re.compile(r"(?<!\d)20[2-3]\d(?!\d)")
USED = re.compile(r"\b(used|pre[-_ ]?owned|preowned|certified|cpo|bargain)\b", re.I)
ASSET = re.compile(r"\.(jpe?g|png|gif|webp|svg|pdf|css|js|xml|ico|mp4)$", re.I)

_TWO_PART_TLDS = {"co.uk", "com.au", "co.nz", "on.ca", "com.mx"}


def normalize_url(raw: str) -> str:
    raw = raw.strip()
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    if not urlparse(raw).hostname:
        raise ValueError(f"not a URL: {raw!r}")
    return raw


def site_key(url: str) -> str:
    """Registrable domain, so shop.dealer.com and www.dealer.com match."""
    p = urlparse(url)
    host = (p.hostname or "").lower()
    if host == "localhost" or re.fullmatch(r"[\d.]+", host):
        return p.netloc
    parts = host.split(".")
    n = 3 if ".".join(parts[-2:]) in _TWO_PART_TLDS else 2
    return ".".join(parts[-n:])


def same_site(a: str, b: str) -> bool:
    return site_key(a) == site_key(b)


def _words(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", unquote(s).lower()).strip()


_INV_NEG = re.compile(
    r"\b(special|specials|offer|offers|incentive|incentives|service|parts|finance|financing|lease|leasing|"
    r"research|review|reviews|compare|comparison|career|careers|blog|news|trade|sell|value|about|contact|"
    r"staff|hours|directions|collision|body|tire|tires|rental|accessories|brochure|custom order|build|"
    r"reserve|coupon|coupons|warranty|login|account|saved|arrivals blog|privacy)\b")


def score_inventory_link(href: str, text: str, base: str) -> int:
    """How likely is this link the full new-vehicle inventory list? 0 = no."""
    url = urljoin(base, href)
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not same_site(url, base) or ASSET.search(p.path):
        return 0
    if VIN.search(url):
        return 0
    path, query, label = _words(p.path), _words(p.query), _words(text)
    if not path and not query:
        return 0
    everything = f"{path} {query} {label}"
    if USED.search(everything) or _INV_NEG.search(everything):
        return 0
    score = 0
    if re.search(r"\bnew\b", label):
        score += 3
        if re.search(r"\b(inventory|vehicles?|cars?|trucks?)\b", label):
            score += 5
        if re.search(r"\b(all|view|search|shop|browse)\b", label):
            score += 2
    elif re.search(r"\b(inventory|all vehicles|shop vehicles)\b", label):
        score += 2
    compact = path.replace(" ", "")
    if re.search(r"(newinventory|inventorynew|searchnew|newvehicles?|newcars|searchnewvehicles|newautos)", compact):
        score += 7
    elif re.search(r"\bnew\b", path):
        score += 4
    if re.search(r"(type|condition|search|new used|inventory type|cond) ?(i )?n(ew)?\b", query):
        score += 5
    if re.search(r"\b(inventory|search|vehicles|vehiclesearchresults)\b", path):
        score += 2
    if not re.search(r"\bnew\b", everything) and "new" not in compact:
        return min(score, 3)  # combined inventory: usable, but a last resort
    # Prefer the whole list over one model or a filtered slice of it.
    depth = len([s for s in p.path.split("/") if s])
    score -= max(0, depth - 2) * 2
    score -= min(4, query.count(" ") // 4)
    if YEAR.search(label) or YEAR.search(path):
        score -= 4
    return max(score, 0)


def score_vehicle_link(href: str, text: str, base: str) -> int:
    """How likely is this link one specific new vehicle? 0 = no."""
    url = urljoin(base, href)
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not same_site(url, base) or ASSET.search(p.path):
        return 0
    path, label = _words(p.path), _words(text)
    if USED.search(path) or re.match(r"^(certified )?(used|pre owned|certified)\b", label):
        return 0
    if re.search(r"\b(print|printvdp|compare|share|carfax|window ?sticker|finance|payment|trade|apply|"
                 r"checkout|blog|research|service|special|specials|offers?)\b", path):
        return 0
    score = 0
    vin_in_path, vin_in_query = VIN.search(unquote(p.path)), VIN.search(unquote(p.query))
    if vin_in_path:
        score += 10
    elif vin_in_query:
        score += 7
    if YEAR.search(path):
        score += 3
        # e.g. /new/Honda/2027-Honda-Civic-<hash>.htm, /auto/new-2027-honda.../123/
        if re.search(r"\bnew\b", path) and (re.search(r"[0-9a-f]{12,}", path) or re.search(r"\d{5,}", path)):
            score += 6
    if re.search(r"(vehicledetails|viewdetails|vehicle details|\bvdp\b|\bdetails?\b)", path):
        score += 3
    if re.search(r"\bnew\b", path):
        score += 2
    if YEAR.search(label):
        score += 1
    return score if score >= 8 else 0


_CTA = [
    (re.compile(r"\b(check|confirm|verify)\b.{0,20}\bavailab", re.I), 100),
    (re.compile(r"\b(request|get|need) (more )?(info|information|details)\b|\bmore info(rmation)?\b", re.I), 90),
    (re.compile(r"\bask (a|us a|about|the dealer)\b|\bhave a question\b|\binquir", re.I), 88),
    (re.compile(r"\b(contact|message|email) (us|dealer|seller|the dealer|sales)\b|\bi'?m interested\b", re.I), 85),
    (re.compile(r"\b(get|see|view|unlock|request|claim|show)\b.{0,24}\b(e-?price|price|quote|pricing|offer|discount|deal)\b|\be-?price\b|\brequest a quote\b", re.I), 80),
    (re.compile(r"\b(schedule|book|request)\b.{0,16}\b(test drive|appointment|visit)\b|\btest drive\b", re.I), 60),
]
_CTA_NEG = re.compile(
    r"\b(call|chat|text us|text me|financ|credit|approved|approval|qualif|trade|payment|calculat|share|print|compare|"
    r"save|brochure|directions|service|parts|sticker|carfax|login|sign in|buy online|start (my )?(deal|purchase)|"
    r"facebook|accessor|subscribe|disclaimer|details? and disclaimer|sell)", re.I)


def score_cta(text: str, href: str = "") -> int:
    """Rank a vehicle-page button by how likely it opens a plain inquiry form."""
    t = re.sub(r"\s+", " ", text).strip()
    if not t or len(t) > 70 or href.lower().startswith(("tel:", "sms:", "mailto:")):
        return 0
    if _CTA_NEG.search(t):
        return 0
    return max((s for rx, s in _CTA if rx.search(t)), default=0)


_HONEYPOT = re.compile(r"honey|leave (this )?(field )?(blank|empty)|should be left unchanged|validation purposes|do not fill", re.I)


def classify_field(f: dict) -> str:
    """Map one form control to the piece of lead data it wants."""
    kind = f.get("type", "")
    ident = " ".join(str(f.get(k) or "") for k in ("name", "id"))
    ident = re.sub(r"([a-z])([A-Z])", r"\1 \2", ident)
    ident = re.sub(r"[^A-Za-z0-9]+", " ", ident).lower()
    label = " ".join(str(f.get(k) or "") for k in ("label", "aria", "placeholder")).lower()
    if _HONEYPOT.search(f"{ident} {label}"):
        return "honeypot"
    if kind == "password":
        return "password"
    if kind in ("checkbox", "radio"):
        return kind
    auto = (f.get("autocomplete") or "").lower()
    auto_map = {"given-name": "first", "family-name": "last", "name": "full", "email": "email",
                "tel": "phone", "tel-national": "phone", "postal-code": "zip"}
    if kind != "select" and auto.split(" ")[-1] in auto_map:
        return auto_map[auto.split(" ")[-1]]
    # A human-readable label beats the name attribute; names are often generic (input_3).
    for s in (label, ident):
        if re.search(r"social security|\bssn\b|date of birth|\bdob\b|driver'?s? licen", s):
            return "sensitive"
        if re.search(r"prefer|best (way|method)|contact (method|by|via|preference)|how (should|would|can)", s):
            return "contact_method"
        if re.search(r"\bfriend|recipient", s):
            return "friend"
        if re.search(r"e ?-?mail", s):
            return "email"
        if re.search(r"\b(phone|mobile|cell|telephone|tel)\b|phone", s):
            return "phone"
        if re.search(r"\bfirst\b|\bfname\b|firstname|given name", s):
            return "first"
        if re.search(r"\blast\b|\blname\b|lastname|surname|family name", s):
            return "last"
        if re.search(r"\bzip\b|zipcode|postal", s):
            return "zip"
        if re.search(r"\b(comment|message|question|note|inquiry|enquiry)s?\b", s):
            return "message"
        if re.search(r"\bdate\b|\bday\b", s):
            return "date"
        if re.search(r"\btime\b", s):
            return "time"
        if re.search(r"\b(full|your|customer|contact)? ?name\b", s) and not re.search(r"user|company|business|dealer|model|vehicle|street", s):
            return "full"
    if kind == "email":
        return "email"
    if kind == "tel":
        return "phone"
    if kind == "textarea":
        return "message"
    return "select" if kind == "select" else "other"


_CONSENT_NO = re.compile(r"^\s*no\b.{0,25}\b(do not|don'?t|not)\b.{0,15}\b(want|wish|agree|consent)|^\s*no,? (thanks|thank you)\b", re.I)
_CONSENT_YES = re.compile(r"\b(agree|consent|accept|acknowledge|authori[sz]e|i understand|opt.?in)\b|privacy|terms", re.I)
_CONSENT_SKIP = re.compile(r"\b(newsletter|subscribe|e-?mail me (offers|specials)|save (my|this) (info|details)|remember me|trade.?in|financ)", re.I)


def is_consent_no(label: str) -> bool:
    return bool(_CONSENT_NO.search(label))


def consent_choice(labels: list[str]) -> list[int]:
    """Indexes of checkboxes to tick for privacy/terms/consent.
    If the form offers an explicit 'No, I do not want ...' answer, that one is chosen instead of any 'Yes'."""
    no = [i for i, l in enumerate(labels) if _CONSENT_NO.search(l)]
    if no:
        return no
    return [i for i, l in enumerate(labels) if _CONSENT_YES.search(l) and not _CONSENT_SKIP.search(l)]


_FORM_BAD = re.compile(r"\b(credit application|get (pre-?)?(approved|qualified)|social security|newsletter|subscribe|"
                       r"sign in|log ?in|create (an )?account|value your trade|trade-?in value|schedule service|"
                       r"service appointment|order parts|email (this )?to a friend|unsubscribe|payment calculator)\b", re.I)
_FORM_GOOD = re.compile(r"\b(availability|request (more )?info|more information|e-?price|best price|quote|contact us|"
                        r"ask a question|interested|test drive|inquiry|get price|get in touch|message us)\b", re.I)


def score_form(form: dict) -> int:
    """Is this visible form a plain vehicle inquiry form? 0 = no."""
    kinds = [classify_field(f) for f in form["fields"] if f["visible"]]
    if "password" in kinds or "sensitive" in kinds or "friend" in kinds:
        return 0
    has_name = any(k in kinds for k in ("first", "last", "full"))
    reach = ("email" in kinds) + ("phone" in kinds)
    if not reach or not form["buttons"]:
        return 0
    text = " ".join([form.get("title", ""), form.get("text", "")[:600], " ".join(b["text"] for b in form["buttons"])])
    if _FORM_BAD.search(form.get("title", "") + " " + " ".join(b["text"] for b in form["buttons"])):
        return 0
    # Email alone is a newsletter box. Name is required, or both contact fields.
    if not has_name and reach < 2:
        return 0
    score = 10 + 5 * reach + (5 if has_name else 0) + (4 if _FORM_GOOD.search(text) else 0)
    if _FORM_BAD.search(text):
        score -= 8
    if form.get("in_dialog"):
        score += 4
    return max(score, 0)


_SUBMIT_GOOD = re.compile(r"\b(submit|send|request|check availability|confirm availability|get|contact|inquire|schedule|book|reserve|apply|confirm|ask|next|continue|finish|done|go|unlock|save|see|view)\b", re.I)
_SUBMIT_BAD = re.compile(r"\b(close|cancel|back|previous|reset|clear|upload|search|chat|call (us|now)|trade|share|facebook|google|sign in|log ?in|credit|prequal)\b|^x$|^×$", re.I)


def pick_submit(buttons: list[dict]) -> dict | None:
    best, best_score = None, 0
    for b in buttons:
        if not b["visible"]:
            continue
        t = b["text"].strip()
        score = 0 if _SUBMIT_BAD.search(t) else (5 if b["type"] == "submit" else 0) + (4 if _SUBMIT_GOOD.search(t) else 0)
        if score >= best_score and score > 0:  # ties: the later button is usually the submit
            best, best_score = b, score
    if best is None:  # unfamiliar wording: accept it only when there is a single candidate
        rest = [b for b in buttons if b["visible"] and b["text"].strip() and not _SUBMIT_BAD.search(b["text"].strip())]
        best = rest[0] if len(rest) == 1 else None
    return best


_CONFIRM = re.compile(
    r"thank(s| you)\b|"
    r"\b(we('ve| have)?|has been|was|been|successfully|is) (successfully )?(received|submitted|sent)\b|"
    r"\b(received|got) your (request|inquiry|message|submission|information|info|lead)\b|"
    r"\b(request|inquiry|message|submission|form|information) (received|sent|submitted)\b|"
    r"\bsubmission (was )?(successful|complete)|\bsuccess(fully)?!", re.I)
# Polite phrases that are not a receipt: chat greetings, loading states, marketing.
_CONFIRM_NEG = re.compile(
    r"thank(s| you),? (for|so much for) (visiting|stopping|choosing|your patience|being|shopping|browsing|considering|your business|trusting)|"
    r"\b(will be|once|after|when|until|before|if) .{0,30}(received|submitted|sent)\b|"
    r"\bnot (been )?(received|submitted|sent)\b|\bthanks to\b|\bno thanks?\b|"
    r"how (can|may) (i|we) help|unable|could ?n[o']t|failed|error|"
    r"code (was|has been) sent|verification code", re.I)
_ERROR = re.compile(
    r"\b(is|are|field) (a )?required\b|\brequired field|\bplease (enter|provide|select|check|choose|correct|fill|complete|accept|agree|try again)\b|"
    r"\b(invalid|not valid|isn'?t valid|must be (a )?valid)\b|\bthere (was|were) (a |an )?(problem|error|issue)|"
    r"\b(something|submission) (went wrong|failed)\b|\b(unable|could not|couldn'?t) (to )?(submit|send|process)\b|"
    r"\bthis field\b|\berror (submitting|sending|occurred)", re.I)


def find_confirmation(new_lines: list[str]) -> str:
    """First newly shown line that says the site received the inquiry."""
    for line in new_lines:
        if len(line) <= 400 and _CONFIRM.search(line) and not _CONFIRM_NEG.search(line):
            return line
    return ""


_STRONG_RECEIPT = re.compile(
    r"\b(received|submitted|been sent|was sent|message sent|request sent)\b|"
    r"thank(s| you)\b.{0,30}\b(inquiry|enquiry|interest|request|submission|message|contacting|reaching out|entry|information)\b|"
    r"\bwe('ll| will) (be in touch|contact you|get back|reach out|respond)", re.I)


def strong_receipt(line: str) -> bool:
    """A receipt clear enough to count even when the network request itself was not visible."""
    return bool(_STRONG_RECEIPT.search(line))


def is_captcha_error(text: str) -> bool:
    return bool(re.search(r"re-?captcha|captcha|bot (check|detection)|verify you are human", text, re.I))


def find_errors(new_lines: list[str]) -> list[str]:
    return [l for l in new_lines if len(l) <= 250 and _ERROR.search(l)][:6]


def is_thank_you_url(before: str, after: str) -> bool:
    if before.split("#")[0] == after.split("#")[0]:
        return False
    return bool(re.search(r"thank[-_]?(you|s)|confirm(ation|ed)|submitted|success", urlparse(after).path + "?" + urlparse(after).query, re.I))


_WALL = re.compile(
    r"access (to this page has been )?denied|attention required!? ?\|? ?cloudflare|just a moment|verify(ing)? (that )?you are (a )?human|"
    r"checking (if the site connection is secure|your browser)|pardon our interruption|request unsuccessful\. incapsula|"
    r"are you a robot|press & hold|unusual traffic|you have been blocked|performing security verification", re.I)


def looks_like_wall(title: str, body: str, http_status: int | None) -> str:
    """Reason text if this page is a bot wall rather than the dealer's page."""
    short = len(body) < 1500
    m = _WALL.search(title) or (_WALL.search(body) if short else None)
    if m:
        return f'bot protection page ("{m.group(0)}")'
    if http_status in (401, 403, 429) and short:
        return f"site refused the request (HTTP {http_status})"
    return ""


_ST = r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|P[AR]|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
_STATE_NAMES = (r"(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|"
                r"Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|"
                r"Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|"
                r"Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|"
                r"Wisconsin|Wyoming)")
_ADDR = re.compile(rf"\b(?:{_ST}|{_STATE_NAMES})\.?,?\s+(\d{{5}})(?:-\d{{4}})?\b")


def find_zip(structured: str, text: str) -> str:
    """Dealer ZIP from structured data first, then from a 'City, ST 12345' address."""
    m = re.search(r'"postalCode"\s*:\s*"?(\d{5})', structured)
    if m:
        return m.group(1)
    hits = _ADDR.findall(text)
    return max(hits, key=hits.count) if hits else ""
