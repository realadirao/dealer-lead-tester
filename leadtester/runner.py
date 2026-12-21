"""Drives one dealership from homepage to confirmation."""
from __future__ import annotations

import re
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote_plus, urlparse

from playwright.sync_api import Error as PWError
from playwright.sync_api import Frame, Page, Request

from . import page_js as js
from . import rules
from .models import (BLOCKED, CONFIRMED, DRY_RUN, FAILED, REJECTED, UNCONFIRMED, Lead, Result, Stop)

# Frames that can never hold the dealer's own inquiry form or receipt.
_CHAT_FRAME = re.compile(r"chat|livehelp|podium|drift|intercom|gubagoo|carnow|activengage|contactatonce|messag(e|ing)r?\b|"
                         r"doubleclick|googletagmanager|facebook\.com|youtube|recaptcha|hcaptcha|challenges\.cloudflare", re.I)
_DECLINE = re.compile(r"^(deny|reject|decline|refuse|opt out|necessary only|only necessary|essential only)\b|\b(deny|reject|decline)\b.{0,20}(cookies|all)|continue without", re.I)
_ACCEPT = re.compile(r"^(accept|allow|agree|got it|ok(ay)?|i (accept|agree|understand))\b.{0,30}$", re.I)
_CONSENT_CONTEXT = "[id*=cookie i], [class*=cookie i], [id*=consent i], [class*=consent i], [id*=onetrust i], [id*=truste i], [class*=privacy i], [id*=ca-banner i], [aria-label*=cookie i], [role=alertdialog]"


