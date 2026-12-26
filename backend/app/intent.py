"""intent.py - decides, WITHOUT calling the AI, what kind of message the user sent.

kinds
  chat       greeting, thanks, "who are you", "my BP is 130/85 today"         -> one short friendly line
  answer     a question or "explain X"                                         -> a proper, fuller answer
  task       something to DO ("clean my desk", "how do I make biryani")        -> 3 small steps (old behaviour)
  live       needs today's facts (Nifty, prices, weather, scores, news)        -> web search
  service    find a caretaker / nanny / home nurse / maid / old age home      -> guidance + safe search links
  hospitals  hospital / clinic / pharmacy near me                              -> opens the existing nearby panel
  clarify    "explain this concept simply" with no concept                     -> asks which concept
  followup   "elaborate", "more", "simpler" after an earlier reply             -> continues the last reply
  unknown    cannot tell                                                       -> old behaviour (the AI decides)

Rules first because they are instant, free and predictable. Only "unknown" goes to the AI.
"""
import re
from typing import Dict, List, Optional

_WS = re.compile(r"\s+")


def _clean(text: str) -> str:
    return _WS.sub(" ", (text or "").strip().lower())


# ---------------------------------------------------------------- chat
_CHAT = re.compile(
    r"^(hi+|hello+|hey+( there)?|hii+|yo|good (morning|afternoon|evening|night)|namaste|namaskar|"
    r"thanks?( a lot| so much)?|thank you( so much| very much)?|thx|ok(ay)?|okey|cool|nice|great|fine|alright|got it|"
    r"bye|good ?bye|see you|"
    r"who are you|what are you|what'?s your name|what is your name|who (made|created|built|developed) you|"
    r"who is your (creator|developer|team)|who are your (creators|developers)|"
    r"what can you do|how can you help|how are you|how r u|are you (a )?(bot|ai|robot|human|real)|"
    r"tell me about yourself|introduce yourself)\b[ ?!.,]*",
)
_HEALTH_UPDATE = re.compile(
    r"\b(my )?(bp|blood pressure|sugar|blood sugar|glucose|pulse|heart rate|temperature|weight|oxygen|spo2)\b.{0,12}\b(is|was|today|now|reading)\b"
    r"|\bi (took|have taken|had|ate|slept|walked|skipped|missed) (my )?(medicine|medicines|tablet|tablets|pill|pills|lunch|dinner|breakfast|meal|sleep)\b"
    r"|\bi (feel|am feeling|felt) (fine|good|better|great|tired|sleepy|ok|okay|low|sad|anxious|stressed)\b"
)

# ---------------------------------------------------------------- places and people
_HOSPITAL = re.compile(
    r"\b(hospitals?|clinics?|doctors?|pharmac(y|ies)|chemists?|medical stores?|ambulance|emergency room|nursing homes?)\b"
)
_NEAR = re.compile(r"\b(near me|nearby|near by|nearest|closest|around me|close to me|near my)\b")
_SERVICE = re.compile(
    r"\b(nann(y|ies)|baby ?sitters?|child ?care|day ?care|care ?takers?|care ?givers?|home nurses?|nursing (service|attendant|care)s?|"
    r"(patient|elder|elderly|sick) (care|attendants?|sitters?)|attendants?|ayahs?|maids?|domestic (help|worker)s?|house ?help|cook for|"
    r"old age homes?|elder ?care|home ?care|physio(therapist)? at home|home physio)\b"
)
_SERVICE_INTENT = re.compile(
    r"\b(find|need|needs|want|looking|look for|hire|hiring|appoint|get|book|where|who|how (can|do) i (find|get|hire)|agency|agencies|service|services|contact|available|suggest|recommend)\b"
)

