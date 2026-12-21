# Dealer lead tester

Give it a dealership homepage. It finds the new-vehicle inventory, opens a vehicle, submits one test inquiry from that page, and reports whether the site confirmed receipt.

It is a Python command-line tool built on Playwright. It makes **no LLM calls**: every decision is a text or URL rule in [`leadtester/rules.py`](leadtester/rules.py). No dealer, inventory or vehicle URL is hard-coded.

## Run it

Needs Python 3.10+ and, ideally, Google Chrome.

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium          # used if Chrome is not installed

python -m leadtester                                            # asks you to paste URLs
python -m leadtester https://www.some-dealer.com                # one site
python -m leadtester https://dealer-one.com https://dealer-two.com
python -m leadtester --file sites.txt                           # one homepage per line
```

A browser window opens and needs no input. **Every run sends a real inquiry** unless you add `--dry-run`, which fills the form and stops. Run it from a normal home or office connection. `--headless` works, but more sites block it.

Screenshots, `results.json` and `summary.csv` are saved in `runs/<time>/`.

## What the results mean

| Status | Meaning | Counts as success |
|---|---|---|
| `CONFIRMED` | Submitted, and the site displayed a receipt | Yes |
| `UNCONFIRMED` | Submit was clicked, but the site never showed a receipt | No |
| `BLOCKED` | CAPTCHA challenge, bot wall or access denied | No |
| `REJECTED` | The site or its server refused the inquiry | No |
| `FAILED` | Never got as far as submitting; the reason says where it stopped | No |
| `DRY_RUN` | Filled only | No |

### How a confirmation is checked

A "thank you" somewhere on the page is not enough, because chat widgets say it too. `CONFIRMED` needs both:

1. **New receipt text**: wording such as "we have received your request" that was not on the page before the click.
2. **A link to this submission**: the server accepted a request containing the test lead, or the site moved to a thank-you page, or the form went away after the lead was sent.

Some platforms, Dealer.com among them, send the form in a way the request log cannot read. There, a clear receipt that replaces the form ("we have received your request", "thank you for your inquiry") still counts. The results then add a note saying the request itself was not seen.

The exact wording, the request and its HTTP status, and before/after screenshots are saved for each run.

## How it works

1. **Homepage:** reads every link, including those in closed menus, and scores them. Used, specials, service and finance links are excluded. If nothing fits, it reads the site's own sitemap.
2. **Inventory:** waits for the list to load, then picks links that point to one new vehicle, usually by the VIN in the link. If the page only lists models, it clicks through to the cars.
3. **Vehicle page:** uses a form already on the page, or opens one, trying "Check Availability" first. Finance, trade-in, service and newsletter forms are ignored. Iframes, popups and web components are covered.
4. **Submit:** fills the test details, submits, and watches for a receipt, an error, a challenge or another step.

### Deliberate limits

- **CAPTCHAs and bot walls are reported, not bypassed.** There are no solving services and no disguised browser.
- **One lead per site.** Once a request carrying the lead has gone out, no second form is sent. A form is filled again and resent only if the site reports a validation error, or if clicking submit sent no request carrying the lead at all.
- **Privacy, terms and consent boxes are ticked**, required or not, and each tick is noted in the results. Where a form offers an explicit "No, I do not want SMS" answer, that answer is chosen instead of a marketing "Yes". Newsletter boxes are left alone.
- **The dealer's ZIP is entered whenever the form has a ZIP box.** It is read from the dealer's own address.
- **Location and notification prompts are answered "Block".** The inquiry does not need them.

### What could be added

Proxies, a disguised browser or a paid CAPTCHA-solving service would get the tool past more bot protection. They were left out on purpose for this assessment: they work by getting around protections dealers chose to put in place. A blocked site is reported as `BLOCKED`, not counted as a success.

## Tests

```bash
python -m pytest
```

The tests cover the rules and run the whole tool against small local dealer sites: a popup form behind a cookie banner, an iframe form, a two-step form, a masked phone box, a CAPTCHA, a server error, a form that gives no receipt, a lead widget whose button sits outside the form, an SMS Yes/No consent group, vehicle cards that are not links, and a parked domain. These are local simulations, not live results.

## Live results

All runs were on a home connection with a visible Chrome window, using the test details from the brief.

**Run 1, 16 Dec 2026:** valleyhonda.com was `CONFIRMED` ("Thank You For Your Inquiry"), but only through the general "Contact Us" form. See blocker 1.

**Run 2, 17 Dec 2026, 11 sites:**

| Dealership | Website builder | Status | What happened |
|---|---|---|---|
| valleyhonda.com | Dealer Inspire | `CONFIRMED` | "Thank You For Your Interest" from the vehicle's own "Check Availability" form, after the blocker 1 fix |
| schaumburghondaautos.com | DealerOn | `CONFIRMED` | "Thank you for your entry!" from "Confirm Availability" |
| fairoaksford.com | Dealer Inspire | `CONFIRMED` | "Thank You For Your Interest" from "Check Availability" |
| diepholzauto.com | Dealer.com + Fullpath widget | `FAILED` | Form filled, submit button not found. Blocker 2, fixed since |
| chicagotoyota.com | Dealer.com | `UNCONFIRMED` | Vehicle page has no inquiry button, so the tool used the site's Contact Us form. An SMS Yes/No choice was left empty and nothing was sent. Blocker 3, fixed since |
| mbofnaperville.com | Dealer.com (AutoNation) | `UNCONFIRMED` | "Unlock Price" form submitted, no request carrying the lead seen and no receipt. Blocker 4, cause not yet confirmed |
| toyotaofnaperville.com | Dealer Alchemist + Toyota SmartPath | `FAILED` | Vehicle cards on SmartPath are not links. Blocker 5, fixed since |
| arlingtonheightsford.com | – | `FAILED` | Wrong address: the domain is parked and for sale. The tool now reports this plainly |
| advantagechevrolet.com | – | `BLOCKED` | HTTP 403. The address was a guess and may not be the dealer's |
| laurelbmwofwestmont.com | – | `FAILED` | Connection timed out; the address was a guess |
| vwdowntownchicago.com | – | `FAILED` | Connection timed out; the address was a guess |

On the seven dealer sites with correct addresses, 3 were confirmed. The fixes for blockers 2, 3 and 5 pass local tests that reproduce each failure, but have not been re-run live yet.

**Run 3, 20 Dec 2026, 10 sites** (after the fixes for blockers 2, 3 and 5):

| Dealership | Website builder | Status | What happened |
|---|---|---|---|
| schaumburghondaautos.com | DealerOn | `CONFIRMED` | "Thank you for your entry!" |
| beachford.com | DealerOn | `CONFIRMED` | "Thank You!" |
| futurefordofsacramento.com | Dealer eProcess | `CONFIRMED` | "Thank You for Contacting Us!" |
| fairoaksford.com | Dealer Inspire | `REJECTED` | "There is an error with the reCAPTCHA. Please try again." It was confirmed in run 2. Blocker 8 |
| fairwayfordplacentia.com | Dealer Inspire | `REJECTED` | Same reCAPTCHA message. Blocker 8 |
| chicagotoyota.com | Dealer.com | `UNCONFIRMED` | "No SMS" box now ticked and the form submitted, but no request carrying the lead was recognised. Blocker 9 |
| diepholzautocharleston.com | Dealer.com | `UNCONFIRMED` | Same as above. Blocker 9 |
| mbofnaperville.com | Dealer.com (AutoNation) | `UNCONFIRMED` | Same as above. Blocker 9 |
| diepholzauto.com | Dealer.com + Fullpath widget | `REJECTED` | The button was found this time, but the widget marked the phone number invalid. Blocker 10 |
| toyotaofnaperville.com | Toyota SmartPath | `FAILED` | Still stuck on the model overview. Blocker 7 |

The fixes for blockers 7 to 10 pass local tests that reproduce each failure, but have not been re-run live yet.

## Blockers and what I did about them

**1. Filled forms with no submit button (Valley Honda, run 1).** The tool filled four forms but reported "no submit button found" for each.
- *Cause:* the visible button sits in the popup's footer, outside the form, and the tool searched too small an area around the form.
- *Next step:* search outward to the edge of the popup. Dry runs now check for the button too.
- *Check:* a local copy of the layout failed before the fix and passed after it. In run 2, the vehicle's own "Check Availability" form was confirmed live.

**2. Submit button in a lead widget's footer (Diepholz).** I opened the page in a separate browser without submitting. "Check Availability" opens a chat-style panel in an iframe, and its button sits in the panel footer, outside the form and outside any popup.
- *Next step:* keep searching upward for the button, but stop at any block that holds another form, so a neighbouring form's button is never used.
- *Check:* a local copy of the widget is now confirmed, with the lead stored once.

**3. SMS consent choice (Chicago Northside Toyota).** The vehicle page has only "Text Us" and payment links. The contact form has three SMS boxes (Yes marketing, Yes informational, No) that are not marked required, and the form sends nothing until one is ticked.
- *Next step:* tick privacy/terms/consent boxes, choosing an explicit "No" where one is offered. If a click sends nothing at all, fill every field and try once more.
- *Check:* a local form that ignores submits with no box ticked now confirms, storing only the "No" box.

**4. Submit with no request seen (Mercedes-Benz of Naperville).** The Unlock Price form has invisible reCAPTCHA. After the click, no request carrying the lead appeared and no receipt showed, so the run is reported as `UNCONFIRMED`.
- *Next step:* the run now retries once when nothing went out, and lists the sites contacted after the click, so the next live run shows whether the form or reCAPTCHA stopped it.
- *Not yet known:* whether the next live run gets through.

**5. Vehicle cards that are not links (Toyota SmartPath).** The tool reached the model list but saw no vehicle links. I opened it myself: each card is clickable, shows the VIN, and leads to a page whose address carries the VIN. A list showing one card was also being mistaken for a vehicle page.
- *Next step:* click a card that shows exactly one VIN, preferring cars not marked "Sale Pending". A VIN inside a clickable card no longer counts as the page's own.
- *Check:* local copies of both cases pass.

**6. Wrong addresses.** Four of the eleven addresses were guesses, and the tool reported them as failures. It now also says when a homepage redirects to another site, such as a parked domain.

**7. Toyota SmartPath, second attempt (run 3).** The run 2 fix was not enough. The log showed the tool clicking "27 Vehicles available" without leaving the model overview. The page is models, then a list of cars, then the car. Only the card around "27 Vehicles available" reacts to clicks, and the car cards respond to script with no link.
- *Next step:* if clicking the text does nothing, click its card instead. On a list, click the text of a VIN, because the click reaches the card whatever way the card is built. Up to three levels of this are allowed. VINs inside clickable cards are not read as the page's own VIN, so a list is no longer mistaken for a vehicle page.
- *Check:* a local copy with all three behaviours now reaches the car's page and is confirmed. The earlier "models, list, View Details" test still passes.

**8. reCAPTCHA score rejections (Dealer Inspire, run 3).** Fair Oaks Ford was confirmed in run 2 but rejected in run 3 with "There is an error with the reCAPTCHA". The invisible reCAPTCHA scores each visit, and this submission scored too low.
- *Next step:* since the site says "please try again", the tool waits and tries once more. If the second attempt is also rejected, the result is `BLOCKED` with the site's message, not `REJECTED`, because a bot check stopped it. The tool does not try to raise its score by imitating a person.
- *Check:* a local form that always gives this message gets exactly two attempts, stores no lead and ends `BLOCKED`.

**9. Dealer.com submissions not recognised (run 3).** On three Dealer.com sites the form was submitted, but no request carrying the lead was recognised. The tool insisted on seeing that request before trusting a receipt. Its list of requests also stopped at eight hosts, so the dealer's own address may have been cut off.
- *Next step:* a clear receipt that replaces the form now counts on its own, with a note in the results. The tool also reads requests to the dealer's own site that it used to skip, decodes escaped characters, and lists the dealer's own requests first.
- *Check:* a local site that sends its form in a way the request log cannot read is now confirmed, with the note. The test where a chat window says "thank you" while the form stays in place still ends `UNCONFIRMED`.
- *Not yet known:* whether these Dealer.com sites show a receipt at all. The next live run will show it.

**10. Phone format (Diepholz, run 3).** The widget marked "847-654-3210" invalid, both times.
- *Next step:* after typing, the tool checks whether the box accepts the number. If it doesn't, it tries 8476543210, (847) 654-3210 and 847.654.3210, keeps the first one the box accepts, and notes it.
- *Check:* a local box that accepts digits only now gets 8476543210 and is confirmed. If the widget rejects every format, the run will still end `REJECTED`, with a note saying so.

## Problems found while building

**The consent box nobody marked as required.** I opened a real vehicle inquiry form (Valley Honda, not submitted) and found a consent checkbox whose asterisk sits outside its label.
- *Risk:* a tool that fills only fields marked as required would be refused.
- *Change:* the tool checks the surrounding group for a required marker. If the site still reports an error, it fills what was missed and resubmits once.
- *Check:* a local site refuses the first attempt the same way. The test passes only if exactly one lead is stored, with consent ticked.

**Inventory that isn't a list of cars.** Toyota of Naperville's "New Cars" link leads to a different subdomain that shows models, not vehicles.
- *Change:* subdomains of the dealer count as the same site, and the tool clicks through from models to vehicles.
- *Check:* covered by a local site with the same structure. That live site has not been run yet.

**Two-step forms.** The first version stopped after step one, because a step showing only a phone box no longer looked like an inquiry form.
- *Change:* the tool now stays with the form it started.
- *Check:* the two-step test failed before the change and passes after it.
