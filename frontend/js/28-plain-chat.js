/* 28-plain-chat.js
   Plain chat replies. When the backend says a message needs no steps (a greeting, "who are you",
   "my BP is 130/85 today", a simple question), the page shows ONE short chat bubble:
   no numbered step cards, no "Next step" button, no confetti and no "Explore more".
   Real tasks and explanations are not touched. Load this AFTER 27-crisis-support.js.
   If anything it needs is missing it quietly does nothing, so it can never break the chat. */
(function () {
  'use strict';

  // 1. Remember whether the latest /decompose-task answer was a plain chat reply.
  window.__scChat = false;
  var origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input) {
      var p = origFetch.apply(this, arguments);
      var url = '';
      try { url = typeof input === 'string' ? input : (input && input.url) || ''; } catch (e) {}
      if (url.indexOf('/decompose-task') === -1) return p;
      return p.then(function (res) {
        try {
          var origJson = res.json.bind(res);
          res.json = function () {
            return origJson().then(function (d) {
              window.__scChat = !!(d && d.is_chat);
              return d;
            });
          };
        } catch (e) { /* leave the response as it is */ }
        return res;
      });
    };
  }

  // 2. Show a plain chat bubble instead of step cards.
  var origBubble = window.addAssistantBubble;
  if (typeof origBubble === 'function') {
    window.addAssistantBubble = function (steps) {
      if (window.__scChat && steps && steps.length && !steps.some(function (s) { return s && s.clarify; })) {
        try {
          var feed = (typeof feedEl !== 'undefined' && feedEl) || document.getElementById('feed') || null;
          if (feed) {
            var text = steps.map(function (s) { return (s && s.text) || ''; }).join(' ').trim();
            var div = document.createElement('div');
            div.className = 'msg assistant';
            var tag = document.createElement('div');
            tag.className = 'synthesis-header-tag';
            tag.innerHTML = '<span>Smart Companion</span>';
            div.appendChild(tag);
            var body = document.createElement('div');
            body.className = 'plain-chat-text';
            body.style.cssText = 'font-size:15px;line-height:1.55;white-space:pre-wrap;';
            body.textContent = text;
            div.appendChild(body);
            if (typeof addSpeakButton === 'function') addSpeakButton(div, text);
            feed.appendChild(div);
            if (typeof scrollToBottom === 'function') scrollToBottom();
            return div;
          }
        } catch (e) { console.warn('plain chat bubble failed, using the normal one', e); }
      }
      return origBubble.apply(this, arguments);
    };
  }

  // 3. No "Explore more" under a chat reply.
  var origResources = window.attachResources;
  if (typeof origResources === 'function') {
    window.attachResources = function () {
      if (window.__scChat) return;
      return origResources.apply(this, arguments);
    };
  }

  // 4. No "task done" celebration for a chat reply.
  var origDone = window.celebrateTaskDone;
  if (typeof origDone === 'function') {
    window.celebrateTaskDone = function () {
      if (window.__scChat) return;
      return origDone.apply(this, arguments);
    };
  }
})();
