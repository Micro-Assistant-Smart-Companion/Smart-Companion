/* 28-plain-chat.js  (replaces the older 28-plain-chat.js - load it AFTER 27-crisis-support.js)

   What it does
   - Short chat replies ("hi", "who are you", "my BP is 130/85") show as ONE plain bubble: no step cards, no Explore more.
   - Real answers ("what is a black hole") show as a plain bubble with short paragraphs, and Explore more comes back.
   - Live facts (Nifty, prices, weather) and caretaker/nanny help show the answer plus real search links.
   - "Ask ChatGPT / Ask Claude" buttons under answers, so a question that is too big for this assistant can be continued
     in the assistant the user prefers. Your question opens in a new tab; nothing is sent until the user clicks.
   - "hospitals near me" opens the existing nearby-hospitals search.
   If anything it needs is missing, it quietly does nothing, so it can never break the chat. */
(function () {
  'use strict';

  var PREF_KEY = 'sc_handoff_pref';            // 'chatgpt' | 'claude' | ''   (Settings can change it later)
  function getPref() { try { return localStorage.getItem(PREF_KEY) || ''; } catch (e) { return ''; } }
  function setPref(v) { try { localStorage.setItem(PREF_KEY, v); } catch (e) { /* private mode: ignore */ } }

  // ---- 1. remember what the last /decompose-task answer was ------------------------------------------------
  window.__scChat = false;
  window.__scLast = { data: null, goal: '' };
  var origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input, init) {
      var p = origFetch.apply(this, arguments);
      var url = '';
      try { url = typeof input === 'string' ? input : (input && input.url) || ''; } catch (e) {}
      if (url.indexOf('/decompose-task') === -1) return p;
      var goal = '';
      try { goal = JSON.parse((init && init.body) || '{}').goal || ''; } catch (e) {}
      return p.then(function (res) {
        try {
          var origJson = res.json.bind(res);
          res.json = function () {
            return origJson().then(function (d) {
              window.__scChat = !!(d && d.is_chat);
              window.__scLast = { data: d || null, goal: goal };
              return d;
            });
          };
        } catch (e) { /* leave the response as it is */ }
        return res;
      });
    };
  }

  // ---- 2. a little CSS, injected here so no extra file is needed --------------------------------------------
  var css = document.createElement('style');
  css.textContent =
    '.plain-chat-text p{margin:0 0 .75em;} .plain-chat-text p:last-child{margin-bottom:0;}' +
    '.plain-chat-text ul{margin:.2em 0 .75em 1.2em;padding:0;} .plain-chat-text li{margin:.25em 0;}' +
    '.sc-links,.sc-handoff{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:12px;}' +
    '.sc-links a,.sc-handoff a{font-size:13px;line-height:1;padding:9px 13px;border-radius:999px;text-decoration:none;' +
    'border:1px solid rgba(127,127,127,.4);color:inherit;background:rgba(127,127,127,.08);}' +
    '.sc-links a:hover,.sc-handoff a:hover{background:rgba(127,127,127,.2);}' +
    '.sc-handoff a.sc-pref{border-color:var(--accent,#7c5cff);box-shadow:0 0 0 1px var(--accent,#7c5cff) inset;}' +
    '.sc-handoff .sc-note{font-size:12px;opacity:.7;flex-basis:100%;margin-top:2px;}' +
    '.sc-handoff.sc-quiet{opacity:.75;} .sc-handoff.sc-quiet .sc-note{display:none;}';
  document.head.appendChild(css);

  // ---- 3. render text: paragraphs and "- " lists, never HTML -------------------------------------------------
  function renderText(container, text) {
    String(text || '').split(/\n{2,}/).forEach(function (block) {
      var lines = block.split('\n').filter(function (l) { return l.trim(); });
      if (!lines.length) return;
      if (lines.every(function (l) { return /^\s*-\s+/.test(l); })) {
        var ul = document.createElement('ul');
        lines.forEach(function (l) { var li = document.createElement('li'); li.textContent = l.replace(/^\s*-\s+/, ''); ul.appendChild(li); });
        container.appendChild(ul);
      } else {
        var p = document.createElement('p');
        p.textContent = lines.join(' ');
        container.appendChild(p);
      }
    });
  }

  function safeUrl(u) { return typeof u === 'string' && /^https:\/\//i.test(u); }

  function linkRow(links) {
    var row = document.createElement('div');
    row.className = 'sc-links';
    links.forEach(function (l) {
      if (!l || !safeUrl(l.url)) return;
      var a = document.createElement('a');
      a.href = l.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
      a.textContent = l.title || 'Open';
      row.appendChild(a);
    });
    return row.children.length ? row : null;
  }

  function handoffRow(goal, loud) {
    var q = String(goal || '').trim().slice(0, 1500);
    if (!q) return null;
    var row = document.createElement('div');
    row.className = 'sc-handoff' + (loud ? '' : ' sc-quiet');
    var pref = getPref();
    var items = [
      { id: 'chatgpt', label: 'Ask ChatGPT', url: 'https://chatgpt.com/?q=' + encodeURIComponent(q) },
      { id: 'claude',  label: 'Ask Claude',  url: 'https://claude.ai/new?q=' + encodeURIComponent(q) }
    ];
    if (pref === 'claude') items.reverse();
    items.forEach(function (it) {
      var a = document.createElement('a');
      a.href = it.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
      a.textContent = it.label;
      if (it.id === pref) a.className = 'sc-pref';
      a.addEventListener('click', function () { setPref(it.id); });
      row.appendChild(a);
    });
    var note = document.createElement('span');
    note.className = 'sc-note';
    note.textContent = 'Opens a new tab with your question. Check it before you send anything personal.';
    row.appendChild(note);
    return row;
  }

  // ---- 4. the plain bubble ------------------------------------------------------------------------------------
  var origBubble = window.addAssistantBubble;
  if (typeof origBubble === 'function') {
    window.addAssistantBubble = function (steps) {
      if (window.__scChat && steps && steps.length && !steps.some(function (s) { return s && s.clarify; })) {
        try {
          var feed = (typeof feedEl !== 'undefined' && feedEl) || document.getElementById('feed') || null;
          if (feed) {
            var last = window.__scLast || {}, d = last.data || {};
            var text = steps.map(function (s) { return (s && s.text) || ''; }).join('\n\n').trim();
            var div = document.createElement('div');
            div.className = 'msg assistant';
            var tag = document.createElement('div');
            tag.className = 'synthesis-header-tag';
            tag.innerHTML = '<span>Smart Companion</span>';
            div.appendChild(tag);
            var body = document.createElement('div');
            body.className = 'plain-chat-text';
            body.style.cssText = 'font-size:15px;line-height:1.6;';
            renderText(body, text);
            div.appendChild(body);
            if (typeof addSpeakButton === 'function') addSpeakButton(div, text);

            var lr = Array.isArray(d.links) ? linkRow(d.links) : null;
            if (lr) div.appendChild(lr);
            var kind = d.kind || '';
            if (!d.was_error && (kind === 'answer' || kind === 'live' || kind === 'service')) {
              var hr = handoffRow(last.goal, !!d.handoff);
              if (hr) div.appendChild(hr);
            }
            feed.appendChild(div);
            if (typeof scrollToBottom === 'function') scrollToBottom();

            // "hospitals near me" opens the nearby-hospitals search that already exists
            if (d.action === 'nearby_hospitals' && typeof searchNearbyByGeolocation === 'function') {
              setTimeout(function () { try { searchNearbyByGeolocation(); } catch (e) { console.warn(e); } }, 300);
            }
            return div;
          }
        } catch (e) { console.warn('plain chat bubble failed, using the normal one', e); }
      }
      return origBubble.apply(this, arguments);
    };
  }

  // ---- 5. Explore more: yes under real answers, no under small talk, live facts, services and hospitals ------
  var origResources = window.attachResources;
  if (typeof origResources === 'function') {
    window.attachResources = function () {
      if (window.__scChat) {
        var k = ((window.__scLast || {}).data || {}).kind || '';
        if (k !== 'answer') return;
      }
      return origResources.apply(this, arguments);
    };
  }

  // ---- 6. no "task done" celebration for a chat or an answer -----------------------------------------------------
  var origDone = window.celebrateTaskDone;
  if (typeof origDone === 'function') {
    window.celebrateTaskDone = function () {
      if (window.__scChat) return;
      return origDone.apply(this, arguments);
    };
  }
})();
