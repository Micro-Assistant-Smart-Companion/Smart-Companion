import random

ACTION_GOALS = {
    "home": [
        "clean my study desk", "wash the dishes piled in the sink", "do my laundry", "tidy my bedroom", "clean the bathroom",
        "sort my wardrobe", "take out the garbage", "make my bed", "mop the floor", "water the plants", "pack my bag for tomorrow",
        "find my lost keys", "declutter my phone gallery", "clear my email inbox", "fold the clean clothes on my chair",
    ],
    "study": [
        "prepare for my biology exam", "start my physics assignment", "revise chapter 3 of chemistry", "write my essay introduction",
        "learn 20 new English words", "finish my maths homework", "make notes from today's lecture", "prepare for my viva tomorrow",
        "read the research paper my teacher gave me", "plan my study timetable for the week", "practice coding for one hour",
        "submit my online assignment", "memorise the periodic table", "write my project report", "prepare my class presentation",
    ],
    "work": [
        "reply to my pending emails", "write the weekly report", "prepare for tomorrow's meeting", "start the task I have been avoiding",
        "update my resume", "apply for an internship", "clean up my project folder", "write a cover letter", "make my to-do list for the day",
        "fix the bug in my code", "organise my work files", "prepare my interview answers",
    ],
    "selfcare": [
        "get ready in the morning", "take a shower", "brush my teeth and get to bed", "go for a ten minute walk", "drink more water today",
        "wind down before sleep", "calm down when I feel anxious", "get out of bed", "eat a proper lunch", "start a bedtime routine",
        "stretch after sitting for hours", "do my skincare routine",
    ],
    "health": [
        "take my morning medicines on time", "set up my weekly pill box", "prepare for my doctor's appointment", "note down my blood pressure today",
        "collect my medical reports in one folder", "write down my questions for the doctor", "refill my prescription", "log my sugar reading",
        "prepare a list of my medicines for the hospital", "get ready for a blood test tomorrow morning",
    ],
    "food": [
        "make a simple dinner", "cook rice and dal", "make a cup of tea", "pack my lunch", "plan this week's groceries",
        "make breakfast before college", "clean the kitchen after cooking", "prepare a quick snack",
    ],
    "social_admin": [
        "call my grandmother", "reply to my friend's message", "pay the electricity bill", "book a train ticket", "fill out the college form",
        "renew my ID card", "organise my documents for the scholarship", "plan a small birthday surprise", "return the library books",
        "apply for a passport", "send a thank you message", "clean up my bank app and check balance",
    ],
    "travel": [
        "pack for a weekend trip", "get ready to leave the house in 30 minutes", "plan my route to the exam centre", "prepare for a long train journey",
    ],
}

VAGUE_GOALS = [
    "study", "get my life together", "be productive", "fix everything", "work", "plan my future", "clean", "do something useful",
    "I need to organise", "help me with my project", "prepare", "start", "get better at things", "sort my stuff", "exam",
    "I have so much to do", "manage my time", "be healthy", "make a plan", "finish it",
]

CONTEXTS = [
    "", "", "", "", "",                                      # most examples have no extra context
    " I only have 20 minutes.", " I feel very tired.", " I get distracted very easily.", " I am feeling overwhelmed.",
    " I keep putting it off.", " I don't know where to begin.", " I have low energy today.", " It is already late evening.",
    " I am anxious about it.", " My room is very noisy.",
]


# how / why questions where a longer, friendly explanation is better than three tiny steps
EXPLAIN_QUESTIONS = [
    "How do I write a good cover letter?", "Why do I keep forgetting what I just read?", "How does a weekly study timetable work?",
    "What is the Pomodoro method and how do I use it?", "How do I start an essay when my mind is blank?",
    "How can I remember my medicine times without stress?", "What should I take to my doctor's appointment?",
    "Why is it so hard to start tasks even when I want to?", "How do I make a to-do list that I will actually follow?",
    "How do I prepare for a viva?", "How do I keep my room tidy without getting overwhelmed?", "What is a good way to revise for an exam?",
    "How do I write a polite email asking for more time?", "How can I plan my day when I have many things to do?",
    "What can I do when I feel stuck in the middle of a task?", "How do I stay focused for 20 minutes?",
    "How do I prepare for a job interview?", "How do I keep track of my blood pressure readings?",
    "Why does a long task feel scary?", "How do I explain to my teacher that I need extra time?",
]


def all_goals(seed=7):
    rng = random.Random(seed)
    out = []
    for cat, goals in ACTION_GOALS.items():
        for g in goals:
            out.append({"goal": g, "category": cat, "kind": "steps"})
    rng.shuffle(out)
    # a second pass with a context sentence, so the model learns to adapt to how the person feels
    extra = []
    for item in out:
        ctx = rng.choice(CONTEXTS)
        if ctx:
            extra.append({"goal": item["goal"] + "." + ctx, "category": item["category"], "kind": "steps"})
    for g in VAGUE_GOALS:
        out.append({"goal": g, "category": "vague", "kind": "clarify"})
    ctx_variants = []
    for item in out:
        if item["kind"] == "steps":
            for _ in range(2):
                ctx = rng.choice(CONTEXTS)
                if ctx:
                    ctx_variants.append({"goal": item["goal"] + "." + ctx, "category": item["category"], "kind": "steps"})
    for q in EXPLAIN_QUESTIONS:
        out.append({"goal": q, "category": "explain", "kind": "explain"})
    allg = out + extra + ctx_variants
    seen, uniq = set(), []
    for x in allg:
        if x["goal"].lower() not in seen:
            seen.add(x["goal"].lower())
            uniq.append(x)
    rng.shuffle(uniq)
    return uniq


if __name__ == "__main__":
    g = all_goals()
    print(len(g), "goals;", sum(1 for x in g if x["kind"] == "clarify"), "vague;", sum(1 for x in g if x["kind"] == "explain"), "explain")
