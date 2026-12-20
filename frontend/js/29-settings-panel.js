(function () {
  'use strict';
  var sidebar = document.getElementById('sidebar');
  if (!sidebar || document.getElementById('pfSetOverlay')) return;

  function $(s, r) { return (r || document).querySelector(s); }
  function el(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function jget(k, f) { try { var v = JSON.parse(localStorage.getItem(k)); return v == null ? f : v; } catch (e) { return f; } }
  function jset(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  var GEAR = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="3"></circle><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"></path></svg>';
  function click(id) { var b = document.getElementById(id); if (b) b.click(); }

  var actionWrap = $('.sidebar-action-wrap', sidebar);
  var healthBtn = document.getElementById('healthLogBtn');
  if (healthBtn && actionWrap) { healthBtn.classList.add('pf-nav-main'); actionWrap.appendChild(healthBtn); }
  var toolsList = $('.tools-list', sidebar);
  if (toolsList && toolsList.closest('.nav-group')) toolsList.closest('.nav-group').classList.add('pf-hide');   // kept in the page, just hidden

  var footer = $('.sidebar-footer', sidebar);

  var bottom = el('div', 'pf-side-bottom');
  var setBtn = el('button', 'pf-me-chip',
    '<span class="pf-me-av" id="pfMeAv">S</span><span class="pf-me-txt"><span class="pf-me-name" id="pfMeName">My Settings</span><span class="pf-me-sub">Settings</span></span>' + GEAR);
  setBtn.type = 'button'; setBtn.id = 'openSettingsSide'; setBtn.setAttribute('aria-label', 'Open settings');
  bottom.appendChild(setBtn);
  sidebar.appendChild(bottom);

  /* ---------- 2. the Settings panel ---------- */
  var overlay = el('div', 'pf-set-overlay'); overlay.id = 'pfSetOverlay'; overlay.hidden = true;
  var panel = el('aside', 'pf-set-panel');
  panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-modal', 'true'); panel.setAttribute('aria-label', 'Settings'); panel.tabIndex = -1;
  panel.innerHTML =
    '<div class="pf-set-head"><h2>Settings</h2><button type="button" class="pf-set-close" id="pfSetClose" aria-label="Close settings">\u2715</button></div>' +
    '<div class="pf-set-body">' +
    '<div class="pf-me-card"><span class="pf-me-av" id="pfMeAv2">S</span><span class="pf-me-txt"><span class="pf-me-name" id="pfMeName2">Welcome</span><span class="pf-me-sub">Everything here is saved only on this device</span></span></div>' +

    '<section class="pf-set-sec"><h3>My information</h3>' +
    '<p class="pf-set-hint">Saved only on this device. The name, age and allergies also go on your doctor report.</p>' +
    '<label>Name<input id="pfsName" autocomplete="name"></label>' +
    '<div class="pf-set-row2"><label>Age<input id="pfsAge" inputmode="numeric"></label><label>My phone<input id="pfsPhone" type="tel" inputmode="tel"></label></div>' +
    '<label>Allergies (if any)<input id="pfsAllergy"></label>' +
    '<div class="pf-set-row2"><label>Family contact name<input id="pfsFamName"></label><label>Family contact phone<input id="pfsFamPhone" type="tel" inputmode="tel"></label></div>' +
    '<button type="button" class="pf-set-btn" id="pfsContacts">SOS contacts\u2026</button></section>' +

    '<section class="pf-set-sec" id="pfsDisplay"><h3>Display, text size and accessibility</h3></section>' +

    '<section class="pf-set-sec" id="pfsCamera"><h3>Camera</h3>' +
    '<p class="pf-set-hint">Choose the phone or laptop camera, or an IP camera on your network.</p></section>' +

    '<section class="pf-set-sec"><h3>More tools</h3><div class="pf-set-tools">' +
    '<button type="button" class="pf-set-btn" data-fwd="camVisionToolBtn">Vision and camera</button>' +
    '<button type="button" class="pf-set-btn" data-fwd="docToolBtn">Upload document</button>' +
    '<button type="button" class="pf-set-btn" data-fwd="viewBadgesBtn">Progress and badges</button></div></section>' +

    '<section class="pf-set-sec"><h3>Moving background</h3>' +
    '<p class="pf-set-hint">Turn it off on a slow phone or if it distracts you. The page reloads once.</p>' +
    '<button type="button" class="pf-set-btn" id="pfsSilk"></button></section>' +
    '</div>';
  overlay.appendChild(panel); document.body.appendChild(overlay);

  /* move the old footer (progress, text size, accessibility, theme, clear memory) into the panel.
     Moving the element itself means scripts that add buttons to it later still work. */
  var disp = panel.querySelector('#pfsDisplay');
  if (footer) disp.appendChild(footer);
  var cam = document.getElementById('camSourceSwitcher');
  var camSec = panel.querySelector('#pfsCamera');
  if (cam) camSec.appendChild(cam);
  var ipBtn = el('button', 'pf-set-btn', 'IP camera address and server\u2026'); ipBtn.type = 'button';
  ipBtn.onclick = function () { close(); click('btnIpSettings'); };
  camSec.appendChild(ipBtn);
  var oldGear = document.getElementById('btnIpSettings'); if (oldGear) oldGear.classList.add('pf-hide');

  /* profile: same storage key as the Health Log ("companion_profile"), plus phone and family contact */
  var P = 'companion_profile', U = 'companion_userinfo';
  function who() {
    var n = (jget(P, {}).name || '').trim(), ini = n ? n.charAt(0).toUpperCase() : 'S';
    [['pfMeAv', ini], ['pfMeAv2', ini]].forEach(function (a) { var e = document.getElementById(a[0]); if (e) e.textContent = a[1]; });
    var a = document.getElementById('pfMeName'), b = document.getElementById('pfMeName2');
    if (a) a.textContent = n || 'My Settings'; if (b) b.textContent = n || 'Welcome';
  }
  function fill() {
    who();
    var p = jget(P, {}), u = jget(U, {});
    panel.querySelector('#pfsName').value = p.name || '';
    panel.querySelector('#pfsAge').value = p.age || '';
    panel.querySelector('#pfsAllergy').value = p.allergies || '';
    panel.querySelector('#pfsPhone').value = u.phone || '';
    panel.querySelector('#pfsFamName').value = u.familyName || '';
    panel.querySelector('#pfsFamPhone').value = u.familyPhone || '';
  }
  function save() {
    var p = jget(P, {}); p.name = panel.querySelector('#pfsName').value.trim(); p.age = panel.querySelector('#pfsAge').value.trim(); p.allergies = panel.querySelector('#pfsAllergy').value.trim();
    jset(P, p);
    who(); jset(U, { phone: panel.querySelector('#pfsPhone').value.trim(), familyName: panel.querySelector('#pfsFamName').value.trim(), familyPhone: panel.querySelector('#pfsFamPhone').value.trim() });
  }
  ['#pfsName', '#pfsAge', '#pfsAllergy', '#pfsPhone', '#pfsFamName', '#pfsFamPhone'].forEach(function (s) { panel.querySelector(s).addEventListener('input', save); });
  panel.querySelector('#pfsContacts').onclick = function () {
    close();
    if (document.getElementById('emergencyContactsBtn')) click('emergencyContactsBtn');
    else if (typeof window.showEmergencyContactsModal === 'function') window.showEmergencyContactsModal();
  };
  panel.querySelectorAll('[data-fwd]').forEach(function (b) { b.onclick = function () { click(b.getAttribute('data-fwd')); }; });

  var silkOn = true; try { silkOn = localStorage.getItem('companion_silk') !== 'off'; } catch (e) {}
  var silkBtn = panel.querySelector('#pfsSilk');
  silkBtn.textContent = silkOn ? 'Moving background: On (tap to turn off)' : 'Moving background: Off (tap to turn on)';
  silkBtn.onclick = function () { if (window.SilkBackground) window.SilkBackground.set(!silkOn); else { try { localStorage.setItem('companion_silk', silkOn ? 'off' : 'on'); } catch (e) {} location.reload(); } };

  /* ---------- 3. open and close ---------- */
  var lastFocus = null;
  function open() {
    if (typeof window.toggleSidebar === 'function') window.toggleSidebar(false);
    lastFocus = document.activeElement; fill(); overlay.hidden = false; document.documentElement.classList.add('pf-set-open'); panel.focus();
  }
  function close() { overlay.hidden = true; document.documentElement.classList.remove('pf-set-open'); if (lastFocus && lastFocus.focus) lastFocus.focus(); }
  setBtn.onclick = open;
  panel.querySelector('#pfSetClose').onclick = close;
  overlay.addEventListener('mousedown', function (e) { if (e.target === overlay) close(); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !overlay.hidden) close(); });

  /* gear button in the top bar */
  var right = $('.topbar-right');
  if (right) {
    var g = el('button', 'topbar-icon-btn pf-gear', GEAR); g.type = 'button'; g.id = 'openSettingsTop'; g.title = 'Settings'; g.setAttribute('aria-label', 'Settings');
    g.onclick = open;
    var sos = document.getElementById('sosBtn'); right.insertBefore(g, sos || null);
  }
  who();
  window.openSettingsPanel = open;
})();
