"""List every local-coder call in a Claude Code transcript with its local token usage and result size."""
import json
import sys

calls, rows = {}, []
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        d = json.loads(line)
    except ValueError:
        continue
    m = d.get("message") or {}
    if not isinstance(m, dict):
        continue
    for c in m.get("content") or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "tool_use" and "local-coder" in (c.get("name") or ""):
            calls[c["id"]] = (c["name"].split("__")[-1], c.get("input", {}))
        if c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
            name, inp = calls[c["tool_use_id"]]
            txt = c.get("content")
            if isinstance(txt, list):
                txt = "".join(x.get("text", "") for x in txt if isinstance(x, dict))
            txt = txt or ""
            try:
                res = json.loads(txt)
            except ValueError:
                res = {}
            tok = res.get("local_tokens") or {}
            files = inp.get("files") or inp.get("paths") or []
            rows.append({
                "tool": name, "status": res.get("status", "?"), "attempts": res.get("attempts"),
                "l_prompt": int(tok.get("prompt", 0)), "l_gen": int(tok.get("gen", 0)),
                "result_chars": len(txt), "diff_chars": len(res.get("diff") or ""),
                "args_chars": len(json.dumps(inp, ensure_ascii=False)), "files": ",".join(files)[:70],
                "error": (res.get("error") or "")[:80],
            })
print(f"{'tool':10} {'status':7} {'att':>3} {'l_prompt':>8} {'l_gen':>7} {'res_ch':>7} {'diff_ch':>7} {'args_ch':>7}  files / error")
for r in rows:
    print(f"{r['tool']:10} {r['status']:7} {str(r['attempts'] or ''):>3} {r['l_prompt']:8} {r['l_gen']:7} {r['result_chars']:7} "
          f"{r['diff_chars']:7} {r['args_chars']:7}  {r['files']} {r['error']}")
tot = {k: sum(r[k] for r in rows) for k in ("l_prompt", "l_gen", "result_chars", "diff_chars", "args_chars")}
print("TOTAL", json.dumps(tot))
json.dump(rows, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
