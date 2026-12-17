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
2. **A link to this submission**: the server accepted a request containing the test lead, or the site moved to a thank-you page, or the lead was sent and the form went away.

The exact wording, the request and its HTTP status, and before/after screenshots are saved for each run.

## How it works

1. **Homepage:** reads every link, including those in closed menus, and scores them. Used, specials, service and finance links are excluded. If nothing fits, it reads the site's own sitemap.
2. **Inventory:** waits for the list to load, then picks links that point to one new vehicle, usually by the VIN in the link. If the page only lists models, it clicks through to the cars.
3. **Vehicle page:** uses a form already on the page, or opens one, trying "Check Availability" first. Finance, trade-in, service and newsletter forms are ignored. Iframes, popups and web components are covered.
4. **Submit:** fills the test details, submits, and watches for a receipt, an error, a challenge or another step.

### Deliberate limits

- **CAPTCHAs and bot walls are reported, not bypassed.** There are no solving services and no disguised browser.
- **One lead per site.** Once a lead may have gone out, no second form is sent. The only resend is after the site itself reports a validation error.
- **Marketing consent is ticked only if the form requires it**, and each tick is noted in the results.
- **The dealer's ZIP is entered whenever the form has a ZIP box.** It is read from the dealer's own address.
- **Location and notification prompts are answered "Block".** The inquiry does not need them.

## Tests

```bash
python -m pytest
```

The tests cover the rules and run the whole tool against small local dealer sites: a popup form behind a cookie banner, an iframe form, a two-step form, a masked phone box, a CAPTCHA, a server error, and a form that gives no receipt. These are local simulations, not live results.

## Live results

| Dealership | Status | What the site said |
|---|---|---|
| valleyhonda.com | `CONFIRMED` (16 Dec 2026) | "Thank You For Your Inquiry" |

More sites to come.

## Live blocker: filled forms with no submit button

On the first live run at Valley Honda, the tool filled four forms, including "Check Availability", but reported "no submit button found" for each.

- **Cause:** On the real page, the visible button sits outside the form, in the popup's footer. The tool was searching too small an area around the form.
- **During that run:** it moved on to the next form, "Contact Us", which the site confirmed. That is a general form rather than the vehicle's own.
- **Fix:** the tool now searches outward to the edge of the popup. Dry runs also check for the submit button, which they previously skipped.
- **Check:** a local site with the same layout failed with the same message before the fix and passes after it. A live re-run of "Check Availability" is still to come.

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
