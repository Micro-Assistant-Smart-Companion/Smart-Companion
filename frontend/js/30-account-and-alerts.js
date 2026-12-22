(function () {
  'use strict';
  if (window.__scAccount) return; window.__scAccount = true;

  var TOKEN_KEY = 'companion_token', ACC_KEY = 'companion_account', SKIP_KEY = 'sc_auth_skip', PEND_KEY = 'sc_pending_alert';
  var CONSENT_LEAD = 'Safety alerts';
  var CONSENT_TEXT = 'If I send an emergency or self-harm message, or press SOS, the Smart Companion team gets an email with my name and contact details (never my message), and I am shown a one-tap message to my trusted person. I can change this anytime in Settings.';

  /* ------------------------------------------------------------------ small helpers */
  function $(s, r) { return (r || document).querySelector(s); }
  function el(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function jget(k, f) { try { var v = JSON.parse(localStorage.getItem(k)); return v == null ? f : v; } catch (e) { return f; } }
  function jset(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function lsGet(k) { try { return localStorage.getItem(k) || ''; } catch (e) { return ''; } }
  function lsSet(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) {} }
  function apiBase() { try { return (typeof API === 'string' && API) ? API : ''; } catch (e) { return ''; } }
  function getToken() { return lsGet(TOKEN_KEY); }

  var IC = {
    shield: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 5-3 8.5-7 10-4-1.5-7-5-7-10V6z"/><path d="M9 12l2 2 4-4"/></svg>',
    check: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    mail: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="M4 7l8 6 8-6"/></svg>',
    arrow: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'
  };

  /* ------------------------------------------------------------------ talking to the backend */
  var _fetch = window.fetch;
  window.fetch = function (input, init) {          // adds the sign-in token, but ONLY to our own backend
    try {
      var url = typeof input === 'string' ? input : (input && input.url) || (input instanceof URL ? input.href : '');
      var base = apiBase(), tok = getToken();
      if (tok && base && String(url).indexOf(base) === 0 && !(init && init.mode === 'no-cors')) {
        init = init || {};
        var h = new Headers(init.headers || (typeof input !== 'string' && input && input.headers) || {});
        if (!h.has('Authorization')) h.set('Authorization', 'Bearer ' + tok);
        init.headers = h;
      }
    } catch (e) {}
    return _fetch.call(this, input, init);
  };

  function call(method, path, body) {
    var opts = { method: method, headers: { 'Content-Type': 'application/json' } };
    if (body) opts.body = JSON.stringify(body);
    return fetch(apiBase() + path, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) {
          var msg = typeof data.detail === 'string' ? data.detail : 'Something went wrong. Please try again.';
          var err = new Error(msg); err.status = r.status; throw err;
        }
        return data;
      });
    }, function () {
      var err = new Error('Cannot reach the server. Please check that the backend is running.'); err.network = true; throw err;
    });
  }

  /* ------------------------------------------------------------------ account state and local sync */
  var acct = jget(ACC_KEY, null);
  if (!getToken()) acct = null;

  function setAcct(u) { acct = u; if (u) jset(ACC_KEY, u); else lsSet(ACC_KEY, null); }

  /* the trusted person also goes into the page's own emergency contacts, so the crisis panel and the SOS screen
     show a one-tap Call / WhatsApp / SMS for them without any other change */
  function syncLocal(u) {
    if (!u) return;
    var p = jget('companion_profile', {}); if (u.name) p.name = u.name; jset('companion_profile', p);
    jset('companion_userinfo', { phone: u.phone || '', familyName: u.family_name || '', familyPhone: u.family_phone || '' });
    var list = jget('companion_emergency_contacts', []);
    if (!Array.isArray(list)) list = [];
    list = list.filter(function (c) { return !(c && c.id === 'account-family'); });
    if (u.family_phone && u.family_name) list.unshift({ id: 'account-family', name: u.family_name, phone: u.family_phone, relationship: 'Trusted person' });
    jset('companion_emergency_contacts', list);
    var map = { pfsName: u.name, pfsPhone: u.phone, pfsFamName: u.family_name, pfsFamPhone: u.family_phone };
    Object.keys(map).forEach(function (id) { var i = document.getElementById(id); if (i) i.value = map[id] || ''; });
    var n = document.getElementById('pfsName'); if (n) n.dispatchEvent(new Event('input', { bubbles: true }));   // refreshes the sidebar name
  }

  /* ------------------------------------------------------------------ styles (dark and light) */
  var css = '' +
  '.sc-scope{--sc-glass:linear-gradient(180deg,rgba(40,17,29,.96),rgba(10,9,13,.97));--sc-scrim:rgba(4,3,6,.74);--sc-line:rgba(255,255,255,.13);--sc-text:#F8F2F5;--sc-text2:#DACDD4;--sc-muted:#B7A7B0;' +
  '--sc-input:rgba(0,0,0,.38);--sc-input-line:rgba(255,255,255,.22);--sc-accent:#F5B82E;--sc-ring:rgba(245,184,46,.25);--sc-prim:#F5B82E;--sc-prim-h:#FFC94D;--sc-prim-t:#1A1204;--sc-err:#FF9DB8;' +
  '--sc-up-bg:rgba(194,51,106,.16);--sc-up-line:rgba(255,150,185,.5);--sc-shadow:0 30px 80px rgba(0,0,0,.65),inset 0 1px 0 rgba(255,255,255,.08);--sc-off:rgba(255,255,255,.2)}' +
  '[data-theme="light"] .sc-scope{--sc-glass:linear-gradient(180deg,#FBF5EA,#F1E7D6);--sc-scrim:rgba(45,28,34,.42);--sc-line:rgba(70,48,36,.14);--sc-text:#231B1E;--sc-text2:#4A3D42;--sc-muted:#6F6166;' +
  '--sc-input:#fff;--sc-input-line:rgba(70,48,36,.27);--sc-accent:#0B6E7A;--sc-ring:rgba(11,110,122,.22);--sc-prim:#0B6E7A;--sc-prim-h:#095A64;--sc-prim-t:#fff;--sc-err:#8C1D40;' +
  '--sc-up-bg:rgba(11,110,122,.08);--sc-up-line:rgba(11,110,122,.48);--sc-shadow:0 30px 70px rgba(90,60,40,.30),inset 0 1px 0 rgba(255,255,255,.8);--sc-off:rgba(70,48,36,.22)}' +

  '.sc-auth{position:fixed;inset:0;z-index:9000;display:flex;padding:20px;overflow:auto;background:var(--sc-scrim);-webkit-backdrop-filter:blur(16px);backdrop-filter:blur(16px);animation:scFade .35s ease}' +
  '.sc-auth.sc-out{opacity:0;transition:opacity .3s ease}' +
  '.sc-card{width:min(460px,100%);margin:auto;padding:28px 28px 22px;border-radius:30px;background:var(--sc-glass);border:1px solid var(--sc-line);box-shadow:var(--sc-shadow);color:var(--sc-text);font-family:"Lexend",system-ui,sans-serif;animation:scRise .45s cubic-bezier(.2,.8,.2,1)}' +
  '.sc-brand{display:flex;align-items:center;gap:12px;margin:0 0 16px}.sc-brand img{width:44px;height:44px;border-radius:50%;box-shadow:0 0 0 2px var(--sc-accent)}' +
  '.sc-brand b{font-family:var(--font-display,"Sora","Lexend",system-ui,sans-serif);font-size:18px;font-weight:700}' +
  '.sc-dots{display:flex;gap:6px;margin:0 0 22px}.sc-dots i{height:5px;flex:1;border-radius:3px;background:var(--sc-line);transition:background .3s}.sc-dots i.on{background:var(--sc-accent)}' +
  '.sc-view{animation:scSlide .35s cubic-bezier(.2,.8,.2,1)}' +
  '.sc-title{font-family:var(--font-display,"Sora","Lexend",system-ui,sans-serif);font-size:calc(27px * var(--pf-t,1));line-height:1.15;margin:0 0 8px;font-weight:700;letter-spacing:-.01em;color:var(--sc-text)}' +
  '.sc-sub{margin:0 0 22px;color:var(--sc-text2);line-height:1.55;font-size:calc(15px * var(--pf-t,1))}' +
  '.sc-field{display:block;margin:0 0 14px}.sc-field>span{display:block;font-size:13px;font-weight:600;color:var(--sc-muted);margin:0 0 6px}' +
  '.sc-field input,.sc-code input{width:100%;box-sizing:border-box;min-height:54px;padding:0 16px;border-radius:16px;border:1.5px solid var(--sc-input-line);background:var(--sc-input);color:var(--sc-text);font:inherit;font-size:16px;outline:none;transition:border-color .15s,box-shadow .15s}' +
  '.sc-field input:focus,.sc-code input:focus{border-color:var(--sc-accent);box-shadow:0 0 0 3px var(--sc-ring);outline:none}' +
  '.sc-field input::placeholder{color:var(--sc-muted);opacity:.8}' +
  '.sc-grp{margin:18px 0 10px;font-size:12px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--sc-muted);display:flex;align-items:center;gap:8px}.sc-grp:before{content:"";width:7px;height:7px;border-radius:50%;background:var(--sc-accent)}' +
  '.sc-row2{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:460px){.sc-row2{grid-template-columns:1fr}}' +
  '.sc-code{display:flex;gap:8px;margin:0 0 12px}.sc-code input{min-height:62px;padding:0;text-align:center;font-size:26px;font-weight:700;border-radius:16px}' +
  '.sc-btn{width:100%;min-height:56px;border:0;border-radius:18px;background:var(--sc-prim);color:var(--sc-prim-t);font:inherit;font-weight:700;font-size:16px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:10px;transition:transform .12s,background .15s,opacity .15s}' +
  '.sc-btn:hover{background:var(--sc-prim-h)}.sc-btn:active{transform:scale(.985)}.sc-btn[disabled]{opacity:.45;cursor:not-allowed;transform:none}' +
  '.sc-btn:focus-visible,.sc-link:focus-visible,.sc-switch:focus-visible{outline:3px solid var(--sc-accent);outline-offset:3px}' +
  '.sc-btn.ghost{background:transparent;color:var(--sc-text);border:1.5px solid var(--sc-input-line)}.sc-btn.ghost:hover{background:var(--sc-up-bg);border-color:var(--sc-accent)}' +
  '.sc-link{background:none;border:0;color:var(--sc-text2);font:inherit;font-size:14px;text-decoration:underline;cursor:pointer;padding:10px 6px}.sc-link:hover{color:var(--sc-text)}' +
  '.sc-link.danger{color:var(--sc-err)}' +
  '.sc-foot{display:flex;justify-content:center;flex-wrap:wrap;gap:4px;margin-top:8px}' +
  '.sc-err{min-height:20px;margin:0 0 10px;color:var(--sc-err);font-size:14px;line-height:1.4}' +
  '.sc-fine{margin:14px 0 0;font-size:12.5px;line-height:1.5;color:var(--sc-muted);display:flex;gap:8px;align-items:flex-start}.sc-fine svg{flex:none;margin-top:1px;color:var(--sc-accent)}' +
  '.sc-spin{width:18px;height:18px;border-radius:50%;border:2.5px solid currentColor;border-right-color:transparent;animation:scSpin .7s linear infinite}' +
  '.sc-consent{display:flex;gap:14px;align-items:flex-start;padding:16px;border-radius:20px;border:1.5px solid var(--sc-up-line);background:var(--sc-up-bg);cursor:pointer;margin:6px 0 14px;position:relative}' +
  '.sc-consent input{position:absolute;opacity:0;width:1px;height:1px}' +
  '.sc-cb{width:26px;height:26px;border-radius:9px;border:2px solid var(--sc-accent);flex:none;display:flex;align-items:center;justify-content:center;color:transparent;transition:background .15s,color .15s;margin-top:1px}' +
  '.sc-consent input:checked+.sc-cb{background:var(--sc-accent);color:var(--sc-prim-t)}' +
  '.sc-consent input:focus-visible+.sc-cb{outline:3px solid var(--sc-accent);outline-offset:3px}' +
  '.sc-consent b{display:block;font-size:15px;margin:0 0 3px;color:var(--sc-text)}.sc-consent span.t{font-size:13.5px;line-height:1.55;color:var(--sc-text2)}' +
  '.sc-hint-btn{font-size:13px;color:var(--sc-muted);text-align:center;margin:-4px 0 12px;min-height:18px}' +

  '#scSetSec .sc-acc{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 12px}' +
  '#scSetSec .sc-chip{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;border-radius:999px;font-size:12.5px;font-weight:700;background:var(--sc-up-bg);border:1px solid var(--sc-up-line);color:var(--sc-text)}' +
  '#scSetSec .sc-chip i{width:7px;height:7px;border-radius:50%;background:var(--sc-accent)}#scSetSec .sc-chip.off i{background:var(--sc-off)}' +
  '#scSetSec .sc-mail{font-size:14px;color:var(--sc-text2);word-break:break-all}' +
  '#scSetSec .sc-sw{display:flex;gap:14px;align-items:flex-start;justify-content:space-between;padding:14px 16px;border-radius:18px;border:1px solid var(--sc-line);background:var(--sc-up-bg);margin:6px 0 12px}' +
  '#scSetSec .sc-sw b{display:block;font-size:15px;margin:0 0 3px;color:var(--sc-text)}#scSetSec .sc-sw span.t{font-size:13px;line-height:1.5;color:var(--sc-text2)}' +
  '.sc-switch{position:relative;flex:none;width:54px;height:32px;border-radius:999px;border:0;background:var(--sc-off);cursor:pointer;transition:background .2s;margin-top:2px}' +
  '.sc-switch:after{content:"";position:absolute;top:4px;left:4px;width:24px;height:24px;border-radius:50%;background:#fff;box-shadow:0 2px 6px rgba(0,0,0,.35);transition:transform .2s}' +
  '.sc-switch[aria-checked="true"]{background:var(--sc-accent)}.sc-switch[aria-checked="true"]:after{transform:translateX(22px)}' +
  '#scSetSec .sc-btn{min-height:50px;border-radius:15px;font-size:15px}' +
  '#scSetSec .sc-foot{justify-content:flex-start;margin-top:4px}' +

  '.sc-toast{position:fixed;left:50%;bottom:28px;transform:translateX(-50%) translateY(20px);z-index:9100;max-width:min(92vw,420px);padding:13px 20px;border-radius:16px;background:var(--sc-glass);color:var(--sc-text);border:1px solid var(--sc-line);box-shadow:var(--sc-shadow);font:500 14.5px/1.4 "Lexend",system-ui,sans-serif;opacity:0;transition:opacity .25s,transform .25s;pointer-events:none}' +
  '.sc-toast.on{opacity:1;transform:translateX(-50%) translateY(0)}' +
  '.sc-note{margin:12px 0 0;font-size:13px;line-height:1.5;color:var(--sc-muted,#B7A7B0)}' +
  'html.sc-auth-open{overflow:hidden}' +
  '@keyframes scFade{from{opacity:0}to{opacity:1}}@keyframes scRise{from{opacity:0;transform:translateY(18px) scale(.985)}to{opacity:1;transform:none}}' +
  '@keyframes scSlide{from{opacity:0;transform:translateX(14px)}to{opacity:1;transform:none}}@keyframes scSpin{to{transform:rotate(360deg)}}' +
  '@media (prefers-reduced-motion:reduce){.sc-auth,.sc-card,.sc-view{animation:none!important}.sc-spin{animation-duration:1.6s}}';
  var st = document.createElement('style'); st.id = 'scStyles'; st.textContent = css; document.head.appendChild(st);

  /* ------------------------------------------------------------------ toast */
  var toastEl = null, toastT = 0;
  function toast(msg) {
    if (!toastEl) { toastEl = el('div', 'sc-toast sc-scope'); toastEl.setAttribute('role', 'status'); toastEl.setAttribute('aria-live', 'polite'); document.body.appendChild(toastEl); }
    toastEl.textContent = msg; toastEl.classList.add('on'); clearTimeout(toastT);
    toastT = setTimeout(function () { toastEl.classList.remove('on'); }, 3600);
  }

  /* ------------------------------------------------------------------ the sign-in screen */
  var gate = null, gateState = { step: 'email', email: '', resendAt: 0 };

  function busy(btn, on, label) {
    if (!btn) return;
    btn.disabled = !!on;
    if (on) { btn.dataset.l = btn.innerHTML; btn.innerHTML = '<span class="sc-spin" aria-hidden="true"></span><span>' + esc(label || 'One moment') + '</span>'; }
    else if (btn.dataset.l) { btn.innerHTML = btn.dataset.l; delete btn.dataset.l; }
  }
  function setErr(msg) { var e = $('.sc-err', gate); if (e) e.textContent = msg || ''; }
  function stepIndex(s) { return { email: 0, code: 1, about: 2 }[s] || 0; }

  function openGate(step) {
    if (gate) { showStep(step || gateState.step); return; }
    gate = el('div', 'sc-auth sc-scope'); gate.id = 'scAuth';
    gate.setAttribute('role', 'dialog'); gate.setAttribute('aria-modal', 'true'); gate.setAttribute('aria-labelledby', 'scTitle');
    gate.innerHTML = '<div class="sc-card"><div class="sc-brand"><img src="logo.png" alt="" onerror="this.style.display=\'none\'"><b>Smart Companion</b></div>' +
      '<div class="sc-dots" aria-hidden="true"><i></i><i></i><i></i></div><div id="scBody"></div></div>';
    document.body.appendChild(gate);
    document.documentElement.classList.add('sc-auth-open');
    showStep(step || 'email');
  }
  function closeGate() {
    if (!gate) return;
    var g = gate; gate = null;
    g.classList.add('sc-out');
    document.documentElement.classList.remove('sc-auth-open');
    setTimeout(function () { g.remove(); }, 320);
  }
  function skipGate() { try { sessionStorage.setItem(SKIP_KEY, '1'); } catch (e) {} closeGate(); }

  function showStep(step) {
    gateState.step = step;
    var body = $('#scBody', gate); if (!body) return;
    var dots = gate.querySelectorAll('.sc-dots i'); for (var i = 0; i < dots.length; i++) dots[i].classList.toggle('on', i <= stepIndex(step));
    body.innerHTML = '<div class="sc-view" id="scView">' + ({ email: viewEmail, code: viewCode, about: viewAbout }[step])() + '</div>';
    wire(step);
    var f = $('input:not([type=checkbox])', body); if (f) try { f.focus({ preventScroll: true }); } catch (e) { f.focus(); }
  }

  function viewEmail() {
    var skip = window.SC_REQUIRE_LOGIN ? '' : '<div class="sc-foot"><button type="button" class="sc-link" id="scSkip">Continue without an account</button></div>';
    return '<h2 class="sc-title" id="scTitle">Sign in to Smart Companion</h2>' +
      '<p class="sc-sub">No password needed. We will email you a 6-digit code.</p>' +
      '<label class="sc-field"><span>Your email</span><input id="scEmail" type="email" inputmode="email" autocomplete="email" autocapitalize="off" spellcheck="false" placeholder="name@example.com" value="' + esc(gateState.email) + '"></label>' +
      '<p class="sc-err" role="alert" aria-live="assertive"></p>' +
      '<button type="button" class="sc-btn" id="scSend"><span>Send me a code</span>' + IC.arrow + '</button>' + skip +
      '<p class="sc-fine">' + IC.shield + '<span>We keep only your email, name, phone and one trusted person. Everything else stays on your device. Safety alerts need an account.</span></p>';
  }
  function viewCode() {
    var boxes = ''; for (var i = 0; i < 6; i++) boxes += '<input inputmode="numeric" pattern="[0-9]*" maxlength="1" autocomplete="' + (i === 0 ? 'one-time-code' : 'off') + '" aria-label="Digit ' + (i + 1) + '">';
    return '<h2 class="sc-title" id="scTitle">Check your email</h2>' +
      '<p class="sc-sub">We sent a 6-digit code to <b>' + esc(gateState.email) + '</b>. It works for 10 minutes.</p>' +
      '<div class="sc-code" role="group" aria-label="6-digit code">' + boxes + '</div>' +
      '<p class="sc-err" role="alert" aria-live="assertive"></p>' +
      '<button type="button" class="sc-btn" id="scVerify"><span>Continue</span>' + IC.arrow + '</button>' +
      '<div class="sc-foot"><button type="button" class="sc-link" id="scResend">Send a new code</button><button type="button" class="sc-link" id="scBack">Use a different email</button></div>';
  }
  function viewAbout() {
    var a = acct || {};
    var consent = a.alerts_consent || !a.profile_complete;   // first time: shown unticked, must be ticked by the person
    return '<h2 class="sc-title" id="scTitle">A little about you</h2>' +
      '<p class="sc-sub">Only what is needed to keep you safe. Nothing else is stored.</p>' +
      '<label class="sc-field"><span>Your name</span><input id="scName" autocomplete="name" placeholder="Your name" value="' + esc(a.name || '') + '"></label>' +
      '<label class="sc-field"><span>Your phone</span><input id="scPhone" type="tel" inputmode="tel" autocomplete="tel" placeholder="98765 43210" value="' + esc(a.phone || '') + '"></label>' +
      '<div class="sc-grp">Trusted person (recommended)</div>' +
      '<div class="sc-row2"><label class="sc-field"><span>Their name</span><input id="scFName" placeholder="e.g. Mother" value="' + esc(a.family_name || '') + '"></label>' +
      '<label class="sc-field"><span>Their phone</span><input id="scFPhone" type="tel" inputmode="tel" placeholder="98765 43210" value="' + esc(a.family_phone || '') + '"></label></div>' +
      '<label class="sc-consent" id="scConsentBox"><input type="checkbox" id="scConsent"' + (a.profile_complete && a.alerts_consent ? ' checked' : '') + '><span class="sc-cb" aria-hidden="true">' + IC.check + '</span>' +
      '<span><b>' + CONSENT_LEAD + ' (required)</b><span class="t">' + esc(CONSENT_TEXT) + '</span></span></label>' +
      '<p class="sc-err" role="alert" aria-live="assertive"></p>' +
      '<button type="button" class="sc-btn" id="scSave" disabled><span>Finish</span>' + IC.arrow + '</button>' +
      '<div class="sc-hint-btn" id="scHint">Tick the box above to continue.</div>';
  }

  function wire(step) {
    var $g = function (s) { return $(s, gate); };
    if (step === 'email') {
      var em = $g('#scEmail'), send = $g('#scSend');
      var go = function () {
        var v = em.value.trim().toLowerCase();
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(v)) { setErr('Please enter a valid email address.'); em.focus(); return; }
        setErr(''); busy(send, true, 'Sending code');
        call('POST', '/auth/request-code', { email: v }).then(function () {
          gateState.email = v; gateState.resendAt = Date.now() + 30000; showStep('code');
        }).catch(function (e) { busy(send, false); setErr(e.message); });
      };
      send.onclick = go; em.addEventListener('keydown', function (e) { if (e.key === 'Enter') go(); });
      var sk = $g('#scSkip'); if (sk) sk.onclick = skipGate;
    }
    if (step === 'code') {
      var ins = Array.prototype.slice.call(gate.querySelectorAll('.sc-code input')), vb = $g('#scVerify');
      var codeVal = function () { return ins.map(function (i) { return i.value; }).join(''); };
      var submit = function () {
        var c = codeVal(); if (c.length < 6) { setErr('Please enter all 6 digits.'); return; }
        setErr(''); busy(vb, true, 'Checking');
        call('POST', '/auth/verify', { email: gateState.email, code: c }).then(function (r) {
          lsSet(TOKEN_KEY, r.token); setAcct(r.user);
          if (r.user.profile_complete) { syncLocal(r.user); renderSettings(); closeGate(); toast('Welcome back, ' + (r.user.name || 'friend')); }
          else showStep('about');
        }).catch(function (e) {
          busy(vb, false); setErr(e.message); ins.forEach(function (i) { i.value = ''; }); ins[0].focus();
        });
      };
      ins.forEach(function (inp, i) {
        inp.addEventListener('input', function () {
          inp.value = inp.value.replace(/\D/g, '').slice(-1);
          if (inp.value && i < 5) ins[i + 1].focus();
          if (codeVal().length === 6) submit();
        });
        inp.addEventListener('keydown', function (e) {
          if (e.key === 'Backspace' && !inp.value && i > 0) { ins[i - 1].focus(); ins[i - 1].value = ''; }
          if (e.key === 'ArrowLeft' && i > 0) ins[i - 1].focus();
          if (e.key === 'ArrowRight' && i < 5) ins[i + 1].focus();
          if (e.key === 'Enter') submit();
        });
        inp.addEventListener('paste', function (e) {
          var t = ((e.clipboardData || window.clipboardData).getData('text') || '').replace(/\D/g, '').slice(0, 6);
          if (!t) return; e.preventDefault();
          t.split('').forEach(function (ch, k) { if (ins[k]) ins[k].value = ch; });
          (ins[Math.min(t.length, 5)]).focus(); if (t.length === 6) submit();
        });
      });
      vb.onclick = submit;
      $g('#scBack').onclick = function () { showStep('email'); };
      var rs = $g('#scResend');
      var tick = function () {
        if (!gate || !rs.isConnected) return;
        var left = Math.ceil((gateState.resendAt - Date.now()) / 1000);
        if (left > 0) { rs.disabled = true; rs.textContent = 'Send a new code (' + left + 's)'; setTimeout(tick, 500); }
        else { rs.disabled = false; rs.textContent = 'Send a new code'; }
      };
      rs.onclick = function () {
        rs.disabled = true; setErr('');
        call('POST', '/auth/request-code', { email: gateState.email }).then(function () { gateState.resendAt = Date.now() + 30000; setErr(''); toast('A new code is on its way'); tick(); })
          .catch(function (e) { setErr(e.message); rs.disabled = false; });
      };
      tick();
    }
    if (step === 'about') {
      var cb = $g('#scConsent'), sv = $g('#scSave'), hint = $g('#scHint');
      var sync = function () { sv.disabled = !cb.checked; hint.textContent = cb.checked ? '' : 'Tick the box above to continue.'; };
      cb.addEventListener('change', sync); sync();
      var finish = function () {
        var body = { name: $g('#scName').value, phone: $g('#scPhone').value, family_name: $g('#scFName').value, family_phone: $g('#scFPhone').value, alerts_consent: cb.checked };
        setErr(''); busy(sv, true, 'Saving');
        call('PUT', '/me', body).then(function (u) {
          setAcct(u); syncLocal(u); renderSettings(); closeGate(); toast('You are all set, ' + u.name);
        }).catch(function (e) { busy(sv, false); sync(); setErr(e.message); });
      };
      sv.onclick = finish;
      gate.querySelectorAll('#scName,#scPhone,#scFName,#scFPhone').forEach(function (i) { i.addEventListener('keydown', function (e) { if (e.key === 'Enter' && cb.checked) finish(); }); });
    }
  }

  /* ------------------------------------------------------------------ Settings: Account and safety */
  function hideOldInfo(hide) {
    ['pfsName', 'pfsPhone'].forEach(function (id) { var i = document.getElementById(id), l = i && i.closest('label'); if (l) l.style.display = hide ? 'none' : ''; });
    var f = document.getElementById('pfsFamName'), row = f && f.closest('.pf-set-row2'); if (row) row.style.display = hide ? 'none' : '';
    var ph = document.getElementById('pfsPhone'), r2 = ph && ph.closest('.pf-set-row2');
    if (r2 && hide) { var age = r2.querySelector('#pfsAge'); if (age) r2.style.gridTemplateColumns = '1fr'; } else if (r2) r2.style.gridTemplateColumns = '';
  }

  function renderSettings() {
    var body = $('.pf-set-body'); if (!body) return;
    var sec = document.getElementById('scSetSec');
    if (!sec) {
      sec = el('section', 'pf-set-sec sc-scope'); sec.id = 'scSetSec';
      var card = $('.pf-me-card', body);
      if (card && card.nextSibling) body.insertBefore(sec, card.nextSibling); else body.insertBefore(sec, body.firstChild);
    }
    var a = acct;
    if (!a || !a.profile_complete) {
      sec.innerHTML = '<h3>Account and safety</h3>' +
        '<p class="pf-set-hint">Sign in to turn on safety alerts. If you send an emergency or self-harm message, or press SOS, our team gets an email and you get a one-tap message to your trusted person.</p>' +
        '<button type="button" class="pf-set-btn" id="scSetIn">Sign in with email</button>';
      sec.querySelector('#scSetIn').onclick = function () { if (typeof window.closeSettingsPanel === 'function') window.closeSettingsPanel(); var o = document.getElementById('pfSetOverlay'); if (o) o.hidden = true; document.documentElement.classList.remove('pf-set-open'); openGate(a ? 'about' : 'email'); };
      hideOldInfo(false);
      return;
    }
    sec.innerHTML = '<h3>Account and safety</h3>' +
      '<div class="sc-acc"><span class="sc-chip' + (a.alerts_consent ? '' : ' off') + '"><i></i>Safety alerts: ' + (a.alerts_consent ? 'On' : 'Off') + '</span><span class="sc-mail">' + esc(a.email) + '</span></div>' +
      '<label>Name<input id="scsName" autocomplete="name" value="' + esc(a.name) + '"></label>' +
      '<label>My phone<input id="scsPhone" type="tel" inputmode="tel" value="' + esc(a.phone) + '"></label>' +
      '<div class="pf-set-row2"><label>Trusted person<input id="scsFName" placeholder="Name" value="' + esc(a.family_name) + '"></label>' +
      '<label>Their phone<input id="scsFPhone" type="tel" inputmode="tel" placeholder="Phone" value="' + esc(a.family_phone) + '"></label></div>' +
      '<div class="sc-sw"><span><b>' + CONSENT_LEAD + '</b><span class="t">' + esc(CONSENT_TEXT) + '</span></span>' +
      '<button type="button" class="sc-switch" id="scsSwitch" role="switch" aria-checked="' + (a.alerts_consent ? 'true' : 'false') + '" aria-label="Safety alerts"></button></div>' +
      '<p class="sc-err" id="scsErr" role="alert" aria-live="assertive" style="margin:0 0 8px"></p>' +
      '<button type="button" class="sc-btn" id="scsSave">Save changes</button>' +
      '<div class="sc-foot"><button type="button" class="sc-link" id="scsTest">Send a test alert to the team</button>' +
      '<button type="button" class="sc-link" id="scsOut">Sign out</button><button type="button" class="sc-link danger" id="scsDel">Delete my account</button></div>';
    hideOldInfo(true);
    var $s = function (s) { return sec.querySelector(s); }, sw = $s('#scsSwitch');
    sw.onclick = function () { sw.setAttribute('aria-checked', sw.getAttribute('aria-checked') === 'true' ? 'false' : 'true'); };
    $s('#scsSave').onclick = function () {
      var btn = $s('#scsSave'); $s('#scsErr').textContent = ''; busy(btn, true, 'Saving');
      call('PUT', '/me', { name: $s('#scsName').value, phone: $s('#scsPhone').value, family_name: $s('#scsFName').value, family_phone: $s('#scsFPhone').value, alerts_consent: sw.getAttribute('aria-checked') === 'true' })
        .then(function (u) { setAcct(u); syncLocal(u); renderSettings(); toast(u.alerts_consent ? 'Saved. Safety alerts are on.' : 'Saved. Safety alerts are off.'); })
        .catch(function (e) { busy(btn, false); $s('#scsErr').textContent = e.message; });
    };
    $s('#scsTest').onclick = function () {
      var b = $s('#scsTest'); b.disabled = true;
      call('POST', '/alerts', { kind: 'test' }).then(function (r) {
        toast(r.notified ? 'Test alert sent. Please check the team inbox.' :
          r.reason === 'not_agreed' ? 'Turn safety alerts on and save first.' :
          r.reason === 'recent' ? 'A test was just sent. Please wait a few minutes.' :
          r.reason === 'no_admin_email' ? 'Saved, but no team email is set up on the server yet.' : 'The test could not be sent.');
      }).catch(function (e) { toast(e.message); }).then(function () { b.disabled = false; });
    };
    $s('#scsOut').onclick = function () {
      call('POST', '/auth/logout').catch(function () {}).then(function () { lsSet(TOKEN_KEY, null); setAcct(null); renderSettings(); toast('Signed out'); });
    };
    var del = $s('#scsDel'), armed = 0;
    del.onclick = function () {
      if (!armed) { armed = 1; del.textContent = 'Tap again to delete everything'; setTimeout(function () { armed = 0; if (del.isConnected) del.textContent = 'Delete my account'; }, 5000); return; }
      call('DELETE', '/me').then(function () { lsSet(TOKEN_KEY, null); setAcct(null);
        var l = jget('companion_emergency_contacts', []); if (Array.isArray(l)) jset('companion_emergency_contacts', l.filter(function (c) { return !(c && c.id === 'account-family'); }));
        renderSettings(); toast('Your account was deleted.'); }).catch(function (e) { toast(e.message); });
    };
  }

  /* ------------------------------------------------------------------ alerts */
  function queueAlert(kind) { jset(PEND_KEY, { kind: kind, t: Date.now() }); }
  function flushPending() {
    var p = jget(PEND_KEY, null); if (!p || !getToken()) return;
    lsSet(PEND_KEY, null);
    if (Date.now() - p.t < 3600000) sendAlert(p.kind, true);
  }
  function sendAlert(kind, quiet) {
    if (!getToken()) return Promise.resolve(null);
    return call('POST', '/alerts', { kind: kind }).catch(function (e) { if (e.network) queueAlert(kind); return null; });
  }
  window.addEventListener('online', flushPending);

  function hookAlerts() {
    var sos = document.getElementById('sosBtn');
    if (sos) sos.addEventListener('click', function () { sendAlert('sos'); });
    if (typeof window.showEmergencyPanel === 'function') {           // other ways of opening the SOS screen (voice, shortcut)
      var origSos = window.showEmergencyPanel;
      window.showEmergencyPanel = function () { sendAlert('sos'); return origSos.apply(this, arguments); };
    }
    if (typeof window.showCrisisPanel === 'function') {
      var origCrisis = window.showCrisisPanel;
      window.showCrisisPanel = function () {
        var already = !!document.getElementById('crisisOverlay');
        var out = origCrisis.apply(this, arguments);
        if (!already) sendAlert('self_harm').then(function (r) {
          var box = document.querySelector('#crisisOverlay .pf-welcome-box');
          if (r && r.notified && box && !box.querySelector('.sc-note')) box.appendChild(el('p', 'sc-note', 'The Smart Companion team has been emailed, as you agreed in Settings.'));
        });
        return out;
      };
    }
  }

  /* ------------------------------------------------------------------ start */
  function start() {
    hookAlerts();
    var tries = 0, t = setInterval(function () {                    // wait for the Settings panel from 29-settings-panel.js
      if ($('.pf-set-body') || ++tries > 40) { clearInterval(t); renderSettings(); if (acct && acct.profile_complete) syncLocal(acct); }
    }, 100);
    var skipped = false; try { skipped = sessionStorage.getItem(SKIP_KEY) === '1'; } catch (e) {}
    if (getToken()) {
      call('GET', '/me').then(function (u) {
        setAcct(u); syncLocal(u); renderSettings(); flushPending();
        if (!u.profile_complete) openGate('about');
      }).catch(function (e) {
        if (e.status === 401) { lsSet(TOKEN_KEY, null); setAcct(null); renderSettings(); if (!skipped) openGate('email'); }
        /* offline: keep working with the saved account */
      });
    } else if (!skipped) openGate('email');
  }
  window.SmartAccount = { open: function () { openGate(acct && !acct.profile_complete ? 'about' : 'email'); }, user: function () { return acct; }, alert: sendAlert };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();