import os
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from groq import Groq, RateLimitError
from app.prompts.builder import build_system_prompt
from app.prompts.base import BASE_SYSTEM_PROMPT
from app.prompts import answer as P
from app import intent, live

from pathlib import Path
from urllib.parse import quote_plus
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")

api_key = os.environ.get("GROQ_API_KEY", "")
client = Groq(api_key=api_key or "gsk_placeholder_key")


def extract_json(raw_text: str) -> Optional[dict]:
    """Leniently extract and parse JSON from model output."""
    if not raw_text:
        return None

    text = raw_text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None

    return None


def _history_text(history: List[Dict[str, str]], turns: int = 8, per_turn: int = 1200, total: int = 4500) -> str:
    """The recent conversation, newest last. Assistant steps already carry their numbers ("Step 2: ...")."""
    rows = []
    for t in (history or [])[-turns:]:
        who = "User" if t.get("role") == "user" else "Assistant"
        rows.append(f"{who}: {str(t.get('content', ''))[:per_turn]}")
    text = "\n".join(rows)
    return text[-total:] if len(text) > total else text


def build_followup_user_message(goal: str, max_steps: int, history: List[Dict[str, str]]) -> str:
    """A question about what was already said ("explain step 2", "the seed you mentioned, in Bengali")."""
    return (
        f"Here is the conversation so far. The steps you gave earlier are numbered (\"Step 2: ...\").\n"
        f"{_history_text(history)}\n\n"
        f"The user is now asking a FOLLOW-UP about what you already said. Answer it from the conversation above:\n"
        f'- If they name a step ("step 2", "the third step", "second one"), talk about exactly that step.\n'
        f"- If they ask you to repeat a step, say it again in simple words.\n"
        f'- If they ask about a word, ingredient or idea you mentioned (for example "the seed you mentioned"), '
        f"name it and explain it simply, using that step.\n"
        f'- If they ask for a particular language ("in Bengali", "in Hindi"), write the answer in that language '
        f"(Hindi in Devanagari, Bengali in Bengali script). Otherwise keep the language you were told to use.\n"
        f'- Do NOT give new task steps, do NOT start the task over, and do NOT include a "time" field.\n'
        f"- Keep it short: at most {max_steps} small parts, one point per part.\n\n"
        f'Respond with ONLY raw JSON in this exact shape: '
        f'{{"steps": [{{"step": 1, "text": "..."}}], "is_final": true, "followup": true}}\n\n'
        f'Follow-up: "{goal}"'
    )


def build_task_user_message(
    goal: str,
    max_steps: int = 3,
    completed_steps: Optional[List[str]] = None,
    history: Optional[List[Dict[str, str]]] = None,
    followup: bool = False,
) -> str:
    """Build the dynamic user-turn message containing goal, history, and progress state."""
    history = history or []
    completed_steps = completed_steps or []
    if followup and history:
        return build_followup_user_message(goal, max_steps, history)

    history_block = ""
    if history:
        turns = _history_text(history, turns=6)
        history_block = (
            f'Conversation so far (earlier steps are numbered, like "Step 2: ..."):\n{turns}\n\n'
            f"If the new input below is a follow-up question about something already said above "
            f'(e.g. "what did you mean by step 2", "why do we do that", "can you explain that more") — '
            f'answer it directly using that context in plain terms, and set "is_final" to true.\n'
            f"Otherwise treat the input below as a new goal or question, ignoring the history for "
            f"step numbering purposes.\n\n"
        )

    if completed_steps:
        recent_limit = 5
        recent = completed_steps[-recent_limit:]
        older_count = len(completed_steps) - len(recent)
        total_so_far = len(completed_steps)

        done_text = "\n".join(f"- {s}" for s in recent)
        older_note = f"(plus {older_count} earlier steps already done)\n" if older_count > 0 else ""

        progress = (
            f"Already completed ({total_so_far} steps given so far for this goal):\n"
            f"{older_note}{done_text}\n\n"
            f"Give the NEXT {max_steps} steps, continuing forward from here.\n"
            f'Set "is_final" to true ONLY when the last step you give is itself the final action of the task '
            f"(for example the dish is served). If more work remains after your steps, \"is_final\" must be false.\n"
            f"NEVER restart the task from the beginning or repeat earlier stages already listed above.\n"
            f"If this is a finite task and it is now naturally complete, "
            f'set "is_final" to true instead of inventing more steps.\n'
            f"If you cannot think of a truly NEW, meaningfully different next action and would otherwise just "
            f'reword or repeat earlier steps, set "is_final" to true and return an empty "steps" list.'
        )
    else:
        progress = (
            f"First decide what the input is. If it is only a greeting, small talk, a question about you, "
            f"or something the user is telling you about their day or health, "
            f'reply with the CHAT REPLY shape from your instructions ("chat": true, one or two short '
            f"friendly sentences, no steps, no time).\n"
            f"Otherwise give the FIRST {max_steps} steps to start this goal. Do not summarize the whole task.\n"
            f'These are only the opening steps, so for a multi-stage task "is_final" MUST be false. '
            f'Use true only if the whole task is truly finished within these {max_steps} steps.'
        )

    return (
        f"{history_block}"
        f"Input Goal/Question: \"{goal}\"\n\n"
        f"{progress}\n\n"
        f"Remember: Respond with ONLY valid raw JSON."
    )