# ---------------------------------------------------------------- live facts
_LIVE_TOPIC = re.compile(
    r"\b(nifty|sensex|bank ?nifty|stock market|share price|stock price|stocks?|mutual fund nav|nav of|"
    r"gold (rate|price)|silver (rate|price)|petrol|diesel|lpg|dollar rate|exchange rate|usd|inr|bitcoin|crypto|"
    r"weather|rain today|forecast|temperature in|ipl|cricket score|match score|live score|score of|"
    r"vegetables? (price|rate)s?|(price|rate)s? of (vegetables?|onions?|tomato(es)?|potato(es)?|rice|dal|milk|eggs?)|market (price|rate)s?|mandi|"
    r"train status|pnr|flight status|breaking news|latest news|news today|election results?|"
    r"tourism (market|industry|trends?|statistics|stats))\b"
)
_LIVE_TIMEWORD = re.compile(r"\b(today|tonight|right now|currently|current|latest|live|this week|this month|at the moment)\b")
_LIVE_NOUN = re.compile(r"\b(price|prices|rate|rates|news|score|result|results|status|weather|temperature|market|trend|trends|index|stock|value)\b")
_QUESTION_START = re.compile(
    r"^(what|whats|what's|who|whom|whose|when|where|which|why|how|is|are|was|were|am|do|does|did|can|could|will|would|should|"
    r"explain|define|describe|tell me|give me|show me|compare|difference|meaning|list|name|summari[sz]e)\b"
)

# ---------------------------------------------------------------- task
_TASK = re.compile(
    r"^(help me|please help|can you help me|i need to|i have to|i want to|i must|i should|let'?s|plan|organi[sz]e|clean|tidy|cook|make|prepare|"
    r"start|finish|complete|do|write|study|revise|learn|fix|build|create|pack|arrange|schedule|set up|get ready)\b"
    r"|\b(how (do|can|should|would) i|how to|steps? (to|for)|step by step|in steps|break (this|it|down)|make a plan|plan for|"
    r"to-?do|checklist|where do i start|can'?t start|cannot start|overwhelmed|procrastinat)\b"
)

# ---------------------------------------------------------------- follow-up on the last reply
_CONT = re.compile(
    r"^(please |pls |ok |okay |and |so |then )*(elaborate|more|tell me more|go on|continue|keep going|explain more|more details?|in detail|in more detail|"
    r"simpler|simplify|make it simpler|shorter|make it shorter|why|why so|how so|really|example|give (me )?an example|for example|"
    r"another example|what else|and\??|expand( on that)?)\b[ ?!.,a-z]{0,25}$"
)
_VAGUE_EXPLAIN = re.compile(r"^(explain|define|teach me|tell me about|describe) (this|that|it|a|the|any)?\s*(concept|topic|thing|idea|subject)?\s*(simply|simple|easily|in simple words|briefly)?[ ?!.]*$")

# ---------------------------------------------------------------- domain (who we are talking to)
_HEALTH_WORDS = re.compile(r"\b(health|medicine|medicines|tablet|tablets|doctor|symptom|symptoms|pain|fever|bp|blood|sugar|diabetes|thyroid|"
                           r"cholesterol|pregnan\w*|prescription|lab report|dose|cough|cold|headache|infection|surgery|therapy|anxiety|adhd|autism)\b")
_STUDY_WORDS = re.compile(r"\b(exam|exams|study|studying|homework|assignment|syllabus|chapter|class \d+|neet|jee|gate|upsc|cbse|icse|"
                          r"revision|revise|formula|theorem|essay|thesis|viva|semester|marks|lecture|physics|chemistry|biology|maths?|history|geography)\b")


