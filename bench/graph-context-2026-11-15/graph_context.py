"""Build 'related code' context for files-to-change from a codebase-memory-mcp graph (prototype)."""
import json
import subprocess

CBM = r"D:\models\codebase-memory-mcp\v0.12.1\bin\codebase-memory-mcp.exe"


def cbm(tool: str, **args) -> dict:
    cmd = [CBM, "cli", "--quiet", tool, "--format", "json"]
    for k, v in args.items():
        cmd += [f"--{k.replace('_', '-')}", str(v)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=120).stdout or ""
    try:
        return json.loads(out[out.index("{"):])
    except ValueError:
        return {}


def _qns(table: dict) -> list[str]:
    res = []
    for g in table.get("groups", []):
        for row in g["rows"]:
            res.append(f"{g['qn_prefix']}.{row[0]}" if g["qn_prefix"] else row[0])
    return res


def graph_context(project: str, files: list[str], budget_tokens: int = 3000, max_lines: int = 40) -> str:
    own: list[str] = []
    for f in files:
        outline = cbm("get_file_outline", project=project, file_path=f)
        cols = outline.get("cols") or ["name", "label", "lines", "qn"]
        for row in outline.get("rows", outline.get("results", [])):
            r = dict(zip(cols, row)) if isinstance(row, list) else row
            if r.get("label") in ("Function", "Method"):
                own.append(r["qn"] if r["qn"].startswith(project) else f"{project}.{r['qn']}")
    related: list[str] = []
    for qn in own:
        tr = cbm("trace_path", project=project, function_name=qn, direction="both", depth=1)
        for q in _qns(tr.get("callees", {})) + _qns(tr.get("callers", {})):
            q = q if q.startswith(project) else f"{project}.{q}"
            if q not in related and q not in own and ".builtins." not in f".{q[len(project) + 1:]}":
                related.append(q)
    blocks, used = [], 0
    for q in related:
        sn = cbm("get_code_snippet", project=project, qualified_name=q)
        path = sn.get("file_path", "")
        if any(path.replace("\\", "/").endswith(f) for f in files):
            continue
        rel = path.replace("\\", "/").split("/todo/")[-1]
        lines = sn.get("source", "").splitlines()
        src = "\n".join(lines[:max_lines]) + ("\n    # ... (truncated)" if len(lines) > max_lines else "")
        block = f"### {q[len(project) + 1:]}  (todo/{rel}:{sn.get('start_line')})\n```python\n{src}\n```\n"
        cost = len(block) // 3
        if used + cost > budget_tokens:
            continue
        blocks.append(block)
        used += cost
    if not blocks:
        return ""
    return ("## Related code elsewhere in the project (callers and callees of the code you may change, "
            "from a code graph; read-only)\n" + "\n".join(blocks))