def build_prompt(
    goal: str,
    reading_level: str = "simple",
    max_steps: int = 3,
    tone: str = "encouraging",
    completed_steps: Optional[List[str]] = None,
    history: Optional[List[Dict[str, str]]] = None,
    session_note: str = "",
    language: str = "en",
    followup: bool = False,
) -> str:
    """Compose the full monolithic prompt string for backward compatibility."""
    system_prompt = build_system_prompt(
        mode="task",
        context={
            "reading_level": reading_level,
            "tone": tone,
            "language": language,
            "session_note": session_note,
        },
    )
    user_prompt = build_task_user_message(
        goal=goal,
        max_steps=max_steps,
        completed_steps=completed_steps,
        history=history,
        followup=followup,
    )
    return f"{system_prompt}\n\n---\n\n{user_prompt}"


def _normalize_chat_reply(parsed: Optional[dict]) -> Optional[dict]:
    """Accept {"reply": "..."} / {"chat": true, "text": "..."} as well as the steps shape for a chat answer."""
    if not isinstance(parsed, dict) or "steps" in parsed:
        return parsed
    reply = parsed.get("reply") or parsed.get("text") or parsed.get("answer")
    if isinstance(reply, str) and reply.strip():
        return {"steps": [{"step": 1, "text": reply.strip()}], "is_final": True, "chat": True}
    return parsed


# ---------------------------------------------------------------------------------------------------------------
# Plain-text modes: chat, answer, live (web search), service (caretakers ...), hospitals, clarify
# ---------------------------------------------------------------------------------------------------------------
TEMPERATURE = {"chat": 0.85, "answer": 0.65, "service": 0.5, "support": 0.9}      # higher = more varied wording
TOKENS = {"chat": 800, "answer": 2200, "service": 1500, "support": 2500}          # the model "thinks" first, so leave room
# How hard the model thinks before it writes. "low" is fast and cheap but gives thin answers; "medium" is much closer to
# what you see when you use the model directly. Override per kind in .env, for example SC_EFFORT_SUPPORT=high
EFFORT = {"chat": "low", "answer": "medium", "service": "medium", "support": "medium"}
DEFAULT_MODEL = "openai/gpt-oss-20b"                                                # SC_MODEL in .env changes it for everything,
                                                                                    # SC_MODEL_SUPPORT (etc.) for one kind only

HOSPITAL_TEXT = {
    "en": "I'll show hospitals near you. Please allow location access when your browser asks.",
    "hi": "मैं आपके पास के अस्पताल दिखाता हूँ। जब ब्राउज़र लोकेशन माँगे तो अनुमति दे दीजिए।",
    "bn": "আপনার কাছের হাসপাতালগুলো দেখাচ্ছি। ব্রাউজার লোকেশন চাইলে অনুমতি দিন।",
}
CLARIFY_TEXT = {
    "en": "Which concept would you like me to explain? Type it and I'll keep it simple.",
    "hi": "आप किस विषय को समझना चाहते हैं? उसे लिखिए, मैं आसान शब्दों में समझाऊँगा।",
    "bn": "কোন বিষয়টি বুঝতে চান? লিখুন, আমি সহজ ভাষায় বুঝিয়ে দেব।",
}
BUSY_TEXT = "I'm getting a lot of requests right now. Please wait about 10 seconds and ask again."
STUCK_TEXT = "Sorry, I got a bit stuck there - could you try asking that again?"


def _plain_result(text: str, kind: str, followup: bool = False, handoff: bool = False,
                  links: Optional[list] = None, action: str = "", was_error: bool = False) -> dict:
    out = {
        "steps": [{"step": 1, "text": text}],
        "is_final": True,
        "is_chat": True,
        "is_followup": bool(followup),
        "kind": kind,
        "handoff": bool(handoff),
        "links": links or [],
        "action": action,
    }
    if was_error:
        out["was_error"] = True
    return out


