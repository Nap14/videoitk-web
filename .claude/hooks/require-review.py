#!/usr/bin/env python3
"""PreToolUse hook for Bash: blocks `git merge <branch>` until the branch tip passed /feature-review.

The feature-review skill records a reviewed tip in <git-common-dir>/feature-review/<branch with / as __>
(first line: the commit sha). Merging main (or origin/main) into a feature branch is always allowed, and
so are `git merge --abort/--continue/--quit`. Exit code 2 blocks the call and shows stderr to Claude.
The user can always merge in their own terminal; this only guards merges Claude runs.
"""
import json
import shlex
import subprocess
import sys
from pathlib import Path

ALWAYS_OK_REFS = {"main", "origin/main", "master", "origin/master", "HEAD"}
CONTROL_FLAGS = {"--abort", "--continue", "--quit"}
FLAGS_WITH_VALUE = {"-m", "-F", "-s", "-X", "--message", "--file", "--strategy", "--strategy-option"}
SEPARATORS = {"&&", "||", ";", "|", "&", "(", ")"}


def git(*args: str, cwd: str) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ""


def merged_refs(command: str) -> list[str]:
    """Branch names passed to every `git merge` in a shell command line."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:  # unbalanced quotes: let Bash report it
        return []
    refs: list[str] = []
    i = 0
    while i < len(tokens):
        if tokens[i] != "git":
            i += 1
            continue
        j = i + 1
        while j < len(tokens) and tokens[j] in ("-C", "-c"):  # git -C <dir> / -c key=val
            j += 2
        if j >= len(tokens) or tokens[j] != "merge":
            i = j
            continue
        args, j = [], j + 1
        while j < len(tokens) and tokens[j] not in SEPARATORS:
            args.append(tokens[j])
            j += 1
        i = j
        if CONTROL_FLAGS & set(args):
            continue
        skip = False
        for a in args:
            if skip:
                skip = False
            elif a in FLAGS_WITH_VALUE:
                skip = True
            elif not a.startswith("-"):
                refs.append(a)
    return refs


def main() -> int:
    data = json.load(sys.stdin)
    command = (data.get("tool_input") or {}).get("command") or ""
    if "merge" not in command:
        return 0
    cwd = data.get("cwd") or "."
    common = git("rev-parse", "--git-common-dir", cwd=cwd)
    if not common:
        return 0
    marks = (Path(cwd) / common).resolve() / "feature-review"

    problems = []
    for ref in merged_refs(command):
        if ref in ALWAYS_OK_REFS:
            continue
        tip = git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=cwd)
        if not tip:
            continue  # unknown ref: git itself will refuse
        already_in = subprocess.run(["git", "merge-base", "--is-ancestor", tip, "main"], cwd=cwd)
        if already_in.returncode == 0:
            continue  # already in main: nothing new to merge
        name = ref.removeprefix("origin/").replace("/", "__")
        mark = marks / name
        reviewed = mark.read_text().splitlines()[0].strip() if mark.is_file() else ""
        if reviewed != tip:
            state = "never reviewed" if not reviewed else f"reviewed at {reviewed[:7]}, now at {tip[:7]}"
            problems.append(f"{ref} ({state})")

    if problems:
        print(
            "Merge blocked: " + "; ".join(problems) + ". Run the feature-review skill on that branch first "
            "and fix or get the user's acceptance for every blocker. The user can merge in their own "
            "terminal if they want to skip the review.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
