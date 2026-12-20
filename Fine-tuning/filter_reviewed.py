import argparse, csv, json, sys, zlib
from pathlib import Path
import rules

ap = argparse.ArgumentParser()
ap.add_argument("--only-reviewed", action="store_true", help="keep ONLY rows you marked 1 (or fixed); unmarked rows are dropped")
args = ap.parse_args()
OUT = Path("data")
MARK, FIX = "human_ok (1 or 0)", "your_fix (optional)"
rows = list(csv.DictReader((OUT / "review.csv").open(encoding="utf-8-sig")))
extra_file = OUT / "my_examples.csv"
if extra_file.exists():
    have = {r["id"] for r in rows}
    rows += [r for r in csv.DictReader(extra_file.open(encoding="utf-8-sig")) if r.get("id") not in have]
raw = [json.loads(l) for l in (OUT / "raw.jsonl").open(encoding="utf-8")]
by_id = {str(i): r for i, r in enumerate(raw)}
kept, dropped, fixed = 0, 0, 0
final, mine = {}, {}
for row in rows:
    rid = row["id"]
    mark = (row.get(MARK) or "").strip()
    fix = (row.get(FIX) or "").strip()
    if mark == "0" and not fix:
        dropped += 1; continue
    if args.only_reviewed and mark != "1" and not fix:
        dropped += 1; continue
    if rid in by_id:
        r = by_id[rid]
        user = r["ex"]["messages"][1]["content"]
        mode = r.get("mode")
        ex = r["ex"]
    elif not rid.isdigit():                      # a row you pasted (id M1, M2 ...): build the example from the row itself
        user = (row.get("goal") or "").replace(" | ", "\n")
        reply = (row.get("assistant_reply") or "").strip()
        if not user or not reply:
            print("row", rid, "is empty, skipped"); dropped += 1; continue
        mode = rules.infer_mode(user, fix or reply)
        ex = {"messages": [{"role": "system", "content": rules.SYSTEM_PROMPT}, {"role": "user", "content": user},
                           {"role": "assistant", "content": reply}]}
    else:
        print("row", rid, "is not in raw.jsonl, skipped"); dropped += 1; continue
    completed, shown, _ = rules.context_from_user(user)
    if fix:
        ok, problems = rules.check(fix, completed=completed, expect_clarify='"clarify"' in fix,
                                   mode=mode if mode in ("question", "another", "smaller", "support", "explain") else None, shown=shown)
        if not ok:
            print("your fix for row", rid, "breaks the rules:", problems); dropped += 1; continue
        ex["messages"][2]["content"] = json.dumps(rules.parse(fix), ensure_ascii=False); fixed += 1
    elif rid not in by_id:                       # a pasted row without a fix must pass the rules as it is
        reply_data = rules.parse(ex["messages"][2]["content"])
        ok, problems = rules.check(ex["messages"][2]["content"], completed=completed, expect_clarify='"clarify"' in ex["messages"][2]["content"],
                                   mode=mode if mode in ("question", "another", "smaller", "support", "explain") else None, shown=shown)
        if not ok:
            print("row", rid, "breaks the rules:", problems); dropped += 1; continue
        ex["messages"][2]["content"] = json.dumps(reply_data, ensure_ascii=False)
    (final if rid in by_id else mine)[rid] = ex; kept += 1
# generated rows: use the same split as the generator
counts = {}
for name in ("train", "val", "test"):
    old = [json.loads(l) for l in (OUT / f"{name}.jsonl").open(encoding="utf-8")]
    wanted = {json.dumps(e["messages"][:2], sort_keys=True) for e in old}
    n = 0
    with (OUT / f"{name}_reviewed.jsonl").open("w", encoding="utf-8") as f:
        for e in final.values():
            if json.dumps(e["messages"][:2], sort_keys=True) in wanted:
                f.write(json.dumps(e, ensure_ascii=False) + "\n"); n += 1
        # your own rows: split by goal, 80% train, 10% val, 10% test (the same goal always lands in the same file)
        for e in mine.values():
            goal = e["messages"][1]["content"].split("\n")[0].split(".")[0].lower()
            b = zlib.crc32(goal.encode()) % 10
            if (name == "test" and b == 0) or (name == "val" and b == 1) or (name == "train" and b >= 2):
                f.write(json.dumps(e, ensure_ascii=False) + "\n"); n += 1
    counts[name] = n
print(f"kept {kept} (of them {fixed} fixed by you), dropped {dropped}. Train with the *_reviewed.jsonl files.", counts)