def _lang_line(language: str) -> str:
    return f"LANGUAGE: write the whole reply in {P.LANG_NAMES.get(language, 'English')}. Keep names of people in English letters."


def _system_for(kind: str, domain: str, language: str, session_note: str = "") -> str:
    parts = [BASE_SYSTEM_PROMPT]
    if kind == "chat":
        parts.append(P.CHAT_PROMPT)
    elif kind == "answer":
        parts += [P.ANSWER_PROMPT, P.DOMAIN_STYLE.get(domain, P.DOMAIN_STYLE["general"])]
    elif kind == "live":
        parts.append(P.LIVE_PROMPT)
    elif kind == "service":
        parts += [P.SERVICE_PROMPT, P.DOMAIN_STYLE["patient"]]
    elif kind == "support":
        parts.append(P.SUPPORT_PROMPT)
    if session_note and kind in ("answer", "chat", "support"):
        parts.append(f"SESSION NOTE: {session_note[:500]}")
    parts.append(_lang_line(language))
    return "\n\n".join(parts)


def _user_for(goal: str, history: List[Dict[str, str]], continuing: bool) -> str:
    prev = intent.last_assistant_text(history)
    lines = []
    if history:
        lines.append("Conversation so far (newest last):\n" + _history_text(history, turns=6, per_turn=900, total=3000))
    if prev:
        opener = " ".join(prev.split()[:6])
        lines.append(f'Your previous reply began with "{opener}". Begin this reply differently.')
    if continuing:
        lines.append("The user wants you to CONTINUE your last reply: add new, useful detail. Do not repeat what you already said.")
    lines.append(f"User message: {goal}")
    return "\n\n".join(lines)


def _run_plain(kind: str, goal: str, domain: str, language: str, history: List[Dict[str, str]],
               session_note: str, continuing: bool, followup: bool) -> dict:
    """Chat, answer, live and service replies. Always returns a result, never raises."""
    # ---- no AI needed
    if kind == "hospitals":
        return _plain_result(HOSPITAL_TEXT.get(language, HOSPITAL_TEXT["en"]), "hospitals", action="nearby_hospitals")
    if kind == "clarify":
        return {"steps": [{"step": 1, "text": CLARIFY_TEXT.get(language, CLARIFY_TEXT["en"]), "clarify": True}],
                "is_final": False, "kind": "clarify"}

    system = _system_for(kind, domain, language, session_note)
    links: list = []

    # ---- live facts: web search, with an honest fallback
    if kind == "live":
        text = live.live_answer(client, system, goal)
        if text:
            return _plain_result(text, "live", handoff=True)
        fallback = ("I can't look up live information right now, so I won't guess a figure. "
                    "A bigger assistant with web access can check it for you.")
        return _plain_result(fallback, "live", handoff=True, links=[{
            "title": "Search the web", "url": "https://www.google.com/search?q=" + quote_plus(goal[:200])}])

    if kind == "service":
        links = live.service_links(goal, intent.service_kind(goal))

    try:
        raw, elapsed = _call_model(
            [{"role": "system", "content": system}, {"role": "user", "content": _user_for(goal, history, continuing)}],
            temperature=TEMPERATURE.get(kind, 0.6), max_tokens=TOKENS.get(kind, 1000),
            effort=os.getenv("SC_EFFORT_" + kind.upper()) or EFFORT.get(kind, "low"),
            model=os.getenv("SC_MODEL_" + kind.upper()) or None)
    except RateLimited:
        # a bigger model (SC_MODEL_<KIND>) has smaller free limits: fall back to the default model once before giving up
        if not os.getenv("SC_MODEL_" + kind.upper()):
            return _plain_result(BUSY_TEXT, kind, followup=followup, was_error=True)
        try:
            raw, elapsed = _call_model(
                [{"role": "system", "content": system}, {"role": "user", "content": _user_for(goal, history, continuing)}],
                temperature=TEMPERATURE.get(kind, 0.6), max_tokens=TOKENS.get(kind, 1000), effort="medium", model=None)
            print(f"[fallback] {kind}: the bigger model was rate limited, answered with {os.getenv('SC_MODEL') or DEFAULT_MODEL}")
        except RateLimited:
            return _plain_result(BUSY_TEXT, kind, followup=followup, was_error=True)
    print(f"[timing] {kind} reply took {elapsed:.2f}s")

    text = live.clean_text(raw)
    if not text:
        # "high" thinking can use up every token before the answer starts. Try once more, quick and with more room.
        try:
            raw, _ = _call_model(
                [{"role": "system", "content": system}, {"role": "user", "content": _user_for(goal, history, continuing)}],
                temperature=TEMPERATURE.get(kind, 0.6), max_tokens=TOKENS.get(kind, 1000) + 1200, effort="low", model=None)
            text = live.clean_text(raw)
            print(f"[retry] {kind} came back empty, second try at low effort -> {'ok' if text else 'empty again'}")
        except RateLimited:
            return _plain_result(BUSY_TEXT, kind, followup=followup, was_error=True)
    # The model sometimes answers in JSON anyway ({"steps":[...]} or {"reply": ...}); take the words out of it.
    if text.startswith("{"):
        parsed = _normalize_chat_reply(extract_json(text))
        if isinstance(parsed, dict) and isinstance(parsed.get("steps"), list):
            text = " ".join(str(s.get("text", "")) if isinstance(s, dict) else str(s) for s in parsed["steps"]).strip()
    if not text:
        return _plain_result(STUCK_TEXT, kind, followup=followup, was_error=True)
    if kind == "support":
        text = shuffle_quiz_options(text)
    return _plain_result(text, kind, followup=followup, handoff=live.wants_handoff(raw) or kind == "service", links=links)


