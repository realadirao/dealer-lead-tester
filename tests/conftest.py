"""Miniature dealer sites, one per awkward behaviour seen on (or expected from) real ones."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

V = "2hgfe2f80vh511863"
FOOT = "<footer>Example Motors, 4173 Main Street, Aurora, IL 60504 <form><input type=email placeholder='Email for newsletter'><button>Subscribe</button></form></footer>"
NAV = "<nav><a href='/used-vehicles/'>Used Vehicles</a> <a href='/new-car-specials/'>New Specials</a> <a href='{inv}'>New Vehicles</a> <a href='/service/'>Service</a></nav>"
BANNER = """<div id='cookie-banner' style='position:fixed;bottom:0;left:0;right:0;height:380px;background:#ccc;z-index:99'>We use cookies
<button onclick="this.parentNode.remove()">Allow all cookies</button><button onclick="this.parentNode.remove();document.title+=' declined'">Deny targeting cookies</button></div>"""
NAMES = "<label>First Name*<input name=input_1></label><label>Last Name*<input name=input_2></label><label>Email*<input name=input_3 type=email></label><label>Phone*<input name=input_4></label>"
HONEY = "<div style='position:absolute;left:-9999px'><label>Phone<input name=input_99></label>This field is for validation purposes and should be left unchanged.</div>"
CARS = f"""<div id=list>Loading</div><script>setTimeout(()=>{{list.innerHTML="<a href='/inventory/used-2022-honda-civic-2hgfe2f80nh511111/'>Used 2022 Honda Civic</a><a href='/inventory/new-2027-honda-civic-{V}/'>New 2027 Honda Civic</a>"}},1200)</script>"""
H1 = f"<h1>New 2027 Honda Civic Sport</h1><p>VIN: {V.upper()}</p>"
POST = """function post(f){return fetch('/lead',{method:'POST',body:new URLSearchParams(new FormData(f))}).then(r=>r.json())}"""


def modal(form_inner, on_submit, extra=""):
    return f"""{H1}<a href='tel:5551212'>Call Us</a><button>Value Your Trade</button>
<a href='#' onclick="m.style.display='block';return false">Check Availability</a>
<div id=m class=modal role=dialog style='display:none;position:fixed;top:40px;left:200px;width:600px;background:#fff;z-index:50'><h2>Check Availability</h2>
<form id=f novalidate>{form_inner}<button type=submit>Check Availability</button></form><div id=msg></div></div>{extra}
<script>{POST};f.onsubmit=async e=>{{e.preventDefault();{on_submit}}}</script>"""


OK = "let r=await post(f);if(r.ok){f.remove();msg.textContent='Thank you! We have received your request.'}else msg.textContent=r.error"


def pages(kind):
    home = NAV.format(inv="/new-vehicles/") + "<h1>Example Motors</h1>" + FOOT
    out = {"/": home, "/new-vehicles/": CARS + FOOT}
    vdp = f"/inventory/new-2027-honda-civic-{V}/"
    if kind == "modal_consent":  # cookie wall, chat bubble, consent box that is required but not marked as such
        out["/"] = BANNER + home
        out["/new-vehicles/"] = BANNER + CARS
        out[vdp] = BANNER + modal(NAMES + HONEY + """<label>Preferred Method of Contact*<select name=pref><option value=''>Select</option><option>Phone</option><option>Email</option></select></label>
          <label>Zip Code<input name=zip></label><label><input type=checkbox name=consent value=1> I agree to be contacted</label>""", OK)
    elif kind == "iframe_redirect":  # no VIN in the link, form inside an iframe, separate thank-you page
        out["/new-vehicles/"] = "<a href='/new/Honda/2027-Honda-Civic-aurora-il-8f1c0c0b0a0e0a6b7c.htm'>2027 Honda Civic</a>"
        out["/new/Honda/2027-Honda-Civic-aurora-il-8f1c0c0b0a0e0a6b7c.htm"] = H1 + "<iframe src='/leadform' width=500 height=500></iframe>"
        out["/leadform"] = "<h3>Request More Info</h3><form method=post action=/lead-redirect><input name=contact.firstName placeholder='First Name' required><input name=contact.lastName placeholder='Last Name' required><input name=contact.email type=email placeholder=Email required><input name=contact.postalCode placeholder='ZIP Code' required><button>Send</button></form>"
        out["/thanks"] = "<h2>Thanks for contacting us!</h2>"
    elif kind == "overview_steps":  # model overview first, cards are not links, two-step form
        out["/new-vehicles/"] = "<h1>Available New Models</h1><div role=button onclick=\"location='/list'\">46 Vehicles available</div>"
        out["/list"] = f"<h1>RAV4</h1><button onclick=\"location='{vdp}'\">View Details</button>"
        out[vdp] = modal("<div id=s1><label>First Name*<input name=input_1></label><label>Last Name*<input name=input_2></label><label>Email*<input name=input_3></label></div><div id=s2 style='display:none'><label>Phone*<input name=input_4></label></div>",
                         "if(s2.style.display=='none'){s1.style.display='none';s2.style.display='block';return}" + OK)
    elif kind == "shadow_mask":  # web component with a phone mask
        out[vdp] = H1 + """<lead-form></lead-form><script>customElements.define('lead-form',class extends HTMLElement{connectedCallback(){const s=this.attachShadow({mode:'open'});
          s.innerHTML=`<h3>Get E-Price</h3><form><input name=fullName placeholder="Your Name"><input name=email placeholder=Email><input name=phone placeholder=Phone maxlength=14><button>Get E-Price</button></form>`;
          const f=s.querySelector('form'),p=s.querySelector('[name=phone]');p.oninput=()=>{const d=p.value.replace(/\\D/g,'').slice(0,10);p.value=d.length>6?`(${d.slice(0,3)}) ${d.slice(3,6)}-${d.slice(6)}`:d};
          f.onsubmit=async e=>{e.preventDefault();await fetch('/lead',{method:'POST',body:new URLSearchParams(new FormData(f))});s.innerHTML='<p>Your request has been sent.</p>'}}})</script>"""
    elif kind == "button_outside":  # Valley Honda layout: own submit hidden, real button outside the <form>; page asks for location
        out[vdp] = H1 + f"""<a href='#' onclick="m.style.display='block';return false">Schedule an Appointment</a>