# ---------------------------------------------------------------- friend mode (low mood, boredom, "cheer me up", movies, fun)
_MOOD = re.compile(
    r"\b(i am|i'm|im|i feel|i felt|feeling|feel|been feeling|today i am|today i feel)\b[^.?!]{0,30}\b(sad|depressed|depressing|down|low|lonely|alone|anxious|"
    r"anxiety|stressed|overwhelmed|upset|bored|exhausted|hopeless|worthless|unmotivated|demotivated|distressed|miserable|empty|numb|nervous|scared|worried|"
    r"frustrated|angry|irritated|heartbroken|gloomy|drained|burnt out|burned out|not okay|not ok|not good|not great|so so)\b"
    r"|\b(bad|rough|terrible|awful|tough|stressful) day\b"
    r"|\b(cheer me up|cheer up|make me (laugh|smile|happy|feel better)|lift my mood|i need (a )?(break|distraction|company|a friend|someone to talk)|"
    r"i just want to talk|can we just talk|talk to me)\b"
    r"|\b(nothing to do|no motivation|lost (my )?motivation|feel like doing nothing)\b"
    r"|\b(udaas|udas|mann nahi lag raha|man nahi lag raha|bore ho raha|bore ho rahi|akela feel|akeli feel|dukhi|pareshan)\b"
)
_SUPPORT_ASK = re.compile(
    r"\b(suggest|recommend|any|good|best|some|give me|show me)\b[^.?!]{0,20}\b(movies?|films?|series|web ?series|shows?|songs?|music|playlist|jokes?|memes?)\b"
    r"|\b(fun|cool|interesting|creative|relaxing|calming) (activity|activities|things? to do|ideas?)\b"
    r"|\b(something|anything) (fun|funny|interesting|relaxing)\b"
    r"|\b(tell me a joke|make me laugh)\b"
)
_PERSONAL = re.compile(r"\b(i|me|my|mine|you|your)\b")


_PLAY = re.compile(
    r"\b(let'?s|lets|can we|wanna|want to|i want to|shall we) (play|chat|talk|gossip)\b"
    r"|\bplay (a |an |some )?(quiz|game|games|riddles?|trivia|antakshari|word game|guessing game|20 questions|truth or dare)\b"
    r"|\b(quiz me|ask me (a )?(riddle|question|quiz))\b"
    r"|\b(gossip|chitchat|chit-chat)\b"
    r"|\b(chat|talk) (with|to) me\b|\bi just want to (chat|talk)\b|\bkeep me company\b"
    r"|\btell me (a story|something (interesting|fun|funny))\b"
    r"|\b(we were|were we) playing\b|\b(back to|continue|resume|keep going with|go on with) (the |our )?(quiz|game|trivia)\b|\bnext (question|round)\b"
)
_GAME_Q = re.compile(r"^(what|why|how|explain|define|tell me about|who|when|where|which|can you explain)\b")


def in_game(history: Optional[List[dict]]) -> bool:
    """A quiz or game was started in the last ten turns and no real task came after it."""
    users = [_clean(str(m.get("content", ""))) for m in (history or []) if isinstance(m, dict) and m.get("role") == "user"][-10:]
    for i in range(len(users) - 1, -1, -1):
        if _PLAY.search(users[i]):
            return not any(_TASK.search(u) and not _PLAY.search(u) for u in users[i + 1:])
    return False


def in_support(history: Optional[List[dict]]) -> bool:
    """True while a friendly chat is going on. Walk back through the user's turns: a mood message, a fun request or a game
    means yes; a clear task, live question or real question on the way means the friendly part is over."""
    if in_game(history):
        return True
    users = [_clean(str(m.get("content", ""))) for m in (history or []) if isinstance(m, dict) and m.get("role") == "user"]
    for u in reversed(users[-12:]):
        if _MOOD.search(u) or _SUPPORT_ASK.search(u) or _PLAY.search(u):
            return True
        if _TASK.search(u) or (_QUESTION_START.match(u) and not _PERSONAL.search(u)):
            return False
    return False


def domain_of(goal: str, session_note: str = "") -> str:
    """'patient' | 'student' | 'general' - changes the style of the answer, never the safety rules."""
    g, n = _clean(goal), _clean(session_note)
    if _HEALTH_WORDS.search(g) or "wellness" in n or "medical" in n:
        return "patient"
    if _STUDY_WORDS.search(g) or "study-support" in n or "exam" in n:
        return "student"
    return "general"


def last_assistant_text(history: Optional[List[dict]]) -> str:
    for t in reversed(history or []):
        if isinstance(t, dict) and t.get("role") == "assistant":
            return str(t.get("content", ""))
    return ""


def history_has_steps(history: Optional[List[dict]]) -> bool:
    return bool(re.search(r"\bStep \d+:", last_assistant_text(history)))


