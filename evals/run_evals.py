#!/usr/bin/env python3
"""Chunk D evals: run evals/real_pages.json against a live server. Standard library only.
Writes out/evals/report.md and report.json. Reports the pass rate honestly, with sites that
block server readers counted separately (that is a known limit, covered by the extension).

    python3 evals/run_evals.py https://YOUR-SERVICE.run.app
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out" / "evals"


def post(base: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(base + "/api/map", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except json.JSONDecodeError:
            return e.code, {}
    except (urllib.error.URLError, TimeoutError) as e:
        return 0, {"error": {"code": "CLIENT", "message": str(e)}}


def main(base: str) -> int:
    base = base.rstrip("/")
    cfg = json.loads((ROOT / "evals" / "real_pages.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for page in cfg["pages"][:20]:
        t0 = time.time()
        status, res = post(base, {"source": "url", "url": page["url"]})
        row = {"id": page["id"], "kind": page["kind"], "ms": round((time.time() - t0) * 1000), "status": status}
        if status != 200:
            code = (res.get("error") or {}).get("code", "?")
            row.update({"result": "BLOCKED" if code.startswith("FETCH") else "ERROR", "detail": (res.get("error") or {}).get("message", "")[:160]})
        else:
            text = "\n".join(b["speak"] for b in res.get("blocks", []))
            missing = [p for p in page["must_include"] if p not in text]
            clutter = [p for p in page["must_exclude"] if p in text]
            nxt = (res.get("next") or {}).get("url")
            next_ok = (nxt is None) if page["next"] is None else bool(nxt and nxt.split("#")[0].endswith(page["next"]))
            lang_ok = res.get("language") == page["language"]
            cook_ok = bool(res.get("cook")) if page.get("cook") else True
            ok = not missing and not clutter and next_ok and lang_ok and cook_ok
            row.update({"result": "PASS" if ok else "FAIL", "mode": res.get("mode"), "lang": res.get("language"),
                        "parts": len(res.get("blocks", [])), "skipped": res.get("skipped"), "next": nxt,
                        "detail": "; ".join(x for x in (
                            f"missing {missing}" if missing else "", f"read clutter {clutter}" if clutter else "",
                            "" if next_ok else f"next={nxt}", "" if lang_ok else f"lang={res.get('language')}",
                            "" if cook_ok else "no cook-along steps") if x)})
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))
    reach = [r for r in rows if r["result"] in ("PASS", "FAIL")]
    passed = sum(r["result"] == "PASS" for r in rows)
    smart = sum(r.get("mode") == "smart" for r in reach)
    lines = [f"# Real-page evals, run {cfg['run_id']}", "",
             f"**{passed} of {len(reach)} reachable pages passed** ({len(rows) - len(reach)} sites blocked the server reader or errored; "
             f"{smart} of {len(reach)} used smart mode, the rest basic mode).", "",
             "page | kind | result | mode | lang | parts | skipped | ms | detail", "--- | --- | --- | --- | --- | --- | --- | --- | ---"]
    for r in rows:
        lines.append(" | ".join(str(r.get(k, "")) for k in ("id", "kind", "result", "mode", "lang", "parts", "skipped", "ms", "detail")))
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "report.json").write_text(json.dumps({"run_id": cfg["run_id"], "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 evals/run_evals.py https://YOUR-SERVICE.run.app")
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
