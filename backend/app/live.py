"""live.py - the parts of the assistant that look outside the model.

* live_answer(): web search, using the search tool built into Groq for gpt-oss models ({"type": "browser_search"}).
  The query is only what the user typed. Never put Health Log text or personal details into it.
* service_links(): safe search links for caretakers, nannies, maids and old age homes.
"""
import re
from typing import List, Optional
from urllib.parse import quote_plus

CITATION_RE = re.compile(r"【[^】]*】")             # inline citation marks that the search tool adds
HANDOFF_MARK = "[[HANDOFF]]"


def clean_text(text: str) -> str:
    """Removes citation marks, markdown stars and the handoff marker, and tidies blank lines."""
    t = CITATION_RE.sub("", text or "")
    t = t.replace(HANDOFF_MARK, "")
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"^[ \t]*#{1,6}[ \t]*", "", t, flags=re.M)
    t = re.sub(r"^[ \t]*[*•][ \t]+", "- ", t, flags=re.M)
    t = t.replace("`", "")
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def wants_handoff(text: str) -> bool:
    return HANDOFF_MARK in (text or "")


def live_answer(client, system_prompt: str, goal: str, max_tokens: int = 1500) -> Optional[str]:
    """One web-search call. Returns the answer text, or None if search is unavailable or found nothing."""
    try:
        resp = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": goal}],
            tools=[{"type": "browser_search"}],
            tool_choice="required",
            temperature=0.3,
            max_tokens=max_tokens,
            extra_body={"reasoning_effort": "low"},
        )
    except Exception as exc:                                   # search not enabled for this key, rate limit, network ...
        print(f"[live] web search failed: {type(exc).__name__}: {exc}")
        return None
    if not resp.choices:
        return None
    text = clean_text(resp.choices[0].message.content or "")
    return text or None


_PLACE = re.compile(r"\b(?:in|at|near|around)\s+([A-Za-z][A-Za-z .-]{2,30}?)(?:[?.!,]|\s+(?:for|to|who|which|that|please)\b|$)", re.I)
_NOT_PLACE = {"me", "my", "my area", "my home", "home", "the area", "our area", "here", "this area", "the city"}

_QUERY = {
    "patientcare": "home nursing and patient caretaker services",
    "childcare": "nanny and child care services",
    "domestic": "domestic help agency",
    "oldage": "old age homes",
}


def _place(goal: str) -> str:
    m = _PLACE.search(goal or "")
    if not m:
        return ""
    p = m.group(1).strip(" .-")
    return "" if p.lower() in _NOT_PLACE else p


def service_links(goal: str, kind: str) -> List[dict]:
    """Search links built here in code, so they are always real. The maps link uses the visitor's own location."""
    place = _place(goal)
    q = _QUERY.get(kind, _QUERY["patientcare"]) + (f" in {place}" if place else " near me")
    return [
        {"title": "Find them on Google Maps", "url": "https://www.google.com/maps/search/?api=1&query=" + quote_plus(q)},
        {"title": "Search the web", "url": "https://www.google.com/search?q=" + quote_plus(q)},
    ]
