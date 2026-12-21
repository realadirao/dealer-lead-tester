"""Small scripts evaluated inside pages. They only read the DOM and tag elements
with data-lt attributes so Playwright can address them afterwards."""

_COMMON = r"""
const all = (root, sel, out=[]) => {            // querySelectorAll through open shadow roots
  root.querySelectorAll(sel).forEach(e => out.push(e));
  root.querySelectorAll('*').forEach(e => { if (e.shadowRoot) all(e.shadowRoot, sel, out); });
  return out;
};
const up = e => e.parentElement || (e.getRootNode() instanceof ShadowRoot ? e.getRootNode().host : null);
const visible = e => {
  const r = e.getBoundingClientRect();
  if (r.width < 2 || r.height < 2 || r.right + scrollX < 0 || r.bottom + scrollY < 0) return false;
  if (getComputedStyle(e).visibility !== 'visible') return false;
  for (let p = e; p; p = up(p)) {
    const s = getComputedStyle(p);
    if (s.display === 'none' || parseFloat(s.opacity) < 0.05) return false;
  }
  return true;
};
const clean = s => (s || '').replace(/\s+/g, ' ').trim();
window.__lt = window.__lt || 0;
const tag = e => { if (!e.dataset.lt) e.dataset.lt = 'lt' + (++window.__lt) + Math.random().toString(36).slice(2, 6); return e.dataset.lt; };
"""

LINKS = "() => {" + _COMMON + r"""
  return all(document, 'a[href]').map(a => ({
    href: a.getAttribute('href') || '', url: a.href || '', visible: visible(a),
    text: clean(a.innerText || a.textContent || a.getAttribute('aria-label') || a.title).slice(0, 160)
  }));
}"""

CLICKABLES = "() => {" + _COMMON + r"""
  return all(document, 'a, button, [role=button], input[type=button], input[type=submit], [onclick]')
    .filter(visible).map(e => ({
      id: tag(e), tag: e.tagName.toLowerCase(), href: e.getAttribute('href') || '',
      text: clean(e.innerText || e.value || e.getAttribute('aria-label') || e.title).slice(0, 400),
      in_form: !!e.closest('form'), in_chrome: !!e.closest('header, footer, nav'),
      // The clickable card around this element, for sites where only the card reacts to clicks.
      card: (() => { for (let p = e.parentElement, n = 0; p && p !== document.body && n < 8; p = p.parentElement, n++)
        if (p.matches('a, [role=link], [role=button], [onclick]') || (getComputedStyle(p).cursor === 'pointer' && getComputedStyle(p.parentElement || p).cursor !== 'pointer')) return tag(p);
        return ''; })()
    })).filter(e => e.text);
}"""

# Visible text split into lines, through shadow roots.
LINES = "() => {" + _COMMON + r"""
  const out = [];
  const roots = [document.body, ...all(document, '*').filter(e => e.shadowRoot).map(e => e.shadowRoot)];
  for (const r of roots) {
    if (!r) continue;
    const kids = r === document.body ? [r] : [...r.children];
    for (const k of kids) if (k.innerText) out.push(...k.innerText.split('\n'));
  }
  return [...new Set(out.map(clean).filter(Boolean))].slice(0, 6000);
}"""