<div id=m role=dialog style='display:none'><h2>Schedule an Appointment</h2><div class=modal__content><div class=modal__form>
<form id=f novalidate>{NAMES}<label>Zip Code<input name=zip></label><button type=submit style='display:none'>Submit</button></form></div></div>
<div class=foot><button type=button onclick='f.requestSubmit()'>Schedule</button></div><button type=button>close</button><div id=msg></div></div>
<script>{POST};f.onsubmit=async e=>{{e.preventDefault();{OK}}};navigator.geolocation.getCurrentPosition(()=>{{document.title='geo allowed'}},e=>{{document.title='geo denied '+e.code}})</script>"""
    elif kind == "panel_footer":  # chat-style lead widget in an iframe: submit sits in the panel footer, outside the form
        out[vdp] = H1 + "<a href='#' onclick=\"w.style.display='block';return false\">Check Availability</a><iframe id=w src='/widget' style='display:none' width=420 height=640></iframe>"
        out["/widget"] = """<div class=panel><header>Check Availability</header><main><form id=f onsubmit='return false'>
<label>First name*<input name=first></label><label>Last name*<input name=last></label><label>Phone<input name=phone></label>
<label><input type=checkbox name=sms value=1> I agree to receive promotional text messages. View our Privacy Policy and Terms &amp; Conditions.</label>
<label>Email<input name=email></label></form></main>
<footer><button type=button onclick="send()">Check Availability</button></footer><div id=msg></div></div>
<script>async function send(){const r=await fetch('/lead',{method:'POST',body:new URLSearchParams(new FormData(f))});f.remove();msg.textContent='Thank you! Your request has been sent.'}</script>"""
    elif kind == "sms_choice":  # one of three SMS boxes must be ticked; nothing happens otherwise (no error shown)
        out[vdp] = H1 + "<a href='/contact.htm'>Contact Us</a>"
        out["/contact.htm"] = f"""<h3>How can we help?</h3><form id=f>{NAMES}
<label><input type=checkbox name=sms_mkt value=1> Yes, I agree to receive marketing and promotional SMS messages.</label>
<label><input type=checkbox name=sms_info value=1> Yes, I agree to receive informational SMS messages. Please review our Privacy Policy and Terms of Service.</label>
<label><input type=checkbox name=sms_no value=1> No, I do not want to receive SMS notifications.</label>
<button type=submit>Send Message</button></form><div id=msg></div>
<script>{POST};f.onsubmit=async e=>{{e.preventDefault();if(!f.querySelector('[type=checkbox]:checked'))return;{OK}}}</script>"""
    elif kind == "vin_cards":  # list whose cards are not links; detail page has the VIN in the query string
        out["/new-vehicles/"] = "<h1>Available New Models</h1><a role=link onclick=\"location='/search'\">23 Vehicles available</a>"
        out["/search"] = "<h4>23 Vehicles</h4><a class=card onclick=\"location='/details?vin=7MUCAABG6VV223602&type=new'\">Total SRP $31,569 2027 Corolla Cross LE VIN 7MUCAABG6VV223602</a>"
        out["/details"] = modal(NAMES, OK).replace(H1, "<h1>2027 Corolla Cross LE</h1><p>VIN 7MUCAABG6VV223602</p>")
    elif kind == "parked":
        out["/"] = "<script>if(location.hostname=='127.0.0.1')location.href=location.href.replace('127.0.0.1','localhost')</script>"
    elif kind == "smartpath":  # models -> cars -> car; inner count link does nothing, only the card reacts; car cards are script-only
        out["/new-vehicles/"] = """<h1>Available New Models</h1>
