"""Compare bare / graph / full context arms for three modification tasks on the local model."""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from graph_context import graph_context
from local_coder.config import load_config
from local_coder.llm import LlamaClient
from local_coder.tools.implement import implement
from tasks import TASKS

X = Path(__file__).resolve().parent
BASE = X / "base"
PROJECT = "C-Users-Shealyn-AppData-Local-Temp-claude-4c333a6a77396c25-1ec839e6-6b22-4728-bfcc-7252de33e3db-scratchpad-graphexp-base"
PYTEST = f'"{sys.executable}" -m pytest -q -p no:cacheprovider --noconftest'
ALL = ["todo/models.py", "todo/storage.py", "todo/service.py", "todo/cli.py"]
cfg = load_config()
arms = sys.argv[1].split(",") if len(sys.argv) > 1 else ["bare", "graph", "full"]
only = sys.argv[2].split(",") if len(sys.argv) > 2 else list(TASKS)
results_path = X / "results.json"
results = json.loads(results_path.read_text()) if results_path.exists() else {}
gctx_cache = X / "graph_ctx.json"
gctx = json.loads(gctx_cache.read_text(encoding="utf-8")) if gctx_cache.exists() else {}

for name in only:
    t = TASKS[name]
    if name not in gctx:
        gctx[name] = graph_context(PROJECT, t["files"])
        gctx_cache.write_text(json.dumps(gctx, ensure_ascii=False, indent=1), encoding="utf-8")
    for arm in arms:
        d = X / "runs" / f"{name}__{arm}"
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(BASE, d, ignore=shutil.ignore_patterns("__pycache__", ".local-coder"))
        (d / "tests" / "test_task.py").write_text(t["visible"], encoding="utf-8")
        (d / "hidden").mkdir(exist_ok=True)
        (d / "hidden" / "test_hidden.py").write_text(t["hidden"], encoding="utf-8")
        ctx_files = [f for f in ALL if f not in t["files"]] if arm == "full" else []
        extra = gctx[name] if arm == "graph" else ""
        client = LlamaClient(cfg)
        t0 = time.time()
        r = implement(client, cfg, d, t["spec"], t["files"], f"{PYTEST} tests", context_files=ctx_files, extra_context=extra)
        hid = subprocess.run(f"{PYTEST} hidden", shell=True, cwd=d, capture_output=True, text=True)
        res = {"status": r["status"], "attempts": r["attempts"], "seconds": round(time.time() - t0),
               "local_prompt_tokens": r["local_tokens"]["prompt"], "local_gen_tokens": r["local_tokens"]["gen"],
               "hidden": (hid.stdout.strip().splitlines() or ["?"])[-1], "error": r.get("error")}
        (d / "hidden_output.txt").write_text(hid.stdout + hid.stderr, encoding="utf-8")
        results[f"{name}__{arm}"] = res
        results_path.write_text(json.dumps(results, indent=1), encoding="utf-8")
        print(name, arm, json.dumps(res), flush=True)