class DealerRun:
    def __init__(self, page: Page, homepage: str, out: Path, lead: Lead, dry_run: bool = False,
                 budget: float = 300, log=print):
        self.page, self.out, self.lead, self.dry_run, self.log = page, out, lead, dry_run, log
        self.home = rules.normalize_url(homepage)
        self.r = Result(homepage=self.home)
        self.t0 = time.monotonic()
        self.deadline = self.t0 + budget
        self.http_status: int | None = None
        self.requests: list[Request] = []
        self.submitted = False  # once True, no other form on this site is ever sent
        self.captcha_seen = ""
        out.mkdir(parents=True, exist_ok=True)
        page.set_default_timeout(8000)
        page.on("request", self._on_request)
        page.on("dialog", self._on_dialog)
        page.context.on("page", self._on_popup)

    # ---------- small helpers ----------

    def _on_request(self, req: Request) -> None:
        if req.method in ("POST", "PUT"):
            self.requests.append(req)

    def _on_dialog(self, d) -> None:
        self.note(f"site showed an alert: {d.message[:160]}")
        self.last_alert = d.message
        d.dismiss()

    last_alert = ""

    def _on_popup(self, p: Page) -> None:
        if p is not self.page:
            try:
                p.close()
            except PWError:
                pass

    def note(self, msg: str) -> None:
        if msg not in self.r.notes:
            self.r.notes.append(msg)
        self.log(f"    {msg}")

    def stage(self, name: str) -> None:
        self.r.stage = name
        if time.monotonic() > self.deadline:
            raise Stop(UNCONFIRMED if self.submitted else FAILED, f"ran out of time at stage: {name}")
        self.log(f"  [{time.monotonic() - self.t0:5.1f}s] {name}")

    def shot(self, name: str) -> None:
        path = self.out / f"{len(self.r.screenshots) + 1:02d}-{name}.png"
        try:
            self.page.screenshot(path=str(path), timeout=10000)
            self.r.screenshots.append(path.name)
        except PWError:
            pass

    def ev(self, frame: Frame | Page, script: str, default):
        try:
            return frame.evaluate(script)
        except PWError:
            return default

    def frames(self) -> list[Frame]:
        main = self.page.main_frame
        return [main] + [f for f in self.page.frames if f is not main and not _CHAT_FRAME.search(f.url)]

    def settle(self, ms: int = 1500) -> None:
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=20000)
        except PWError:
            pass
        self.page.wait_for_timeout(ms)

    def lines(self) -> set[str]:
        out: set[str] = set()
        for f in self.frames():
            out.update(self.ev(f, js.LINES, []))
        return out

    def goto(self, url: str) -> None:
        status = None
        for attempt in (1, 2):
            try:
                resp = self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
                status = resp.status if resp else None
                break
            except PWError as e:
                first = str(e).splitlines()[0]
                if attempt == 2:
                    raise Stop(FAILED, f"could not open {url}: {first}")
                self.page.wait_for_timeout(2000)
        self.settle()
        self.check_wall(status)
        self.clear_overlays()

    def check_wall(self, status: int | None = None) -> None:
        """Stop on bot walls. Some checks pass by themselves, so wait a little; never try to solve one."""
        why = ""
        for _ in range(8):
            title = self.ev(self.page, "() => document.title", "")
            body = self.ev(self.page, "() => document.body ? document.body.innerText : ''", "")
            why = rules.looks_like_wall(title, body, status)
            if not why:
                return
            status = None if "HTTP" not in why else status
            self.page.wait_for_timeout(2000)
        self.shot("blocked")
        raise Stop(BLOCKED, why)

    def clear_overlays(self) -> None:
        """Decline cookies where that is offered, accept only if there is no other way."""
        for rx in (_DECLINE, _ACCEPT):
            for f in self.page.frames:
                try:
                    btns = f.locator(":is(" + _CONSENT_CONTEXT + ") :is(button, a, [role=button])").filter(visible=True)
                    for i in range(min(btns.count(), 12)):
                        if rx.search(re.sub(r"\s+", " ", btns.nth(i).inner_text(timeout=1000)).strip()):
                            btns.nth(i).click(timeout=2500)
                            self.page.wait_for_timeout(500)
                            return
                except PWError:
                    continue

    def click(self, frame: Frame, lt_id: str) -> bool:
        """Real click first. If a chat bubble or sticky bar covers the target, dispatch it on the element."""
        loc = frame.locator(f'[data-lt="{lt_id}"]').first
        try:
            loc.scroll_into_view_if_needed(timeout=3000)
            loc.click(timeout=5000)
            return True
        except PWError as e:
            if not re.search(r"intercepts pointer|outside of the viewport|not stable|Timeout", str(e)):
                return False
        try:
            self.clear_overlays()
            loc.evaluate("e => e.click()", timeout=3000)
            return True
        except PWError:
            return False

    # ---------- stage 1 and 2: homepage, inventory ----------

    def ranked_links(self, scorer) -> list[tuple[int, str, str]]:
        best: dict[str, tuple[int, str, str]] = {}
        for l in self.ev(self.page, js.LINKS, []):
            s = scorer(l["url"], l["text"], self.page.url)
            key = l["url"].split("#")[0].rstrip("/")
            if s and s > best.get(key, (0,))[0]:
                best[key] = (s, l["url"], l["text"])
        return sorted(best.values(), key=lambda x: -x[0])

    def remember_zip(self) -> None:
        if not self.r.zip_code:
            body = self.ev(self.page, "() => document.body ? document.body.innerText : ''", "")
            self.r.zip_code = rules.find_zip(self.ev(self.page, js.STRUCTURED, ""), body)

    def inventory_candidates(self) -> list[str]:
        for _ in range(5):
            links = self.ranked_links(rules.score_inventory_link)
            if links and links[0][0] >= 5:
                break
            self.page.wait_for_timeout(1500)
        urls = [u for _, u, _ in links[:4]]
        if not links or links[0][0] < 5:
            urls = self.sitemap_candidates() + urls
        return list(dict.fromkeys(urls))[:5]

    def sitemap_candidates(self) -> list[str]:
        """Menus built only on hover hide their links; the dealer's own sitemap still lists them."""
        p = urlparse(self.page.url)
        queue, found, seen = [f"{p.scheme}://{p.netloc}/sitemap.xml"], [], 0
        while queue and seen < 4:
            seen += 1
            try:
                body = self.page.request.get(queue.pop(0), timeout=10000).text()
            except PWError:
                continue
            for loc in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", body)[:5000]:
                if loc.endswith(".xml"):
                    queue.append(loc)
                else:
                    found.append((rules.score_inventory_link(loc, "", self.page.url), loc))
        found = sorted((x for x in found if x[0] >= 5), key=lambda x: (-x[0], len(x[1])))
        if found:
            self.note("inventory link came from the site's sitemap")
        return [u for _, u in found[:3]]

    def vehicles_here(self, wait: float = 12) -> list[str]:
        """Vehicle links on the current list. Lists load late, so poll and scroll."""
        end = time.monotonic() + wait
        while True:
            urls = [u for _, u, _ in self.ranked_links(rules.score_vehicle_link)]
            if urls or time.monotonic() > end:
                return urls[:4]
            self.page.mouse.wheel(0, 900)
            self.page.wait_for_timeout(1500)

    def on_vehicle_page(self) -> bool:
        body = self.ev(self.page, "() => document.body ? document.body.innerText : ''", "")
        url = self.page.url
        if rules.VIN.search(url):
            return bool(re.search(r"\bvin\b", body, re.I))
        vins = {m.group(0).upper() for m in rules.VIN.finditer(body)}
        # A VIN that sits inside a clickable card belongs to a list, not to this page.
        in_cards = {m.group(0).upper() for c in self.ev(self.page, js.CLICKABLES, []) for m in rules.VIN.finditer(c["text"])}
        in_cards |= set(self.ev(self.page, js.CARD_VINS, []))
        own = vins - in_cards
        return bool(1 <= len(vins) <= 6 and own and re.search(r"\bvin\b", body, re.I)
                    and rules.score_inventory_link(url, "", self.home) < 9)

    def _progressed(self, before_url: str, before_vins: int) -> bool:
        """Did the last click take us somewhere: a vehicle page, a list with vehicles, or new VINs?"""
        if self.page.url != before_url and self.on_vehicle_page():
            return True
        if self.vehicles_here(wait=6):
            return True
        # A new page (say, one model's list) counts as progress even before any VIN shows.
        return self.page.url.split("#")[0] != before_url.split("#")[0] or len(self._vins_on_page()) > before_vins

    def _vins_on_page(self) -> list[str]:
        return list(dict.fromkeys(m.group(0) for l in self.lines() for m in rules.VIN.finditer(l)))

    def _after_click(self, before: str) -> bool:
        self.settle(4000)
        if not rules.same_site(self.page.url, self.home):
            self.page.goto(before, wait_until="domcontentloaded")
            self.settle()
            return False
        self.check_wall()
        return True

    def drill_down(self) -> bool:
        """Model overview pages and lists whose cards are not links: click through like a shopper.
        SmartPath, for example: models, then a list of cars, then the car."""
        model = re.compile(r"\b\d+ (new )?(vehicles?|cars?)?\s*(available|in stock)\b|\b(view|shop|see) (all )?(\d+ )?(inventory|vehicles|in stock)\b|\bview (new )?inventory\b", re.I)
        details = re.compile(r"^(view|see|vehicle|more|full) (vehicle )?details$|^view vehicle$|^details$", re.I)
        for depth in range(3):
            if self.on_vehicle_page():
                return True
            if self.vehicles_here(wait=3):
                return True
            # 1. A car on this page: a card with one VIN, clicked by its text so script-only cards work too.
            vins = self._vins_on_page()
            if 1 <= len(vins) and not (len(vins) <= 2 and self.on_vehicle_page()):
                for vin in vins[:3]:
                    before = self.page.url
                    try:
                        self.page.get_by_text(vin, exact=False).first.click(timeout=5000)
                    except PWError:
                        continue
                    if not self._after_click(before):
                        continue
                    if self.page.url != before and self.on_vehicle_page():
                        self.note(f"clicked the card for VIN {vin} to open its details page")
                        return True
                    if self.page.url != before:
                        self.page.goto(before, wait_until="domcontentloaded")
                        self.settle()
            # 2. A "N vehicles available" / "view details" control, then its surrounding card if that did nothing.
            found = self.ev(self.page, js.CLICKABLES, [])
            items = [c for c in found if (model.search(c["text"]) or details.search(c["text"])) and not rules.USED.search(c["text"])
                     and not re.match(r"(tel|sms|mailto):", c["href"])]
            moved = False
            for c in items[:3]:
                for target in (c["id"], c.get("card")):
                    if not target:
                        continue
                    before, n_vins = self.page.url, len(self._vins_on_page())
                    if not self.click(self.page.main_frame, target) or not self._after_click(before):
                        continue
                    if self._progressed(before, n_vins):
                        self.note(f'clicked "{c["text"][:50]}"' + (" (its card)" if target != c["id"] else "") + " to get from the overview to vehicles")
                        moved = True
                        break
                if moved:
                    break
            if not moved:
                return False
        return self.on_vehicle_page() or bool(self.vehicles_here(wait=3))

    def find_vehicles(self) -> list[str]:
        cands = self.inventory_candidates()
        if not cands:
            self.shot("homepage")
            raise Stop(FAILED, "no link to new-vehicle inventory found on the homepage or in the sitemap")
        for url in cands:
            self.stage(f"opening inventory: {url}")
            try:
                self.goto(url)
            except Stop as s:
                if s.status == BLOCKED or url == cands[-1]:
                    raise
                self.note(s.reason)
                continue
            self.remember_zip()
            vehicles = self.vehicles_here()
            if not vehicles and self.drill_down():
                vehicles = self.vehicles_here(wait=2) if not self.on_vehicle_page() else [self.page.url]
            if vehicles:
                self.r.inventory_url = url
                self.shot("inventory")
                return vehicles
            self.note(f"no individual vehicles found at {url}")
        self.shot("inventory")
        raise Stop(FAILED, "opened the inventory page but found no individual new vehicles on it")

    # ---------- stage 3: vehicle page and its form ----------

    def best_form(self) -> tuple[Frame, dict] | None:
        best, score = None, 0
        for f in self.frames():
            for form in self.ev(f, js.FORMS, []):
                s = rules.score_form(form)
                if s > score:
                    best, score = (f, form), s
        return best

    def wait_form(self, seconds: float) -> tuple[Frame, dict] | None:
        end = time.monotonic() + seconds
        while True:
            hit = self.best_form()
            if hit or time.monotonic() > end:
                return hit
            self.page.wait_for_timeout(700)

    def captcha(self) -> str:
        """Name of an unsolved challenge on screen, if any. Some pass by themselves; give them time."""
        names: list[str] = []
        for _ in range(4):
            names, solved = [], False
            for f in self.frames():
                c = self.ev(f, js.CAPTCHAS, {"challenges": [], "solved": False})
                names += c["challenges"]
                solved |= c["solved"]
            if not names or (solved and "reCAPTCHA image challenge" not in names):
                return ""
            self.page.wait_for_timeout(1500)
        return ", ".join(dict.fromkeys(names))

    def ctas(self) -> list[tuple[int, Frame, dict]]:
        out, seen = [], set()
        for f in self.frames():
            for c in self.ev(f, js.CLICKABLES, []):
                s = rules.score_cta(c["text"], c["href"]) - (30 if c["in_chrome"] else 0)
                if s > 0 and c["text"].lower() not in seen:
                    seen.add(c["text"].lower())
                    out.append((s, f, c))
        return sorted(out, key=lambda x: -x[0])[:6]

    def open_form(self, vehicle_url: str):
        """Yield inquiry forms reachable from this vehicle page, best first."""
        hit = self.wait_form(4)
        if hit:
            yield "form on the page", hit
        tried: set[str] = set()
        for _ in range(6):
            # Rescan each time: the page may have re-rendered since the last click.
            nxt = next((x for x in self.ctas() if x[2]["text"].lower() not in tried), None)
            if not nxt:
                return
            _, frame, c = nxt
            tried.add(c["text"].lower())
            self.stage(f'opening form: "{c["text"][:50]}"')
            before = self.page.url
            if not self.click(frame, c["id"]):
                continue
            hit = self.wait_form(9)
            if not rules.same_site(self.page.url, self.home):
                self.note(f'"{c["text"][:40]}" leads to another site, skipped')
                hit = None
            if hit:
                yield f'"{c["text"][:50]}"', hit
            if self.page.url.split("#")[0] != before.split("#")[0]:
                self.goto(vehicle_url)
            else:
                self.page.keyboard.press("Escape")
                self.page.wait_for_timeout(500)

    # ---------- stage 4: fill, submit, verify ----------

    def put(self, frame: Frame, f: dict, value: str) -> None:
        loc = frame.locator(f'[data-lt="{f["id"]}"]').first
        loc.scroll_into_view_if_needed(timeout=3000)
        loc.fill(value)
        loc.dispatch_event("change")

    def put_phone(self, frame: Frame, f: dict) -> None:
        """Masked phone boxes mangle pasted text, so check what stuck and retype if needed."""
        loc = frame.locator(f'[data-lt="{f["id"]}"]').first
        want = self.lead.phone_digits
        fallback = None
        # Same number, different spellings: some boxes only accept one format.
        for text in (self.lead.phone, want, f"({want[:3]}) {want[3:6]}-{want[6:]}", f"{want[:3]}.{want[3:6]}.{want[6:]}"):
            loc.click(timeout=3000, force=True)
            loc.fill("")
            loc.press_sequentially(text, delay=40)
            got = re.sub(r"\D", "", loc.input_value())
            if got[-10:] != want:
                continue
            loc.dispatch_event("change")
            loc.evaluate("e => e.blur()")
            self.page.wait_for_timeout(400)
            ok = loc.evaluate("e => !(e.willValidate && !e.checkValidity()) && e.getAttribute('aria-invalid') !== 'true'")
            if ok:
                if text != self.lead.phone:
                    self.note(f"phone box accepted the number as {text!r}")
                return
            fallback = fallback or text
        if fallback:
            loc.fill("")
            loc.press_sequentially(fallback, delay=40)
            loc.dispatch_event("change")
            self.note("phone box still reports the number as invalid in every format tried")
        else:
            self.note(f"phone box kept {loc.input_value()!r}")

    def choose(self, frame: Frame, f: dict, kind: str) -> None:
        opts = [o for o in f["options"] if o["value"] and not o["disabled"] and not re.match(r"^(-+|select|choose|please|any)\b", o["text"], re.I)]
        if not opts:
            return
        pick = next((o for o in opts if "mail" in o["text"].lower()), opts[0]) if kind == "contact_method" else opts[0]
        frame.locator(f'[data-lt="{f["id"]}"]').first.select_option(pick["value"], timeout=4000, force=True)

    def tick(self, frame: Frame, f: dict, why: str = "required") -> None:
        loc = frame.locator(f'[data-lt="{f["id"]}"]').first
        try:
            loc.check(timeout=2500)
        except PWError:  # the real box is hidden behind a styled label
            loc.evaluate("e => { if (!e.checked) e.click(); }")
        if f["type"] == "checkbox":
            what = "a privacy/terms/consent box" if why == "consent" else "a box the form requires"
            self.note(f'ticked {what}: "{f["label"][:110]}"')

    def fill(self, frame: Frame, form: dict, errors: bool = False) -> list[str]:
        """Fill what the form needs. Optional extras, marketing opt-ins included, are left alone.
        After a validation error, boxes the form did not mark as required are filled too."""
        filled, radios = [], set()
        boxes = [f for f in form["fields"] if f["visible"] and f["type"] == "checkbox"]
        consent = {boxes[i]["id"] for i in rules.consent_choice([b["label"] for b in boxes])}
        no_mode = any(rules.is_consent_no(b["label"]) for b in boxes)  # form offers "No, I do not want ..."
        for f in form["fields"]:
            if not f["visible"]:
                continue
            kind = rules.classify_field({**f, "id": f["dom_id"]})
            need = f["required"] or f["invalid"] or errors
            try:
                if kind in ("honeypot", "password", "sensitive", "friend"):
                    continue
                if kind in ("first", "last", "full", "email"):
                    value = {"first": self.lead.first, "last": self.lead.last, "email": self.lead.email,
                             "full": f"{self.lead.first} {self.lead.last}"}[kind]
                    self.put(frame, f, value)
                elif kind == "phone":
                    self.put_phone(frame, f)
                elif kind == "zip":
                    if not self.r.zip_code:
                        self.note("form has a ZIP box but the dealer's ZIP was not found on the site")
                        continue
                    self.put(frame, f, self.r.zip_code)
                elif kind == "message" and need and not f["value"]:
                    self.put(frame, f, self.lead.message)
                elif f["type"] == "select":
                    cur = next((o for o in f["options"] if o["value"] == f["value"]), None)
                    blank = not f["value"] or (cur and re.match(r"^(-+|select|choose|please)\b", cur["text"], re.I))
                    if not (need and blank):
                        continue
                    self.choose(frame, f, kind)
                elif kind == "date" and need and not f["value"]:
                    d = date.today() + timedelta(days=3 if date.today().weekday() != 3 else 4)  # avoid Sunday
                    self.put(frame, f, d.isoformat() if f["type"] == "date" else d.strftime("%m/%d/%Y"))
                elif f["type"] == "checkbox" and f["id"] in consent and not f["checked"]:
                    self.tick(frame, f, why="consent")
                elif f["type"] == "checkbox" and (f["required"] or f["invalid"]) and not f["checked"] and not no_mode:
                    self.tick(frame, f)
                elif f["type"] == "radio" and need:
                    group = [x for x in form["fields"] if x["type"] == "radio" and x["name"] == f["name"] and x["visible"]]
                    if f["name"] in radios or any(x["checked"] for x in group):
                        continue
                    radios.add(f["name"])
                    self.tick(frame, next((x for x in group if "mail" in (x["label"] + x["value"]).lower()), group[0]))
                else:
                    if kind in ("other", "time") and need and not f["value"]:
                        self.note(f'required field not recognised: "{(f["label"] or f["placeholder"] or f["name"])[:60]}"')
                    continue
                filled.append(kind)
            except PWError as e:
                self.note(f"could not fill {kind}: {str(e).splitlines()[0][:100]}")
        return filled

    def lead_request(self, since: int) -> tuple[str, bool]:
        """Network proof: a POST whose body carries the test lead. Returns (description, 2xx/3xx?)."""
        hit = ("", False)
        for req in self.requests[since:]:
            try:
                body = unquote_plus(req.post_data or "").replace("\\u0040", "@").replace("\\u002d", "-")
            except (PWError, UnicodeDecodeError):
                continue
            digits = re.sub(r"[^\d]", "", body)
            if self.lead.email not in body and self.lead.phone_digits not in digits:
                continue
            if not rules.same_site(req.url, self.home) and (
                    _CHAT_FRAME.search(urlparse(req.url).netloc) or re.search(r"analytics|collect|pixel|events?\b|track", req.url, re.I)):
                continue
            try:
                resp = req.response() if req.failure is None else None
            except PWError:
                resp = None
            code = resp.status if resp else 0
            hit = (f"{req.method} {req.url.split('?')[0]} -> {code or 'no response'}", 200 <= code < 400)
        return hit

    def watch(self, frame: Frame, form: dict, before: set[str], url: str, since: int, seconds: float = 25) -> dict:
        """Look for what changed after the click: receipt, challenge, errors or another step."""
        end = time.monotonic() + seconds
        errors_at = None
        while time.monotonic() < end:
            self.page.wait_for_timeout(1000)
            new = sorted(self.lines() - before, key=len)
            if self.last_alert:
                new.insert(0, self.last_alert)
            sent, ok = self.lead_request(since)
            moved = rules.is_thank_you_url(url, self.page.url)
            receipt = rules.find_confirmation(new)
            live = None if frame.is_detached() else next(
                (x for x in self.ev(frame, js.FORMS, []) if x["id"] == form["id"] and any(b["visible"] for b in x["buttons"])), None)
            # A receipt must be new text AND tied to this submission: a thank-you page,
            # the form having gone away, or the lead visibly accepted by the server.
            if receipt and (moved or ok or (live is None and sent)):
                return {"kind": "receipt", "text": receipt}
            # Some platforms send the form in a way the request log cannot read. Then a clear receipt
            # that replaced the form still counts, and the result says the request was not seen.
            if receipt and live is None and not sent and rules.strong_receipt(receipt):
                self.note("receipt shown and the form went away, but the request carrying the lead was not visible in the network log")
                return {"kind": "receipt", "text": receipt}
            names = [c for f in self.frames() for c in self.ev(f, js.CAPTCHAS, {"challenges": []})["challenges"]]
            if "reCAPTCHA image challenge" in names or ("hCaptcha" in names and not sent):
                return {"kind": "captcha", "text": ", ".join(dict.fromkeys(names))}
            errs = rules.find_errors(new)
            if live and not errs and not sent:
                errs = [f'invalid: {(f["label"] or f["placeholder"] or f["name"])[:60]}' for f in live["fields"] if f["visible"] and f["invalid"]]
            if errs:
                errors_at = errors_at or time.monotonic()
                if time.monotonic() - errors_at > 3:  # give a slow receipt the chance to win
                    return {"kind": "errors", "text": " | ".join(errs), "form": live}
            elif not sent:
                # A later step may show only one box, so follow the same form rather than re-scoring it.
                nxt = (frame, live) if live else self.best_form()
                if nxt and {f["id"] for f in nxt[1]["fields"] if f["visible"]} - {f["id"] for f in form["fields"] if f["visible"]}:
                    return {"kind": "step", "next": nxt}
        return {"kind": "nothing", "text": ""}

    def submit(self, how: str, frame: Frame, form: dict) -> None:
        self.r.form = how
        retried = captcha_retry = False
        for step in range(5):
            self.stage("filling form" if not step else f"filling form again (round {step + 1})")
            filled = self.fill(frame, form, errors=retried)
            self.log(f"    filled: {', '.join(filled) or 'nothing new'}")
            self.page.wait_for_timeout(600)
            self.shot("filled")
            block = self.captcha()
            if block:
                self.captcha_seen = block
                self.note(f"{how}: form is guarded by {block}; not attempting it")
                return
            fresh = next((x for x in self.ev(frame, js.FORMS, []) if x["id"] == form["id"]), form)
            btn = rules.pick_submit(fresh["buttons"])
            if not btn:
                self.note(f"{how}: no submit button found")
                return
            if self.dry_run:
                raise Stop(DRY_RUN, f'form filled, would submit with "{btn["text"][:40]}" (dry run never counts as a success)')
            before, url, since = self.lines(), self.page.url, len(self.requests)
            self.last_alert = ""
            self.stage(f'submitting with "{btn["text"][:40]}"')
            if not self.click(frame, btn["id"]):
                self.note(f'{how}: submit button "{btn["text"][:40]}" could not be clicked')
                return
            got = self.watch(frame, fresh, before, url, since)
            self.shot("after-submit")
            sent, ok = self.lead_request(since)
            self.submitted |= bool(sent)
            self.r.lead_request = sent or self.r.lead_request
            if captcha_retry and got["kind"] != "receipt":
                raise Stop(BLOCKED, "the site's reCAPTCHA rejected the submission, and the retry did not get through either")
            if got["kind"] == "receipt":
                self.r.confirmation_text = got["text"][:300]
                raise Stop(CONFIRMED, "the site displayed a receipt after the inquiry was sent")
            if got["kind"] == "captcha":
                raise Stop(BLOCKED, f"challenge appeared on submit: {got['text']}")
            if got["kind"] == "errors" and rules.is_captcha_error(got["text"]):
                if captcha_retry:
                    raise Stop(BLOCKED, f"the site's reCAPTCHA rejected the submission twice (site said: {got['text'][:160]})")
                self.note(f"site rejected the submission over reCAPTCHA ({got['text'][:120]}); waiting and trying once more")
                captcha_retry = True
                self.page.wait_for_timeout(6000)
                form = got.get("form") or form
                continue
            if got["kind"] == "errors":
                if retried or not got.get("form"):
                    raise Stop(REJECTED, f"site did not accept the inquiry: {got['text'][:300]}")
                self.note(f"form reported: {got['text'][:200]}")
                retried, form = True, got["form"]
                continue
            if got["kind"] == "step":
                frame, form = got["next"]
                continue
            if got["kind"] == "nothing" and not sent and not retried:
                live = None if frame.is_detached() else next((x for x in self.ev(frame, js.FORMS, []) if x["id"] == fresh["id"]), None)
                if live:
                    self.note("no response and no request carrying the lead after submit; filling every field and trying once more")
                    retried, form = True, live
                    continue
            if sent and not ok:
                raise Stop(REJECTED, f"server did not accept the inquiry ({sent})")
            # Whether or not we saw the request, do not risk a second copy of the lead.
            self.submitted = True
            if not sent:
                own = [f"{r.method} {urlparse(r.url).path[:60]}" for r in self.requests[since:] if rules.same_site(r.url, self.home)]
                other = sorted({urlparse(r.url).hostname or "" for r in self.requests[since:] if not rules.same_site(r.url, self.home)})
                self.note("requests to the dealer's site after the click: " + (", ".join(dict.fromkeys(own[:8])) or "none"))
                self.note(f"requests to {len(other)} other hosts after the click: " + ", ".join(other[:12]))
            raise Stop(UNCONFIRMED, "submitted, but the site showed no receipt" + ("" if sent else " and no request carrying the lead was seen"))
        raise Stop(FAILED, "form had more steps than expected")

    # ---------- whole run ----------

    def _run(self) -> None:
        self.stage("opening homepage")
        self.goto(self.home)
        if not rules.same_site(self.page.url, self.home):
            self.shot("homepage")
            raise Stop(FAILED, f"homepage redirected to another site ({urlparse(self.page.url).hostname}); "
                               "the address may be wrong or the domain parked")
        self.home = self.page.url  # follow redirects such as dealer.com -> www.dealer.com
        self.remember_zip()
        self.shot("homepage")
        vehicles = self.find_vehicles()
        for url in vehicles[:3]:
            self.stage(f"opening vehicle: {url}")
            if self.page.url != url:
                self.goto(url)
            self.remember_zip()
            title = self.ev(self.page, "() => { const h = [...document.querySelectorAll('h1')].find(x => /20\\d\\d/.test(x.innerText)); return (h ? h.innerText : document.title).replace(/\\s+/g, ' ').trim() }", "")
            if rules.USED.search(title.split("|")[0]):
                self.note(f"skipped a used vehicle: {title[:80]}")
                continue
            self.r.vehicle_url, self.r.vehicle = self.page.url, title[:140]
            self.shot("vehicle")
            for how, (frame, form) in self.open_form(url):
                self.submit(how, frame, form)  # returns only if this form was not sent
            self.note("no usable form on this vehicle page, trying another vehicle")
        if self.captcha_seen:
            raise Stop(BLOCKED, f"every inquiry form found is guarded by {self.captcha_seen}")
        raise Stop(FAILED, "no inquiry form could be opened from the vehicle pages tried")

    def run(self) -> Result:
        try:
            self._run()
        except Stop as s:
            self.r.status, self.r.reason = s.status, s.reason
        except PWError as e:
            self.r.status = UNCONFIRMED if self.submitted else FAILED
            self.r.reason = f"browser error: {str(e).splitlines()[0][:200]}"
        self.r.seconds = round(time.monotonic() - self.t0, 1)
        return self.r
