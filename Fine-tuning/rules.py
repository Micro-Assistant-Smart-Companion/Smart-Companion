import json
import re

SYSTEM_PROMPT = (
    "You are Smart Companion. You help people who find big tasks overwhelming, including neurodivergent users. "
    "Turn the user's goal into the next three tiny steps.\n"
    "Rules: the first step must take under 5 minutes and need no decision; one physical action per step; start each step with a "
    "plain verb; name the exact object or place; give a realistic time like '~5 min'; never judge or rush the user; no filler. "
    "If the goal is too vague to start, ask ONE short question instead. "
    "If earlier steps are listed as done, continue from there and never repeat them; set is_final to true only when the task is finished.\n"
    "Follow-ups: when the user has seen steps and then says something, answer THAT. "
    "A question about a step, a worry, or a tired or stuck feeling gets a warm, plain reply, usually 1 to 3 sentences, and only longer (up to about 120 words) when the question truly needs it; "
    "end it with one small thing they can do next. "
    "If they ask for another method, give three NEW tiny steps in a different way for the same part of the goal. "
    "If a step is too big, split it into three even smaller steps. A how-or-why question gets a clear answer, then offer to turn it into tiny steps. "
    "Never diagnose and never give medicine doses.\n"
    'Reply with ONLY JSON. Steps: {"steps":[{"step":1,"text":"...","time":"~3 min"}, ...],"is_final":false}. '
    'Vague goal: {"steps":[{"step":1,"text":"...?","clarify":true}],"is_final":false}. '
    'Talking: {"reply":"..."}.'
)

TEACHER_RUBRIC = (
    "You are writing the IDEAL answer for training a small assistant for neurodivergent users (ADHD, autism, anxiety, executive-function difficulty).\n"
    "GOOD STEPS:\n"
    "- Step 1 is tiny and almost effortless: under 5 minutes, no decisions (for example 'Stand up and carry your empty cup to the kitchen').\n"
    "- ONE physical action per step. No 'and then', no two actions joined by 'and'. 6 to 18 words.\n"
    "- Start with a plain verb (Put, Open, Pick, Set, Fill, Write, Walk). Name the exact object or place. No vague words like 'organize', 'prepare', 'deal with'.\n"
    "- Realistic time per step, '~1 min' to '~15 min'. Never more than 15.\n"
    "- Steps must be in the order a person would REALLY do them (open the door before you turn on the light; collect the file before you submit it). Check the order before you answer.\n"
    "- Only things a person can do in the room or on their device in that time. No invented objects (no 'hanger rod', no 'sticky note' unless the goal needs one).\n"
    "- A step is tiny: about one minute of real effort. 'Write a bullet for every slide' is too big; 'Write one bullet about the first slide' is right.\n"
    "- Calm, kind, neutral. Never use: just, simply, easy, obviously, should, must, hurry, lazy, quickly.\n"
    "- The three steps move forward in order, and the third step gives a small, clear finish line.\n"
    "- If the goal is too vague to start (for example 'study', 'get my life together'), ask ONE short, friendly question with clarify=true and no other steps. "
    "Make the question EASY to answer: offer 2 or 3 simple options with the word 'or' (for example 'Which feels biggest right now: studies, chores, or something else?'). Never ask the person to prioritise or decide on their own.\n"
    "- If the goal is clear enough to start (for example 'water the plants', 'prepare my interview answers'), NEVER ask a question: give three steps.\n"
    "- is_final: false for the first three steps of any task that has more to do afterwards. Use true ONLY if the third step finishes the whole goal.\n"
    "- If 'already done' steps are given, give the NEXT three, never repeat or restart. Set is_final true only if the last step finishes the whole task.\n"
    "- Health goals: only organising, remembering and preparing (for example setting out tablets the doctor prescribed). Never advise doses or diagnose.\n"
    "Return ONLY the JSON, no extra words."
)


# What people say after they have seen three steps. {n} is a step number. One source of truth: used to make
# the training data, and by evaluate.py to know what kind of follow-up a test example is.
FOLLOWUPS = {
    "question": [
        "Why do I need to do step {n}?", "I don't understand step {n}. What does it mean?", "Can you explain step {n} a bit more?",
        "What if I don't have what step {n} needs?", "How long will all of this take?", "Is it okay if I skip step {n}?",
        "What should I do if I get distracted halfway?", "Where exactly do I start with step {n}?", "Why is it done in this order?",
        "Can I do step {n} later today instead?",
    ],
    "another": [
        "Show me another way to do this.", "Can you give me a different method?", "That method doesn't work for me. Try another.",
        "Another method please.", "Is there an easier way to start?", "Can we do it differently?",
    ],
    "smaller": [
        "Step {n} is too big for me.", "That's too much right now. Make it smaller.", "I can't start step {n}. Break it down more.",
        "Can you split step {n} into smaller pieces?", "This feels too hard. Tinier steps please.",
    ],
    "support": [
        "I'm so tired right now.", "I feel overwhelmed.", "I got distracted and lost my place.", "I don't feel like doing this.",
        "I'm anxious about starting.", "I keep putting this off and I feel bad about it.", "My head is foggy today.",
    ],
}