import random


def shuffle_quiz_options(text: str) -> str:
    """The model tends to put the right quiz answer first every time. If a reply ends a quiz question (3 to 5 '- ' options and
    'your turn'), shuffle the options here. The next turn reads the shuffled text back from the chat history, so marking stays right."""
    if "your turn" not in text.lower():
        return text
    lines = text.split("\n")
    best = None
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("- "):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith("- "):
                j += 1
            if 3 <= j - i <= 5:
                best = (i, j)
            i = j
        else:
            i += 1
    if not best:
        return text
    a, b = best
    block = lines[a:b]
    shuffled = block[:]
    for _ in range(4):
        random.shuffle(shuffled)
        if shuffled != block:
            break
    return "\n".join(lines[:a] + shuffled + lines[b:])


class RateLimited(Exception):
    """Groq API rate limit encountered."""


def _call_model(prompt_or_messages: Any, temperature: float = 0.4, max_tokens: int = 700,
                effort: Optional[str] = None, model: Optional[str] = None) -> Tuple[str, float]:
    """Invoke the Groq chat completions API with retries on rate limits."""
    if isinstance(prompt_or_messages, list):
        messages = prompt_or_messages
    else:
        messages = [{"role": "user", "content": str(prompt_or_messages)}]

    start = time.time()
    response = None
    for attempt in range(2):
        try:
            response = client.chat.completions.create(
                model=model or os.getenv("SC_MODEL") or DEFAULT_MODEL,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_body={"reasoning_effort": effort or os.getenv("SC_EFFORT") or "low"},
            )
            break
        except RateLimitError as exc:
            m = re.search(r"try again in ([\d.]+)s", str(exc))
            wait = float(m.group(1)) + 0.5 if m else 8
            if attempt == 1 or wait > 15:
                raise RateLimited() from exc
            print(f"[rate limit] waiting {wait:.1f}s then trying once more")
            time.sleep(wait)

    elapsed = time.time() - start
    if response is None or not response.choices:
        return "", elapsed

    raw_text = (response.choices[0].message.content or "").strip()
    return raw_text, elapsed


