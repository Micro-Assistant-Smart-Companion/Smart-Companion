"""generate_data.py - makes the training data with a bigger "teacher" model, keeps only answers that pass rules.py.

    pip install groq python-dotenv
    set GROQ_API_KEY (the same key your app uses)
    python generate_data.py                 # about 700 examples (first steps, next steps, questions, another method, smaller steps, support, explanations)
    python generate_data.py --limit 20      # try 20 goals first

It can be stopped and started again: goals already done are skipped.
Output (folder data/):
    train.jsonl  val.jsonl  test.jsonl   chat-format examples for training
    rejected.jsonl                       answers the rules refused (look at a few: they show what the teacher gets wrong)
    review.csv                           OPEN THIS. Read at least 100 rows and mark human_ok = 1 or 0. Then run  python filter_reviewed.py
"""
import argparse
import csv
import json
import os
import random
import sys
import time
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass
from groq import Groq, RateLimitError
try:
    from groq import NotFoundError, AuthenticationError
except Exception:                                   # very old versions of the library
    class NotFoundError(Exception): pass
    class AuthenticationError(Exception): pass

import rules
from seed_goals import all_goals

TEACHER = os.environ.get("TEACHER_MODEL", "openai/gpt-oss-120b")
OUT = Path("data")
OUT.mkdir(exist_ok=True)
client = Groq(api_key=os.environ.get("GROQ_API_KEY", ""))


def user_message(goal, completed=None, kind="steps"):
    if kind == "explain":
        return f"Question: {goal}"
    if completed:
        done = "\n".join(f"- {c}" for c in completed[-5:])
        return f"Goal: {goal}\nAlready done:\n{done}\nGive the next three steps."
    return f"Goal: {goal}"


def followup_message(goal, shown, utterance):
    lines = "\n".join(f"{i}. {s}" for i, s in enumerate(shown, 1))
    return f'Goal: {goal}\nSteps shown so far:\n{lines}\nUser says: "{utterance}"'


PAUSE = float(os.environ.get("TEACHER_PAUSE", "2"))      # seconds to rest between calls, so the free tier is not hit so often
# Groq counts the daily limit PER MODEL. List several models and the script moves to the next when one is used up:
#   $env:TEACHER_MODELS="openai/gpt-oss-120b,openai/gpt-oss-20b"
MODELS = [m.strip() for m in os.environ.get("TEACHER_MODELS", TEACHER).split(",") if m.strip()]
LAST_MODEL = {"name": MODELS[0]}


class StopRun(Exception):
    """Raised when the run cannot go on (daily limit on every model, bad key). Progress is kept and review.csv is still built."""


def _is_daily(e):
    import re
    return bool(re.search(r"per day|\bTPD\b|\bRPD\b", str(e), re.I))


def _wait_from_error(e, attempt):
    """Groq says how long to wait ('try again in 7.5s') in the message."""
    import re
    m = re.search(r"try again in\s+(?:(\d+)m)?\s*([\d.]+)s", str(e), re.I)
    if m:
        return min(120, int(m.group(1) or 0) * 60 + float(m.group(2)) + 2)
    return min(90, 15 * (attempt + 1))


def _reset_text(e):
    import re
    m = re.search(r"try again in\s+([0-9hms. ]+)", str(e), re.I)
    return f" Groq says try again in {m.group(1).strip()}." if m else ""


def ask_teacher(user, feedback="", hint=""):
    sys_prompt = rules.TEACHER_RUBRIC + "\n\n" + rules.SYSTEM_PROMPT + (("\n\nTHIS TURN:\n" + hint) if hint else "")
    msgs = [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user + (f"\n\nYour last try broke these rules: {feedback}. Fix them." if feedback else "")}]
    attempt = 0
    while attempt < 8:
        if not MODELS:
            raise StopRun("No teacher model left to use.")
        model = MODELS[0]
        try:
            extra = {"extra_body": {"reasoning_effort": "low"}} if "gpt-oss" in model else {}   # only gpt-oss models accept this
            r = client.chat.completions.create(model=model, messages=msgs, temperature=0.7, max_tokens=900, **extra)
            time.sleep(PAUSE)
            LAST_MODEL["name"] = model
            return (r.choices[0].message.content or "").strip()
        except RateLimitError as e:
            if _is_daily(e):
                print(f"  daily limit reached for {model}.{_reset_text(e)}")
                MODELS.pop(0)
                if MODELS:
                    print(f"  switching to {MODELS[0]}")
                    continue
                raise StopRun("Every teacher model has used its daily limit." + _reset_text(e))
            wait = _wait_from_error(e, attempt)
            print(f"  rate limit, waiting {wait:.0f}s (this is normal on the free tier)")
            time.sleep(wait)
            attempt += 1
        except NotFoundError:
            print(f"  model '{model}' is not available on your account, skipping it")
            MODELS.pop(0)
        except AuthenticationError:
            raise StopRun("Groq did not accept your GROQ_API_KEY. Check the key in .env.")
        except Exception as e:
            print("  teacher error:", type(e).__name__, e)
            time.sleep(3)
            attempt += 1
    return ""