# extra teacher instructions per kind of example (the teacher sees these; the training example does not)
MODE_HINTS = {
    "question": ("The person has just seen the steps and asked a QUESTION about them. Answer THEIR question directly, using the steps shown. "
                 'Reply as {"reply":"..."}. Usually 1 to 4 sentences; go longer (max 120 words) only if the question really needs it. '
                 "Warm and plain. If they lack an object, suggest a simple substitute. Be honest: if skipping a step is fine, say so; if it matters, say why in one line. "
                 "End with ONE tiny thing they can do now. No doses, no diagnosis, never judge."),
    "another": ("The person wants a DIFFERENT METHOD for the SAME part of the goal. Give three NEW tiny steps that take a different approach "
                "(not the same steps reworded). Same steps JSON, is_final false. Step 1 under 5 minutes, no decisions."),
    "smaller": ("The person says a step is too big. Split the step they name (step 1 if they name none) into THREE EVEN SMALLER steps. "
                "Each step at most 3 minutes, the first at most 2 minutes. Same steps JSON, is_final false."),
    "support": ('The person says how they feel (tired, anxious, foggy, distracted). Reply as {"reply":"..."}: 1 to 3 sentences. '
                "Acknowledge the feeling briefly without diagnosing or over-explaining, then offer ONE tiny option (for example a 2-minute version, a sip of water, or just the first step). Do not push."),
    "explain": ('The person asked a how/why question, not for steps. Reply as {"reply":"..."}: a clear, practical, friendly answer in plain words, up to 120 words, '
                "short lines are fine. Then end by offering: Want me to turn this into three tiny steps?"),
}

ACTION_WORDS = (r"put|take|open|write|place|pick|close|walk|turn|set|drag|click|locate|find|breathe|play|stand|sit|swing|grab|"
                r"press|type|fill|wipe|carry|check|read|call|send|save|log|wash|fold|stack|gather|download|upload|add|name|"
                r"drink|eat|get|go|lie|switch|plug|unplug|bring|hang|throw|sort|move|make|pour|mix|stir|cut|wear|remove|"
                r"pause|stop|start|begin|look|listen|say|count|stretch|rest|relax|smile|tap|scroll|select|choose|copy|paste|delete|"
                r"rename|print|scan|dial|ask|tell|show|keep|leave|use|try|wait|hold|lift|lower|rinse|dry|brush|comb|dress|change|"
                r"insert|create|enter|submit|attach|navigate|apply|swallow|water|clear|empty|list|note|review|follow")
TWO_ACTIONS = re.compile(r"\band\s+(?:then\s+)?(?:" + ACTION_WORDS + r")\b", re.I)
BANNED = re.compile(r"\b(just|simply|easy|easily|obviously|should|must|hurry|lazy|quickly|asap|stupid)\b", re.I)
VAGUE_VERBS = re.compile(r"^(organi[sz]e|prepare|deal with|handle|sort out|work on|focus on|try to|think about)\b", re.I)


def parse(text: str):
    """Pull the JSON object out of a model reply. Returns a dict or None."""
    if not text:
        return None
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                return None
    return None


def _minutes(t):
    m = re.search(r"(\d+)", str(t or ""))
    return int(m.group(1)) if m else None


