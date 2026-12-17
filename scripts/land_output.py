"""
Lander rutinernes output fra en claude/*-branch paa main.

Rutinerne (Claude Code Routines) kan kun skrive til deres egen claude/*-branch.
Workflowet land_routine_output.yml koerer dette script fra en checkout af main:

    python scripts/land_output.py <sha>      # land filer fra commit <sha>
    python scripts/land_output.py --selftest

Kun dagens gyldige JSON-outputfiler kopieres. Alt andet (isaer data.json, kode og
workflows) ignoreres, saa en rutine aldrig kan aendre state eller kode via denne vej.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

DATED = re.compile(
    r"^(?:screening|(?:us/)?(?:analysis|decisions|knowledge_cleanup_reports))/(\d{4}-\d\d-\d\d)\.json$"
)
KNOWLEDGE = re.compile(r"^(us/)?knowledge/[A-Za-z0-9._-]+\.json$")
# Noegle der skal findes (og vaere ikke-tom) foer filen er brugbar for naeste led.
REQUIRED = {"screening": "selected", "analysis": "stocks", "decisions": "decisions"}


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], check=check, capture_output=True)


def blob(rev: str, path: str) -> bytes | None:
    r = git("show", f"{rev}:{path}", check=False)
    return r.stdout if r.returncode == 0 else None


def problem(path: str, raw: bytes, today: str) -> str | None:
    """Returnerer fejltekst hvis indholdet ikke maa landes, ellers None."""
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        return f"ugyldig JSON: {e}"
    if not isinstance(doc, dict):
        return "forventede et JSON-objekt"
    if DATED.match(path):
        if doc.get("date") != today:
            return f"date={doc.get('date')!r}, forventede {today}"
        key = REQUIRED.get(path.split("/")[-2])
        if key and not doc.get(key):
            return f"mangler eller tom '{key}'"
    return None


def land(sha: str, today: str) -> int:
    base = git("merge-base", "HEAD", sha).stdout.decode().strip()
    changed = git("diff", "--name-only", "--no-renames", "--diff-filter=AM", base, sha).stdout.decode().splitlines()
    staged, errors = [], []
    for path in changed:
        m = DATED.match(path)
        k = KNOWLEDGE.match(path)
        if k:
            # Videnbasen maa kun roeres af KB Cleanup, som altid afleverer dagens rapport.
            if f"{k.group(1) or ''}knowledge_cleanup_reports/{today}.json" not in changed:
                print(f"IGNORERET {path}: ingen cleanup-rapport i samme branch")
                continue
            if blob("HEAD", path) != blob(base, path):
                print(f"IGNORERET {path}: aendret paa main siden rutinen startede")
                continue
        elif not m or m.group(1) != today:
            print(f"IGNORERET {path}: ikke dagens output")
            continue
        raw = blob(sha, path)
        if raw == blob("HEAD", path):
            continue
        err = problem(path, raw or b"", today)
        if err:
            errors.append(f"{path}: {err}")
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(raw)
        git("add", "--", path)
        staged.append(path)
    for e in errors:
        print(f"::error::AFVIST {e}")
    if staged:
        git("commit", "-m", f"Rutine-output {today}: {', '.join(staged[:3])}" + (" m.fl." if len(staged) > 3 else ""))
        for attempt in range(5):
            if git("push", "origin", "HEAD:main", check=False).returncode == 0:
                break
            time.sleep(3 * (attempt + 1))
            git("pull", "--rebase", "origin", "main")
        else:
            errors.append("push til main fejlede 5 gange")
            print("::error::push til main fejlede 5 gange")
    print(f"LANDET {len(staged)}: {staged}")
    return 1 if errors else 0


def selftest() -> None:
    day = "2026-01-02"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        start = os.getcwd()
        try:
            git("init", "--bare", "-b", "main", f"{tmp}/o.git")
            git("clone", f"{tmp}/o.git", f"{tmp}/w")
            os.chdir(f"{tmp}/w")
            git("config", "user.name", "t"); git("config", "user.email", "t@t")
            git("config", "core.autocrlf", "false")

            def put(path, text):
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)

            def branch(files):
                git("checkout", "-q", "-B", "claude/x", "main")
                for p, t in files.items():
                    put(p, t)
                git("add", "-A"); git("commit", "-m", "out")
                sha = git("rev-parse", "HEAD").stdout.decode().strip()
                git("checkout", "-q", "main")
                return sha

            put("data.json", "{}"); put("knowledge/A.json", '{"news":[1]}')
            git("add", "-A"); git("commit", "-m", "seed"); git("push", "origin", "main")

            good = json.dumps({"date": day, "decisions": [{"symbol": "A"}]})
            sha = branch({"decisions/2026-01-02.json": good, "data.json": '{"x":1}', "evil.py": "x",
                          "decisions/2026-01-01.json": good, "knowledge/A.json": '{"news":[]}'})
            # main flytter sig imens: push skal rebase og lykkes
            git("clone", f"{tmp}/o.git", f"{tmp}/w2")
            os.chdir(f"{tmp}/w2")
            git("config", "user.name", "t"); git("config", "user.email", "t@t")
            put("other.txt", "x"); git("add", "-A"); git("commit", "-m", "race"); git("push", "origin", "main")
            os.chdir(f"{tmp}/w")
            assert land(sha, day) == 0
            assert blob("origin/main", "decisions/2026-01-02.json") == good.encode()
            assert blob("origin/main", "data.json") == b"{}"
            assert blob("origin/main", "evil.py") is None
            assert blob("origin/main", "decisions/2026-01-01.json") is None
            assert blob("origin/main", "knowledge/A.json") == b'{"news":[1]}'

            for bad in ("[PLACEHOLDER]", "[]", json.dumps({"date": day, "stocks": {}}),
                        json.dumps({"date": "2026-01-01", "stocks": {"A": 1}})):
                assert land(branch({"us/analysis/2026-01-02.json": bad}), day) == 1, bad
            assert blob("origin/main", "us/analysis/2026-01-02.json") is None

            sha = branch({"knowledge/A.json": '{"news":[]}',
                          "knowledge_cleanup_reports/2026-01-02.json": json.dumps({"date": day})})
            assert land(sha, day) == 0
            assert blob("origin/main", "knowledge/A.json") == b'{"news":[]}'
        finally:
            os.chdir(start)
    print("selftest OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        sys.exit(land(sys.argv[1], datetime.now(timezone.utc).strftime("%Y-%m-%d")))