FORMS = "() => {" + _COMMON + r"""
  const CTRL = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=image]):not([type=reset]), select, textarea';
  const BTN = 'button, input[type=submit], input[type=button], input[type=image], [role=button], a[class*=btn], a[class*=button], a[class*=submit]';
  const roots = new Set(all(document, 'form'));
  // Forms built without a <form> element: climb from the e-mail/phone box to the block with a button.
  all(document, 'input').filter(i => !i.form && visible(i) && /mail|phone|tel/i.test([i.type, i.name, i.id, i.placeholder, i.getAttribute('aria-label')].join(' ')))
    .forEach(i => {
      for (let p = up(i), n = 0; p && p !== document.body && n < 12; p = up(p), n++)
        if (all(p, CTRL).filter(visible).length >= 2 && all(p, BTN).some(visible)) { roots.add(p); break; }
    });
  const labelOf = e => {
    const parts = [];
    if (e.labels) e.labels.forEach(l => parts.push(l.innerText || l.textContent));
    const by = e.getAttribute('aria-labelledby');
    if (by) by.split(' ').forEach(i => { const l = e.getRootNode().getElementById?.(i); if (l) parts.push(l.textContent); });
    if (!parts.length) {
      // Nearest wrapper holding only this control.
      for (let p = up(e), n = 0; p && n < 4; p = up(p), n++) {
        if (p.querySelectorAll(CTRL).length > 1) break;
        const t = clean(p.innerText); if (t && t.length < 400 && e.tagName !== 'SELECT') { parts.push(t); break; }
        const l = p.querySelector('label, legend'); if (l) { parts.push(l.textContent); break; }
      }
    }
    return clean(parts.join(' ')).slice(0, 600);
  };
  const requiredBy = (e, label) => {
    if (e.required || e.getAttribute('aria-required') === 'true' || /required/i.test(e.className) || /\*/.test(label)) return true;
    // Checkbox/radio groups often carry the asterisk on the group, not the box.
    if (e.type === 'checkbox' || e.type === 'radio') {
      const g = e.closest('fieldset, [role=group], [role=radiogroup], .gfield, .form-group, .field');
      if (g && (/required/i.test(g.className) || [...g.querySelectorAll('legend, label, span, abbr')].some(s => /^\s*\(?\*\)?\s*$|\*\s*$/.test(s.textContent)))) return true;
    }
    return false;
  };
  return [...roots].map(root => {
    const dlg = root.closest('dialog, [role=dialog], [aria-modal=true], [class*=modal], [class*=popup], [class*=drawer], [class*=lightbox]');
    const scope = dlg && dlg.innerText && dlg.innerText.length < 6000 ? dlg : root;
    const h = scope.querySelector('h1, h2, h3, h4, legend, [class*=title], [class*=heading]');
    const fields = all(root, CTRL).map(e => {
      const label = labelOf(e);
      let vis = visible(e);
      // Styled checkboxes and radios hide the real input and show the label.
      if (!vis && (e.type === 'checkbox' || e.type === 'radio')) vis = [...(e.labels || [])].some(visible);
      return {
        id: tag(e), type: e.tagName === 'SELECT' ? 'select' : e.tagName === 'TEXTAREA' ? 'textarea' : (e.type || 'text'),
        name: e.name || '', dom_id: e.id || '', label, aria: e.getAttribute('aria-label') || '',
        placeholder: e.getAttribute('placeholder') || '', autocomplete: e.getAttribute('autocomplete') || '',
        visible: vis && !e.disabled && e.tabIndex !== -1 || (vis && !e.disabled && /checkbox|radio/.test(e.type)),
        required: requiredBy(e, label), checked: !!e.checked, value: e.value || '',
        invalid: e.getAttribute('aria-invalid') === 'true' || (e.willValidate && !e.checkValidity()),
        options: e.tagName === 'SELECT' ? [...e.options].map(o => ({ value: o.value, text: clean(o.textContent), disabled: o.disabled })) : []
      };
    });
    let buttons = all(root, BTN);
    // Some sites hide the form's own submit and put the real button in the popup's footer.
    // Climb until a usable one appears: to the edge of the popup, or a short way on a plain page.
    const usable = b => visible(b) && !/^(close|cancel|back|x|×)?$/i.test(clean(b.innerText || b.value || b.getAttribute('aria-label')));
    // Without a popup, keep climbing only while the block holds no other form with text boxes,
    // so a button that belongs to a neighbouring form is never taken.
    const edge = root.closest('dialog, [role=dialog], [aria-modal=true]');
    const otherForm = p => all(p, 'form').some(f => f !== root && !root.contains(f) && all(f, 'input:not([type=hidden]):not([type=checkbox]):not([type=radio]), textarea').some(visible));
    for (let p = up(root), n = 0; p && p !== document.body && !buttons.some(usable) && n < 10; p = up(p), n++) {
      if (!(edge || dlg) && otherForm(p)) break;
      buttons = all(p, BTN);
      if (p === edge) break;
    }
    if (root.id) buttons.push(...all(document, `[form="${CSS.escape(root.id)}"]`));
    return {
      id: tag(root), title: clean(h ? h.innerText || h.textContent : '').slice(0, 160), text: clean(scope.innerText).slice(0, 1500),
      in_dialog: !!dlg, visible: fields.some(f => f.visible && !/checkbox|radio/.test(f.type)), fields,
      buttons: [...new Set(buttons)].map(b => ({ id: tag(b), type: b.getAttribute('type') || (b.tagName === 'BUTTON' && b.form ? 'submit' : ''),
        visible: visible(b), disabled: !!b.disabled, text: clean(b.innerText || b.value || b.getAttribute('aria-label')).slice(0, 100) }))
    };
  }).filter(f => f.visible);
}"""

CAPTCHAS = "() => {" + _COMMON + r"""
  // Only challenges a person would have to solve. Invisible reCAPTCHA badges are not listed.
  const out = [];
  for (const f of all(document, 'iframe')) {
    const s = f.src || '', r = f.getBoundingClientRect();
    if (!visible(f)) continue;
    if (/recaptcha\/(api2|enterprise)\/bframe/.test(s) && r.width > 150 && r.height > 150 && r.top > -2000) out.push('reCAPTCHA image challenge');
    else if (/recaptcha\/(api2|enterprise)\/anchor/.test(s) && !/size=invisible/.test(s)) out.push('reCAPTCHA checkbox');
    else if (/hcaptcha\.com/.test(s) && r.height > 60) out.push('hCaptcha');
    else if (/challenges\.cloudflare\.com/.test(s) && r.height > 40) out.push('Cloudflare Turnstile');
    else if (/captcha-delivery|arkoselabs|funcaptcha|geetest/.test(s)) out.push('bot challenge');
  }
  if (document.querySelector('#px-captcha')) out.push('PerimeterX challenge');
  const solved = [...document.querySelectorAll('[name="g-recaptcha-response"], [name="h-captcha-response"], [name="cf-turnstile-response"]')].some(e => e.value);
  return { challenges: [...new Set(out)], solved };
}"""

# VINs shown inside something clickable (a card on a list), as opposed to the page's own VIN.
CARD_VINS = "() => {" + _COMMON + r"""
  const VIN = /\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-HJ-NPR-Z0-9]{12}\d{5}\b/gi, out = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const m = n.textContent.match(VIN); if (!m) continue;
    for (let p = n.parentElement, k = 0; p && p !== document.body && k < 8; p = p.parentElement, k++)
      if (p.matches('a[href], [role=link], [role=button], [onclick]') || (getComputedStyle(p).cursor === 'pointer' && !p.matches('button, label'))) {
        m.forEach(v => out.add(v.toUpperCase())); break; }
  }
  return [...out];
}"""

STRUCTURED = r"""() => [...document.querySelectorAll('script[type="application/ld+json"]')].map(s => s.textContent).join('\n').slice(0, 200000)"""