def check(reply, completed=None, expect_clarify=False, mode=None, shown=None):
    """Returns (ok: bool, problems: list[str]). `reply` is the model's raw text or an already parsed dict."""
    data = reply if isinstance(reply, dict) else parse(reply)
    if mode in ("question", "support", "explain", "reply"):
        return check_reply(data)
    if isinstance(data, dict) and "reply" in data and "steps" not in data:
        return False, ["this should be steps, not a chat reply"]
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        return False, ["not valid JSON with a steps list"]
    steps = data["steps"]
    bad = []
    if not isinstance(data.get("is_final"), bool):
        bad.append("is_final missing")

    if expect_clarify or (len(steps) == 1 and isinstance(steps[0], dict) and steps[0].get("clarify")):
        if len(steps) != 1 or not isinstance(steps[0], dict) or not steps[0].get("clarify"):
            bad.append("clarify answer must be exactly one step with clarify=true")
        else:
            txt = str(steps[0].get("text", ""))
            if not txt.strip().endswith("?"):
                bad.append("clarify text must be a question")
            if len(txt.split()) > 24:
                bad.append("clarify question too long")
            if not re.search(r"\bor\b", txt, re.I):
                bad.append("clarify question should offer 2 or 3 easy options (with 'or')")
            if data.get("is_final") is True:
                bad.append("clarify must have is_final=false")
        return (not bad), bad

    if data.get("is_final") is True and len(steps) == 0:
        return True, []                                  # an honest 'all done' after the earlier steps
    if len(steps) != 3:
        bad.append(f"needs exactly 3 steps, got {len(steps)}")

    prev_words = set()
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            bad.append(f"step {i+1} is not an object")
            continue
        txt = str(s.get("text", "")).strip()
        words = txt.split()
        if not 4 <= len(words) <= 22:
            bad.append(f"step {i+1}: {len(words)} words (want 4 to 22)")
        if BANNED.search(txt):
            bad.append(f"step {i+1}: pressuring word")
        if VAGUE_VERBS.match(txt):
            bad.append(f"step {i+1}: vague verb")
        if re.search(r"\band then\b|;|\bthen\b", txt, re.I) or len(re.findall(r"\band\b", txt, re.I)) > 1 or TWO_ACTIONS.search(txt):
            bad.append(f"step {i+1}: more than one action")
        mins = _minutes(s.get("time"))
        if mins is None or not re.match(r"^~\s*\d+\s*min", str(s.get("time", ""))):
            bad.append(f"step {i+1}: time must look like '~5 min'")
        elif mins > 15:
            bad.append(f"step {i+1}: over 15 minutes")
        elif i == 0 and mins > 5:
            bad.append("step 1 must take 5 minutes or less")
        w = set(re.findall(r"\w+", txt.lower()))
        if prev_words and len(w & prev_words) / max(len(w), 1) > 0.8:
            bad.append(f"step {i+1}: nearly repeats the step before")
        prev_words = w
    if mode in ("another", "smaller") and shown:
        shown_words = [set(re.findall(r"\w+", s.lower())) for s in shown]
        for i, s in enumerate(steps):
            sw = set(re.findall(r"\w+", str(s.get("text", "")).lower())) if isinstance(s, dict) else set()
            if sw and any(len(sw & o) / len(sw) > 0.6 for o in shown_words):
                bad.append(f"step {i+1}: too close to a step already shown")
            m = _minutes(s.get("time")) if isinstance(s, dict) else None
            if mode == "smaller" and m is not None and m > (2 if i == 0 else 3):
                bad.append(f"step {i+1}: a 'smaller' step must be at most {2 if i == 0 else 3} min")
        if data.get("is_final") is True:
            bad.append("is_final must be false here")
    if completed:
        done_words = set(" ".join(completed).lower().split())
        for i, s in enumerate(steps):
            sw = set(str(s.get("text", "")).lower().split()) if isinstance(s, dict) else set()
            if sw and len(sw & done_words) / len(sw) > 0.7:
                bad.append(f"step {i+1}: repeats an earlier step")
    return (not bad), bad


DOSE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ml|iu|units?)\b", re.I)


def check_reply(data):
    """A chat-style answer: {"reply": "..."}"""
    if not isinstance(data, dict) or not isinstance(data.get("reply"), str):
        return False, ['not valid JSON like {"reply": "..."}']
    if set(data) - {"reply"}:
        return False, ["a reply must contain only the reply field"]
    txt = data["reply"].strip()
    n = len(txt.split())
    bad = []
    if n < 5:
        bad.append("reply too short")
    if n > 140:
        bad.append(f"reply too long ({n} words, max 140)")
    if BANNED.search(txt):
        bad.append("pressuring word in reply")
    if DOSE.search(txt):
        bad.append("never give a medicine dose")
    if re.search(r"\bas an ai\b|\blanguage model\b", txt, re.I):
        bad.append("sounds like a machine")
    return (not bad), bad


def context_from_user(text):
    """Reads the user message the model sees: returns (completed, shown, utterance)."""
    completed = re.findall(r"^- (.+)$", text, re.M) if "Already done:" in text else None
    shown = None
    if "Steps shown so far:" in text:
        shown = re.findall(r"^\d+\. (.+)$", text, re.M)
    m = re.search(r'^User says: "(.*)"$', text, re.M)
    return completed, shown, (m.group(1) if m else None)


def followup_mode(utterance):
    """Which kind of follow-up is this sentence? (question, another, smaller, support) or None."""
    if not utterance:
        return None
    for mode, tpls in FOLLOWUPS.items():
        for t in tpls:
            if re.fullmatch(re.escape(t).replace(r"\{n\}", r"\d"), utterance.strip()):
                return mode
    return None


def infer_mode(user, reply_text):
    """For a row that has no saved 'mode' (for example one you pasted): work out the kind from the text itself."""
    data = parse(reply_text) or {}
    completed, shown, utt = context_from_user(user)
    fm = followup_mode(utt)
    if "reply" in data and "steps" not in data:
        if user.startswith("Question:"):
            return "explain"
        return fm if fm in ("question", "support") else "question"
    if shown is not None:
        return fm if fm in ("another", "smaller") else "another"
    return None