def make_example(goal, kind, completed=None, user=None, mode=None, shown=None):
    """mode: None (steps/clarify/next), or question / another / smaller / support / explain"""
    user = user or user_message(goal, completed, kind)
    hint = rules.MODE_HINTS.get(mode or kind, "")
    feedback, last = "", ""
    for _ in range(3):
        last = ask_teacher(user, feedback, hint)
        ok, problems = rules.check(last, completed=completed, expect_clarify=(kind == "clarify"), mode=mode or ("explain" if kind == "explain" else None), shown=shown)
        data = rules.parse(last) if ok else None
        if ok and kind == "steps" and mode is None and data.get("steps") and isinstance(data["steps"][0], dict) and data["steps"][0].get("clarify"):
            ok, problems = False, ["this goal is clear enough: give three steps, do not ask a question"]
        if ok:
            return {"messages": [{"role": "system", "content": rules.SYSTEM_PROMPT},
                                 {"role": "user", "content": user},
                                 {"role": "assistant", "content": json.dumps(data, ensure_ascii=False)}]}, None
        feedback = "; ".join(problems)
    return None, {"goal": goal, "user": user, "reply": last, "problems": feedback}


# chance that a finished first batch gets each kind of follow-up
FOLLOWUP_ODDS = {"question": 0.45, "another": 0.35, "smaller": 0.25, "support": 0.15}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only look at the first N goals of the list")
    ap.add_argument("--new", type=int, default=0, help="stop after making N NEW goals (goals already done are skipped)")
    ap.add_argument("--build-only", action="store_true", help="do not call the teacher; just rebuild review.csv and the train/val/test files from what is saved")
    ap.add_argument("--list-models", action="store_true", help="print the models your Groq key can use, then stop")
    args = ap.parse_args()
    if not os.environ.get("GROQ_API_KEY"):
        sys.exit("Set GROQ_API_KEY first.")
    if args.list_models:
        print("\n".join(sorted(m.id for m in client.models.list().data)))
        return

    raw_path, rej_path = OUT / "raw.jsonl", OUT / "rejected.jsonl"
    done = set()
    if raw_path.exists():
        for line in raw_path.open(encoding="utf-8"):
            done.add(json.loads(line)["key"])

    goals = all_goals()
    if args.limit:
        goals = goals[:args.limit]
    rng = random.Random(11)
    stop_msg, made = "", 0
    if not args.build_only:
        try:
            with raw_path.open("a", encoding="utf-8") as raw, rej_path.open("a", encoding="utf-8") as rej:
                for n, g in enumerate(goals, 1):
                    key = g["goal"]
                    if key in done:
                        continue
                    print(f"[{n}/{len(goals)}] {g['goal']}")
                    ex, bad = make_example(g["goal"], g["kind"])
                    if bad:
                        rej.write(json.dumps(bad, ensure_ascii=False) + "\n"); rej.flush(); continue
                    kind_label = {"steps": "first", "clarify": "clarify", "explain": "explain"}[g["kind"]]
                    rows = [{"key": key, "goal": g["goal"], "category": g["category"], "mode": kind_label, "ex": ex}]
                    first = rules.parse(ex["messages"][-1]["content"])
                    batches = []          # every set of three steps the "person" has seen, for follow-ups
                    # only continue a task that was NOT finished by the first three steps (otherwise the data contradicts itself)
                    if g["kind"] == "steps" and first.get("is_final") is False:
                        batches.append([s["text"] for s in first["steps"]])
                        if rng.random() < 0.8:
                            completed = [s["text"] for s in first["steps"]]
                            ex2, bad2 = make_example(g["goal"], "steps", completed)
                            if ex2:
                                rows.append({"key": key + " [next]", "goal": g["goal"], "category": g["category"], "mode": "next", "ex": ex2})
                                d2 = rules.parse(ex2["messages"][-1]["content"])
                                if d2.get("is_final") is False:
                                    batches.append([s["text"] for s in d2["steps"]])
                            else:
                                rej.write(json.dumps(bad2, ensure_ascii=False) + "\n"); rej.flush()
                        # follow-ups after a batch the person has seen: questions, another method, too big, tired
                        for mode, odds in FOLLOWUP_ODDS.items():
                            if rng.random() >= odds:
                                continue
                            shown = rng.choice(batches)
                            utt = rng.choice(rules.FOLLOWUPS[mode]).format(n=rng.randint(1, 3))
                            exf, badf = make_example(g["goal"], "steps", user=followup_message(g["goal"], shown, utt), mode=mode, shown=shown)
                            if exf:
                                rows.append({"key": f"{key} [{mode}]", "goal": g["goal"], "category": g["category"], "mode": mode, "ex": exf})
                            else:
                                rej.write(json.dumps(badf, ensure_ascii=False) + "\n"); rej.flush()
                    for r in rows:
                        r["teacher"] = LAST_MODEL["name"]
                        raw.write(json.dumps(r, ensure_ascii=False) + "\n")
                    raw.flush()
                    made += 1
                    if args.new and made >= args.new:
                        print(f"made {made} new goals, stopping as asked (--new)")
                        break
        except StopRun as ex_stop:
            stop_msg = str(ex_stop)

    # ---- split by GOAL, so the test set never contains a goal the model trained on
    rows = [json.loads(l) for l in raw_path.open(encoding="utf-8")]
    by_goal = {}
    for r in rows:
        by_goal.setdefault(r["goal"].split(".")[0].lower(), []).append(r)
    keys = sorted(by_goal)
    random.Random(3).shuffle(keys)
    n = len(keys)
    parts = {"test": keys[: max(1, n // 10)], "val": keys[max(1, n // 10): max(2, n // 5)]}
    parts["train"] = [k for k in keys if k not in parts["test"] and k not in parts["val"]]
    for name, ks in parts.items():
        with (OUT / f"{name}.jsonl").open("w", encoding="utf-8") as f:
            for k in ks:
                for r in by_goal[k]:
                    f.write(json.dumps(r["ex"], ensure_ascii=False) + "\n")
    # keep the marks you already made: raw.jsonl only ever grows, so a row's id never changes
    old_marks, pasted = {}, []
    rv = OUT / "review.csv"
    if rv.exists():
        try:
            for row in csv.DictReader(rv.open(encoding="utf-8-sig")):
                old_marks[row.get("id", "")] = (row.get("human_ok (1 or 0)", ""), row.get("your_fix (optional)", ""))
                if not str(row.get("id", "")).isdigit():          # a row you pasted (M1, M2 ...): keep it as it is
                    pasted.append(row)
        except Exception:
            pass
    with rv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "type", "teacher", "goal", "assistant_reply", "human_ok (1 or 0)", "your_fix (optional)"])
        for i, r in enumerate(rows):
            mark, fix = old_marks.get(str(i), ("", ""))
            w.writerow([i, r.get("mode", ""), r.get("teacher", "gpt-oss-120b or older").replace("openai/", ""), r["ex"]["messages"][1]["content"].replace("\n", " | "), r["ex"]["messages"][2]["content"], mark, fix])
        for row in pasted:
            w.writerow([row.get("id", ""), row.get("type", ""), row.get("teacher", "yours"), row.get("goal", ""), row.get("assistant_reply", ""),
                        row.get("human_ok (1 or 0)", ""), row.get("your_fix (optional)", "")])
    print({k: len(v) for k, v in parts.items()}, "goal groups;", len(rows), "examples. Now open data/review.csv")
    if stop_msg:
        print("\nStopped early:", stop_msg, "Your progress is saved and review.csv was built from it. Run the same command again later to add more.")


if __name__ == "__main__":
    main()