def service_kind(goal: str) -> str:
    g = _clean(goal)
    if re.search(r"nann|baby ?sit|child ?care|day ?care", g):
        return "childcare"
    if re.search(r"old age home|elder ?care", g):
        return "oldage"
    if re.search(r"maid|domestic|house ?help|cook for|ayah", g):
        return "domestic"
    return "patientcare"


def classify(goal: str, history: Optional[List[dict]] = None, session_note: str = "", followup: bool = False) -> Dict[str, object]:
    """Returns {"kind": ..., "domain": ...}. Never raises."""
    g = _clean(goal)
    domain = domain_of(goal, session_note)
    out = {"kind": "unknown", "domain": domain}
    if not g:
        out["kind"] = "chat"
        return out

    has_prev = bool(last_assistant_text(history))

    # 1. "elaborate", "more", "simpler" after an earlier reply
    if has_prev and len(g.split()) <= 7 and _CONT.match(g):
        if in_support(history) and not history_has_steps(history):
            out["kind"] = "support"
            out["continue"] = True
            return out
        out["kind"] = "followup_steps" if history_has_steps(history) else "answer"
        out["continue"] = True
        return out

    # 2. the page already decided this asks about earlier steps
    if followup:
        out["kind"] = "followup_steps" if history_has_steps(history) else "answer"
        out["continue"] = True
        return out

    # 3. "explain this concept simply" with no concept
    if _VAGUE_EXPLAIN.match(g):
        out["kind"] = "clarify"
        return out

    words = len(g.split())

    # 3b. a move in a running game ("zebra", "is it peacock?", "a fee you pay when buying a stock") is never a live-facts or
    #     hospital question, so this check comes before them
    if (has_prev and in_game(history) and words <= 10 and not _GAME_Q.match(g) and not _TASK.search(g)
            and not _LIVE_TIMEWORD.search(g) and not _HOSPITAL.search(g) and not _SERVICE.search(g)):
        out["kind"] = "support"
        out["continue"] = True
        return out

    # 4. hospitals / clinics near me  (before "service", so "doctor near me" opens the panel)
    if _HOSPITAL.search(g) and (_NEAR.search(g) or re.search(r"\b(find|show|search|locate|where)\b", g)) and not _SERVICE.search(g):
        out["kind"] = "hospitals"
        return out

    # 5. caretakers, nannies, maids, old age homes ...
    if _SERVICE.search(g) and _SERVICE_INTENT.search(g):
        out["kind"] = "service"
        return out

    # 6. live facts
    if _LIVE_TOPIC.search(g):
        out["kind"] = "live"
        return out
    if _QUESTION_START.match(g) and _LIVE_TIMEWORD.search(g) and _LIVE_NOUN.search(g) and not _TASK.search(g):
        out["kind"] = "live"
        return out

    # 6b. friend mode: low mood, boredom, "cheer me up", movies or songs, and the chat that follows
    if _MOOD.search(g) or _SUPPORT_ASK.search(g) or _PLAY.search(g):
        out["kind"] = "support"
        return out
    if (has_prev and in_support(history) and words <= 30 and not _TASK.search(g)
            and not (_QUESTION_START.match(g) and not _PERSONAL.search(g))):
        out["kind"] = "support"
        out["continue"] = True
        return out

    # 7. chat
    if words <= 8 and _CHAT.match(g):
        out["kind"] = "chat"
        return out
    if words <= 25 and _HEALTH_UPDATE.search(g) and not g.endswith("?") and not _QUESTION_START.match(g):
        out["kind"] = "chat"
        return out

    # 7b. "write me an essay / program / speech": an answer, and the AI may hand a very big one over to a bigger assistant
    if re.match(r"^(please )?(write|create|build|generate|draft|code|compose)\b", g) and re.search(
            r"\b(essay|article|story|poem|letter|email|code|program|script|function|website|app|report|speech|blog|paragraph|summary)\b", g):
        out["kind"] = "answer"
        return out

    # 8. tasks (checked before questions, so "how do I make biryani" gets steps)
    if _TASK.search(g):
        out["kind"] = "task"
        return out

    # 9. questions and explanations get a real answer
    if _QUESTION_START.match(g) or g.endswith("?"):
        out["kind"] = "answer"
        return out

    return out  # unknown