def decompose_task(
    goal: str,
    reading_level: str = "simple",
    max_steps: int = 3,
    tone: str = "encouraging",
    completed_steps: Optional[List[str]] = None,
    history: Optional[List[Dict[str, str]]] = None,
    session_note: str = "",
    language: str = "en",
    followup: bool = False,
) -> dict:
    """Decompose a goal or answer a question using modular system prompts."""
    completed_steps = completed_steps or []
    history = history or []

    # --- decide what kind of message this is (rules, no AI call) ---
    # In the middle of a task ("Next step" pressed) nothing changes: the old step logic below handles it.
    if not completed_steps:
        route = intent.classify(goal, history, session_note, followup)
        kind = route["kind"]
        print(f"[route] kind={kind} domain={route['domain']}")
        if kind == "followup_steps":
            followup = True                           # a question about the numbered steps: old follow-up logic
        elif kind in ("chat", "answer", "live", "service", "hospitals", "clarify", "support"):
            return _run_plain(kind, goal, route["domain"], language, history, session_note,
                              continuing=bool(route.get("continue")), followup=bool(followup or route.get("continue")))

    system_prompt = build_system_prompt(
        mode="task",
        context={
            "reading_level": reading_level,
            "tone": tone,
            "language": language,
            "session_note": session_note,
        },
    )
    user_message = build_task_user_message(
        goal=goal,
        max_steps=max_steps,
        completed_steps=completed_steps,
        history=history,
        followup=followup,
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    try:
        raw_text, elapsed = _call_model(messages)
    except RateLimited:
        return {
            "steps": [{"step": 1, "text": "I'm getting a lot of requests right now. Please wait about 10 seconds and ask again."}],
            "is_final": True,
            "was_error": True,
        }

    parsed = _normalize_chat_reply(extract_json(raw_text))
    print(f"[timing] LLM response took {elapsed:.2f}s (history_turns={len(history)}, completed_steps={len(completed_steps)})")

    if parsed is None or "steps" not in parsed:
        print("[warning] Model did not return steps - retrying without conversation history")
        clean_user_message = build_task_user_message(
            goal=goal,
            max_steps=max_steps,
            completed_steps=completed_steps,
            history=history if followup else None,      # a follow-up cannot be answered without the history
            followup=followup,
        )
        clean_messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": clean_user_message},
        ]
        try:
            raw_text, elapsed = _call_model(clean_messages)
        except RateLimited:
            raw_text, elapsed = "", 0
        parsed = _normalize_chat_reply(extract_json(raw_text))
        print(f"[timing] Retry took {elapsed:.2f}s")

    if (parsed is None or "steps" not in parsed) and raw_text.strip() and not raw_text.strip().startswith(("{", "[")):
        print("[fix] the model answered in plain words instead of JSON - showing its words")
        return _plain_result(live.clean_text(raw_text), "answer", followup=followup, handoff=live.wants_handoff(raw_text))

    if parsed is None or "steps" not in parsed or not isinstance(parsed.get("steps"), list):
        parsed = {
            "steps": [{"step": 1, "text": "Sorry, I got a bit stuck there - could you try asking that again?"}],
            "is_final": True,
            "was_error": True,
        }

    steps = parsed.get("steps", [])

    # A plain chat answer (greeting, "who are you", "my BP is 130/85 today"): one short line, no step cards,
    # no "next steps" button, no Explore more. Only for a brand-new message, never in the middle of a task.
    if parsed.get("chat") and not followup and not completed_steps and not parsed.get("was_error"):
        text = ""
        for s in steps:
            if isinstance(s, dict) and str(s.get("text", "")).strip():
                text = str(s["text"]).strip()
                break
            if isinstance(s, str) and s.strip():
                text = s.strip()
                break
        if text:
            return _plain_result(text, "chat")

    parsed["is_followup"] = bool(followup or parsed.get("followup"))
    if parsed["is_followup"]:
        parsed["is_final"] = True            # an answer to a question never shows the "next steps" button

    # Validate and normalize step format
    valid_steps = []
    for idx, s in enumerate(steps):
        if isinstance(s, dict) and "text" in s:
            s["step"] = idx + 1
            valid_steps.append(s)
        elif isinstance(s, str) and s.strip():
            valid_steps.append({"step": idx + 1, "text": s.strip()})
    parsed["steps"] = valid_steps
    steps = valid_steps

    if len(steps) > max_steps:
        print(f"[warning] Model returned {len(steps)} steps, expected {max_steps} - trimming")
        parsed["steps"] = steps[:max_steps]
        parsed["is_final"] = False
        steps = parsed["steps"]

    # First batch with duration estimates shouldn't prematurely mark finite multi-stage task as finished
    if (
        not parsed["is_followup"]
        and not completed_steps
        and len(steps) >= max_steps
        and parsed.get("is_final")
        and any(isinstance(x, dict) and x.get("time") for x in steps)
        and not any(isinstance(x, dict) and x.get("clarify") for x in steps)
    ):
        print("[fix] first batch was marked final although it is a task with time per step - keeping open")
        parsed["is_final"] = False

    if not parsed["is_followup"] and completed_steps and steps and _looks_repetitive(steps, completed_steps):
        print("[warning] New steps look like a repeat of earlier ones - marking task complete instead")
        parsed["steps"] = []
        parsed["is_final"] = True

    return parsed


def _looks_repetitive(new_steps: list, completed_steps: list, threshold: float = 0.55) -> bool:
    """Rough word-overlap check to detect and avoid repetitive step loops."""
    completed_words = set(" ".join(completed_steps).lower().split())
    if not completed_words:
        return False

    overlaps = []
    for step in new_steps:
        if not isinstance(step, dict):
            continue
        step_words = set(str(step.get("text", "")).lower().split())
        if not step_words:
            continue
        overlap = len(step_words & completed_words) / len(step_words)
        overlaps.append(overlap)

    if not overlaps:
        return False
    return (sum(overlaps) / len(overlaps)) >= threshold