"""evaluate.py - scores any "reply maker" on the held-out test set with the same rules.py, so the comparison is fair.

Used by the notebook (base vs tuned) and from the command line for the model your app uses today:
    python evaluate.py --groq openai/gpt-oss-20b         (needs GROQ_API_KEY and data/test_reviewed.jsonl)
"""
import argparse
import json
import re
import statistics
from pathlib import Path

import rules


def load_test(path="data/test_reviewed.jsonl"):
    rows = [json.loads(l) for l in Path(path).open(encoding="utf-8")]
    items = []
    for r in rows:
        sys_m, user_m, gold = r["messages"]
        completed, shown, utt = rules.context_from_user(user_m["content"])
        clarify = '"clarify": true' in gold["content"] or '"clarify":true' in gold["content"]
        g = rules.parse(gold["content"]) or {}
        if "reply" in g:
            mode = rules.followup_mode(utt) or "explain" if utt is None else (rules.followup_mode(utt) or "question")
            if mode not in ("question", "support", "explain"):
                mode = "question"
        elif shown is not None:
            mode = rules.followup_mode(utt) or "another"
        elif completed:
            mode = "next"
        else:
            mode = "clarify" if clarify else "first"
        items.append({"system": sys_m["content"], "user": user_m["content"], "gold": gold["content"], "completed": completed,
                      "clarify": clarify, "shown": shown, "mode": mode})
    return items


def score(name, replies, items):
    """replies: list of raw strings, same order as items."""
    n = len(items)
    valid = passed = first_ok = clarify_ok = clarify_n = 0
    words, times, problems = [], [], {}
    by_mode, reply_words, step_n = {}, [], 0
    for rep, it in zip(replies, items):
        data = rules.parse(rep)
        if isinstance(data, dict) and (isinstance(data.get("steps"), list) or isinstance(data.get("reply"), str)):
            valid += 1
        ok, probs = rules.check(rep, completed=it["completed"], expect_clarify=it["clarify"],
                                mode=it["mode"] if it["mode"] in ("question", "support", "explain", "another", "smaller") else None, shown=it["shown"])
        passed += ok
        by_mode.setdefault(it["mode"], []).append(ok)
        if it["mode"] in ("question", "support", "explain") and isinstance(data, dict) and isinstance(data.get("reply"), str):
            reply_words.append(len(data["reply"].split()))
        for p in probs:
            key = re.sub(r"step \d+", "step N", p)
            problems[key] = problems.get(key, 0) + 1
        if it["mode"] in ("question", "support", "explain"):
            continue
        step_n += 1
        if it["clarify"]:
            clarify_n += 1
            clarify_ok += ok
        elif isinstance(data, dict) and data.get("steps"):
            for s in data["steps"]:
                if isinstance(s, dict):
                    words.append(len(str(s.get("text", "")).split()))
            m = re.search(r"(\d+)", str(data["steps"][0].get("time", ""))) if isinstance(data["steps"][0], dict) else None
            if m and int(m.group(1)) <= 5:
                first_ok += 1
    return {
        "model": name, "n": n,
        "valid_json_%": round(100 * valid / n, 1),
        "passes_all_rules_%": round(100 * passed / n, 1),
        "first_step_<=5min_%": round(100 * first_ok / max(1, step_n - clarify_n), 1),
        "vague_goal_asks_question_%": round(100 * clarify_ok / clarify_n, 1) if clarify_n else None,
        "avg_words_per_step": round(statistics.mean(words), 1) if words else None,
        "followups_pass_%": (lambda L: round(100 * sum(L) / len(L), 1) if L else None)([x for m in ("question", "support", "explain", "another", "smaller") for x in by_mode.get(m, [])]),
        "avg_words_per_reply": round(statistics.mean(reply_words), 1) if reply_words else None,
        "pass_by_type_%": {m: round(100 * sum(v) / len(v), 1) for m, v in sorted(by_mode.items())},
        "top_problems": sorted(problems.items(), key=lambda kv: -kv[1])[:4],
    }


def table(results):
    keys = ["valid_json_%", "passes_all_rules_%", "first_step_<=5min_%", "vague_goal_asks_question_%", "followups_pass_%", "avg_words_per_step", "avg_words_per_reply"]
    out = ["| Model | " + " | ".join(keys) + " |", "|---|" + "---|" * len(keys)]
    for r in results:
        out.append(f"| {r['model']} | " + " | ".join(str(r[k]) for k in keys) + " |")
    return "\n".join(out)


def groq_replies(model, items):
    import os, time
    from groq import Groq
    c = Groq(api_key=os.environ["GROQ_API_KEY"])
    out = []
    for it in items:
        txt = ""
        for _ in range(3):
            try:
                r = c.chat.completions.create(model=model, temperature=0.4, max_tokens=700, extra_body={"reasoning_effort": "low"},
                                              messages=[{"role": "system", "content": it["system"]}, {"role": "user", "content": it["user"]}])
                txt = r.choices[0].message.content or ""
                break
            except Exception as e:
                time.sleep(8)
        out.append(txt)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--groq", default="")
    ap.add_argument("--test", default="data/test_reviewed.jsonl")
    a = ap.parse_args()
    items = load_test(a.test)
    if a.groq:
        res = score(a.groq + " (what the app uses today)", groq_replies(a.groq, items), items)
        print(table([res])); print(res["top_problems"])
