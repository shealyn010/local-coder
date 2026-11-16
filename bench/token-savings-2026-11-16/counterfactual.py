"""Estimate cloud tokens with vs. without local-coder delegation for one Claude Code transcript.

Pricing weights (relative to 1 uncached input token, Opus-class list prices): input 1, cache write 1.25,
cache read 0.1, output 5. Characters -> tokens: code/text ~3.5 chars per token (mixed Chinese ~2).
"""
import json
import sys

W = {"input": 1.0, "cache_write": 1.25, "cache_read": 0.1, "output": 5.0}
CH = 3.5

path = sys.argv[1]
turns = []          # (message id) in order, deduped
calls = {}          # tool_use_id -> (name, input, turn_index)
results = {}        # tool_use_id -> result text
compactions = []
for line in open(path, encoding="utf-8"):
    try:
        d = json.loads(line)
    except ValueError:
        continue
    if d.get("isCompactSummary") or (d.get("type") == "system" and "compact" in str(d.get("subtype", ""))):
        compactions.append(len(turns))
    m = d.get("message") or {}
    if not isinstance(m, dict):
        continue
    if d.get("type") == "assistant" and m.get("usage"):
        mid = m.get("id")
        if not turns or turns[-1] != mid:
            if mid not in turns[-3:]:
                turns.append(mid)
    for c in m.get("content") or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "tool_use" and "local-coder" in (c.get("name") or ""):
            calls[c["id"]] = (c["name"].split("__")[-1], c.get("input", {}), len(turns))
        if c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
            t = c.get("content")
            if isinstance(t, list):
                t = "".join(x.get("text", "") for x in t if isinstance(x, dict))
            results[c["tool_use_id"]] = t or ""

total_turns = len(turns)


def remaining(idx):
    """Turns after idx until the next compaction (context is dropped then) or the end."""
    later = [c for c in compactions if c > idx]
    end = later[0] if later else total_turns
    return max(0, end - idx)


actual = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}
without = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}
detail = []
for cid, (name, inp, idx) in calls.items():
    txt = results.get(cid, "")
    try:
        res = json.loads(txt)
    except ValueError:
        res = {}
    rem = remaining(idx)
    args_tok = len(json.dumps(inp, ensure_ascii=False)) / CH
    res_tok = len(txt) / CH
    # Actual cloud cost of delegating: write the call (output), receive the result (cache write once,
    # then re-read on every later turn).
    actual["output"] += args_tok
    actual["cache_write"] += args_tok + res_tok
    actual["cache_read"] += (args_tok + res_tok) * rem
    tok = res.get("local_tokens") or {}
    if name == "local_read":
        # Without delegation Claude reads the same files itself: the local prompt (minus the question/system part)
        # enters the context and is re-read every later turn; it writes a similar answer itself.
        content = max(0, int(tok.get("prompt", 0)) - 300)
        ans = len(res.get("answer", "")) / CH
        without["cache_write"] += content
        without["cache_read"] += content * rem
        without["output"] += ans
    elif name == "local_implement":
        # Without delegation Claude writes the code itself: output = the code in the diff (added lines) plus its own
        # reasoning; we assume reasoning = 1x code size (Claude thinks far less than the local model did).
        # The code it writes then stays in context like any message.
        diff = res.get("diff") or ""
        added = sum(len(l) for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")) / CH
        failed_rounds = max(0, (res.get("attempts") or 1) - 1)
        code_out = added * (1 + failed_rounds)            # Claude would also have needed a fix round when the local one did
        without["output"] += code_out * 2                 # code + reasoning
        without["cache_write"] += code_out
        without["cache_read"] += code_out * rem
    elif name == "local_digest":
        out = res.get("result")
        raw = len(out if isinstance(out, str) else json.dumps(out)) / CH
        without["cache_write"] += raw
        without["cache_read"] += raw * rem
    # local_memory / status / revert: no counterfactual (pure overhead)
    detail.append((name, idx, rem, round(args_tok), round(res_tok), tok.get("prompt", 0), tok.get("gen", 0)))


def weighted(d):
    return sum(d[k] * W[k] for k in d)


print(f"assistant turns: {total_turns}, compactions at {compactions}")
print(f"{'tool':16} {'turn':>4} {'later':>5} {'args_tok':>8} {'res_tok':>7} {'l_prompt':>8} {'l_gen':>6}")
for r in detail:
    print(f"{r[0]:16} {r[1]:4} {r[2]:5} {r[3]:8} {r[4]:7} {r[5]:8} {r[6]:6}")
print("actual (delegation overhead):", {k: round(v) for k, v in actual.items()}, "weighted:", round(weighted(actual)))
print("without delegation:          ", {k: round(v) for k, v in without.items()}, "weighted:", round(weighted(without)))
json.dump({"actual": actual, "without": without, "weights": W, "turns": total_turns, "detail": detail},
          open(sys.argv[2], "w"), indent=1)
