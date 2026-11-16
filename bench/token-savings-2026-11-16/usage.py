import json, sys, collections
def summarize(path):
    seen = {}
    models = collections.Counter()
    tools = collections.Counter()
    first = last = None
    for line in open(path, encoding="utf-8"):
        try: d = json.loads(line)
        except ValueError: continue
        ts = d.get("timestamp")
        if ts: first = first or ts; last = ts
        m = d.get("message") or {}
        if d.get("type") == "assistant" and isinstance(m, dict) and m.get("usage"):
            mid = m.get("id") or d.get("uuid")
            seen[mid] = (m.get("model"), m["usage"])
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    tools[c.get("name")] += 1
    tot = collections.Counter()
    for model, u in seen.values():
        models[model] += 1
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            tot[k] += int(u.get(k) or 0)
    return {"calls": len(seen), "models": dict(models), **tot, "first": first, "last": last, "tools": tools}
for p in sys.argv[1:]:
    r = summarize(p)
    t = r.pop("tools")
    print(p.split("/")[-1], json.dumps(r))
    print("   local-coder tool calls:", {k: v for k, v in t.items() if "local" in (k or "")}, "| total tool calls:", sum(t.values()), "| Agent:", t.get("Agent", 0))