<div class=model style='cursor:pointer' onclick="location='/search?series=corolla'"><h3>Corolla</h3>
<a href='javascript:void(0)' onclick='event.stopPropagation()'>27 Vehicles available</a></div>"""
        out["/search"] = """<h4>27 Vehicles at Example Toyota</h4><div id=cards></div><script>setTimeout(()=>{
for (const v of ['JTDBCMFE1VJ000001','JTDBCMFE3VJ000002']) {const d=document.createElement('div');d.className='card';d.style.cursor='pointer';
d.innerHTML='<p>2027 Corolla LE</p><p>VIN '+v+'</p><p>Details &amp; Payments</p>';d.addEventListener('click',()=>location='/details?vin='+v+'&type=new');cards.append(d)}},1500)</script>"""
        out["/details"] = modal(NAMES, OK).replace(H1, "<h1>2027 Corolla LE</h1><p>VIN JTDBCMFE1VJ000001</p>")
    elif kind == "hidden_post":  # sends the lead in a form the request log cannot read, then shows a receipt
        out[vdp] = modal(NAMES, "await fetch('/lead-b64',{method:'POST',body:btoa(JSON.stringify(Object.fromEntries(new FormData(f))))});f.remove();msg.textContent='Thank you for your inquiry! We have received your request.'")
    elif kind == "phone_pattern":  # phone box accepts digits only
        out[vdp] = modal(NAMES.replace("<input name=input_4>", "<input name=input_4 pattern='[0-9]{10}' required>"),
                         "if(!f.checkValidity()){msg.textContent='Please enter a valid phone';return}" + OK)
    elif kind == "recaptcha_reject":
        out[vdp] = modal(NAMES, "let r=await fetch('/captcha-fail',{method:'POST',body:new URLSearchParams(new FormData(f))});msg.textContent='There is an error with the reCAPTCHA. Please try again.'")
    elif kind == "silent":  # accepts the lead, says nothing, and a chat bubble says thanks
        out[vdp] = modal(NAMES, "await post(f);setTimeout(()=>{bubble.textContent='Thanks for visiting! How can we help?'},500)", "<div id=bubble></div>")
    elif kind == "chat_thanks":  # nothing is sent; unrelated 'thank you' appears while the form stays put
        out[vdp] = modal(NAMES, "bubble.textContent='Thank you! An agent will join.'", "<div id=bubble></div>")
    elif kind == "server_error":
        out[vdp] = modal(NAMES, "await fetch('/fail',{method:'POST',body:new URLSearchParams(new FormData(f))});msg.textContent='There was a problem with your submission.'")
    elif kind == "captcha":
        out[vdp] = modal(NAMES + "<iframe src='/recaptcha/api2/anchor?size=normal' width=304 height=78></iframe>", OK)
        out["/recaptcha/api2/anchor"] = "I'm not a robot"
    elif kind == "hidden_menu":  # link exists only in the sitemap
        out["/"] = "<h1>Example Motors</h1>" + FOOT
        out["/sitemap.xml"] = "<urlset><url><loc>{base}/used-vehicles/</loc></url><url><loc>{base}/new-vehicles/</loc></url></urlset>"
        out[vdp] = modal(NAMES, OK)
    elif kind == "no_vehicles":
        out["/new-vehicles/"] = "<p>No results.</p>"
    return out


@pytest.fixture
def dealer():
    servers = []

    def start(kind):
        table, leads, attempts = pages(kind), [], []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): ...

            def send(self, code, body, ctype="text/html", **h):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                for k, v in h.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body.encode())

            def do_GET(self):
                path = urlparse(self.path).path
                if kind == "wall":
                    return self.send(403, "<title>Access Denied</title>Access Denied")
                body = table.get(path)
                self.send(200 if body else 404, "<!doctype html>" * (path != "/sitemap.xml") + (body or "Not found").replace("{base}", base))

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
                if self.path == "/lead-b64":
                    import base64
                    leads.append(json.loads(base64.b64decode(raw)))
                    return self.send(200, "{}", "application/json")
                d = {k: v[0] for k, v in parse_qs(raw).items()}
                if self.path == "/fail":
                    return self.send(500, "{}")
                if self.path == "/captcha-fail":
                    attempts.append(1)
                    return self.send(400, "{}")
                if kind == "modal_consent" and not d.get("consent"):
                    return self.send(200, json.dumps({"ok": False, "error": "Consent: This field is required."}), "application/json")
                leads.append(d)
                if self.path == "/lead-redirect":
                    return self.send(302, "", Location="/thanks")
                self.send(200, json.dumps({"ok": True}), "application/json")

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        base = f"http://127.0.0.1:{srv.server_port}"
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        start.attempts = attempts
        return base + "/", leads

    yield start
    for s in servers:
        s.shutdown()
