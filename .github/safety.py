#!/usr/bin/env python3
"""Safety check for one repo. The master copy is ryuksays/skills, templates/safety; do not edit it elsewhere.

  keys      no password-like key in the files or anywhere in the history
  flaws     no known serious flaw (osv.dev) in the add-ons that run in the product
  live      every address in .github/live.txt answers and shows the expected words

Ends with exit code 1 when something is wrong OR could not be checked. Python 3.11+, standard library only.
Accepted risks: .github/safety-accepted.txt, one a line:  add-on or flaw id | YYYY-MM-DD (end) | reason
Live addresses: .github/live.txt, one a line:             https://address | words the page must contain
"""
import datetime
import json
import pathlib
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request

# The edges around the first two keep chance runs of letters inside embedded pictures and fonts from counting.
KEYS = r"(^|[^A-Za-z0-9+/])(AIza[0-9A-Za-z_-]{35}|AKIA[0-9A-Z]{16})([^A-Za-z0-9+/]|$)|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40}|xox[baprs]-[A-Za-z0-9-]{20}|sk-ant-[A-Za-z0-9_-]{30}|sk-proj-[A-Za-z0-9_-]{30}|rzp_live_[A-Za-z0-9]{14}|sk_live_[A-Za-z0-9]{20}"
OSV = "https://api.osv.dev/v1/"
MAX_ADDONS, MAX_FLAWS, MAX_LIVE, TRIES = 5000, 300, 20, 3
SKIP = {"node_modules", ".git", ".venv", "target", "dist"}


def fetch(url, body=None):
    """One request, three tries. Returns text; raises OSError when it can't be had."""
    for attempt in range(TRIES):
        try:
            req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "User-Agent": "safety-check"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read(5_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429 or attempt == TRIES - 1:
                raise
        except OSError:
            if attempt == TRIES - 1:
                raise
        time.sleep(3 * (attempt + 1))


def rows(path, columns):
    """Lines of a small table file; a line with a missing column stops the check instead of being skipped."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            cells = [c.strip() for c in line.split("|", columns - 1)]
            if len(cells) != columns or not all(cells):
                raise ValueError(f"{path.name}: this line needs {columns} parts divided by | : {line[:80]}")
            out.append(cells)
    return out


def check_keys(root):
    """Names the place, never the key."""
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, errors="replace", timeout=300)
    now = git("grep", "-nIE", "-e", KEYS, "--", ".")
    if now.returncode > 1:
        return [f"keys: could not be checked ({now.stderr.strip()[:100]})"]
    found = [":".join(l.split(":")[:2]) for l in now.stdout.splitlines()]
    past = git("log", "--all", "--format=%h", "--extended-regexp", "-G", KEYS)
    if past.returncode:
        return [f"keys: the history could not be checked ({past.stderr.strip()[:100]})"]
    bad = [f"keys: a key stands in {f}. Take it out and make a new one" for f in found]
    if not found and past.stdout.strip():
        bad.append(f"keys: an older version holds a key (commit {past.stdout.split()[0]}). It counts as leaked: make a new one")
    return bad


def addons(root):
    """{(ecosystem, name, version): runs in the product?} from every lock file in the repo."""
    out = {}
    def add(eco, name, version, product):
        out[(eco, name, version)] = out.get((eco, name, version), False) or product
    for p in sorted(root.rglob("*")):
        if SKIP & set(p.relative_to(root).parts[:-1]) or not p.is_file():
            continue
        if p.name == "package-lock.json":
            for where, info in json.loads(p.read_text(encoding="utf-8")).get("packages", {}).items():
                if "node_modules/" in where and info.get("version") and not info.get("link"):
                    add("npm", info.get("name") or where.split("node_modules/")[-1], info["version"], not (info.get("dev") or info.get("devOptional")))
        elif p.name == "Cargo.lock":
            for k in tomllib.loads(p.read_text(encoding="utf-8")).get("package", []):
                if k.get("source"):
                    add("crates.io", k["name"], k["version"], True)
        elif re.fullmatch(r"requirements[\w-]*\.txt", p.name):
            for m in re.finditer(r"^([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([^\s;#]+)", p.read_text(encoding="utf-8"), re.M):
                add("PyPI", m[1], m[2], "dev" not in p.name)
    return out


def severity(v):
    if any((a.get("database_specific") or {}).get("informational") for a in v.get("affected", [])):
        return "NOTE"
    return str((v.get("database_specific") or {}).get("severity") or "UNKNOWN").upper()


def check_flaws(root, today, ask=fetch):
    found = addons(root)
    if len(found) > MAX_ADDONS:
        return [f"flaws: {len(found)} add-ons, more than the {MAX_ADDONS} this check can look at"], []
    keys, hits = list(found), {}
    for i in range(0, len(keys), 500):
        part = keys[i:i + 500]
        reply = json.loads(ask(OSV + "querybatch", {"queries": [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in part]}))["results"]
        if len(reply) != len(part):
            return ["flaws: osv.dev answered only in part"], []
        for k, r in zip(part, reply):
            for v in (r or {}).get("vulns", []):
                hits.setdefault(v["id"], []).append(k)
    if len(hits) > MAX_FLAWS:
        return [f"flaws: {len(hits)} known flaws, more than {MAX_FLAWS}. Update the add-ons first"], []
    accepted, bad, notes = {}, [], []
    for name, until, reason in rows(root / ".github" / "safety-accepted.txt", 3):
        accepted[name] = (datetime.date.fromisoformat(until), reason)
    for fid, where in sorted(hits.items()):
        v = json.loads(ask(OSV + "vulns/" + fid))
        if v.get("withdrawn"):
            continue
        level = severity(v)
        for eco, name, version in where:
            line = f"{name} {version}: {(v.get('summary') or 'no description')[:90]} ({fid}, {level.lower()})"
            ok = accepted.get(name) or accepted.get(fid)
            if level not in ("HIGH", "CRITICAL", "UNKNOWN") or not found[(eco, name, version)]:
                notes.append(line + ("" if found[(eco, name, version)] else " [only used while building]"))
            elif ok and ok[0] >= today:
                notes.append(f"{line} [accepted until {ok[0]}: {ok[1]}]")
            else:
                bad.append("flaws: " + line + (f" [accepted only until {ok[0]}]" if ok else ""))
    return bad, notes + [f"{len(found)} add-ons looked at"]


def check_live(root, get=fetch):
    bad, listed = [], rows(root / ".github" / "live.txt", 2)
    if len(listed) > MAX_LIVE:
        return [f"live: more than {MAX_LIVE} addresses"]
    for url, words in listed:
        try:
            if words not in get(url):
                bad.append(f"live: {url} answers, but without the words '{words}'")
        except OSError as e:
            bad.append(f"live: {url} does not answer ({str(e)[:80]})")
    return bad


def main(root):
    bad, notes = [], []
    for name, job in (("keys", lambda: (check_keys(root), [])), ("flaws", lambda: check_flaws(root, datetime.date.today())), ("live", lambda: (check_live(root), []))):
        try:
            b, n = job()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            b, n = [f"{name}: could not be checked ({type(e).__name__}: {str(e)[:120]})"], []
        bad += b
        notes += n
        print(f"{name}: {'WRONG' if b else 'ok'}")
    for n in notes:
        print("  note ", n)
    for b in bad:
        print("  WRONG", b)
    print("SAFETY FAILED" if bad else "SAFETY PASSED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()))
