#!/usr/bin/env python3
"""PreToolUse hook for Bash: blocks merging a branch until its tip passed /feature-review.

The feature-review skill records a reviewed tip in <git-common-dir>/feature-review/<branch with / as __>
(first line: the commit sha). Checked: `git merge <ref>` and `git pull <remote> <ref>`, with any git
global options before the subcommand (`git -C dir --no-pager merge`), in any part of a command line
(`&&`, `;`, `|`, newlines). Always allowed: merging main into a feature branch, refs already in main,
and `git merge --abort/--continue/--quit`.

Fails closed when it cannot tell what is merged: a ref built from a variable or a command substitution,
or a merge hidden inside a quoted string (`bash -c "git merge x"`, `eval`). Then Claude is asked to
write the merge as a plain command. Exit code 2 blocks the call and shows stderr to Claude.
This is a guard for merges Claude runs, not a security boundary: the user merges in their own terminal.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ALWAYS_OK_REFS = {"main", "origin/main", "master", "origin/master", "HEAD"}
CONTROL_FLAGS = {"--abort", "--continue", "--quit"}
MERGE_FLAGS_WITH_VALUE = {
    "-m", "-F", "-s", "-X", "--message", "--file", "--strategy", "--strategy-option", "--into-name",
    "--cleanup",  # not --gpg-sign: its key id is attached with `=`
}
GIT_GLOBAL_FLAGS_WITH_VALUE = {
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--exec-path",
}
SEPARATORS = {"&&", "||", ";", "|", "&", "(", ")", ";;", "|&"}
DYNAMIC = re.compile(r"[$`]")
HIDDEN_MERGE = re.compile(r"\bgit\b.*\b(merge|pull)\b", re.S)
SHELLS = {"bash", "sh", "zsh", "eval", "xargs"}  # run a string as a command
PREFIXES = {"env", "sudo", "nohup", "time", "command", "exec"}  # run the words that follow
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")  # not <<< (here-string)


def _strip_heredocs(command: str) -> str:
    """Drops here-document bodies: they are data (a script, a file's text), not commands to parse."""
    out, lines, i = [], command.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in HEREDOC.finditer(line):
            end = m.group(2)
            while i < len(lines) and lines[i].strip() != end:
                i += 1
            i += 1  # the delimiter line
    return "\n".join(out)


@dataclass
class Merge:
    ref: str
    git_dir: str | None = None  # from `git -C <dir>`, relative to the hook's cwd


@dataclass
class Parsed:
    merges: list[Merge] = field(default_factory=list)
    unclear: list[str] = field(default_factory=list)  # reasons to block without looking at git


def _tokens(command: str) -> list[str]:
    # Newlines separate commands like `;` does; inside quotes they only end up in the quoted token.
    # A backslash-newline continues the line.
    command = command.replace("\\\n", "")
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)


def _commands(tokens: list[str]) -> list[list[str]]:
    out, cur = [], []
    for t in tokens:
        if t in SEPARATORS:
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        out.append(cur)
    return out


def _positional(args: list[str], flags_with_value: set[str]) -> list[str]:
    result, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in flags_with_value:
            skip = True
        elif not a.startswith("-"):
            result.append(a)
    return result


def parse(command: str) -> Parsed:
    parsed = Parsed()
    command = _strip_heredocs(command)
    try:
        tokens = _tokens(command)
    except ValueError:  # unbalanced quotes: Bash will refuse it anyway
        return parsed

    # A merge inside a command substitution (backticks or $(...)) is not parsed: block it
    substitutions = re.findall(r"`([^`]*)`", command) + re.findall(r"\$\(((?:[^()]|\([^()]*\))*)\)", command)
    if any(HIDDEN_MERGE.search(s) for s in substitutions):
        parsed.unclear.append("a git merge/pull inside a command substitution")

    for cmd in _commands(tokens):
        while cmd and (cmd[0] in PREFIXES or cmd[0] in KEYWORDS or ASSIGNMENT.match(cmd[0])):
            cmd = cmd[1:]
        if not cmd:
            continue
        # A string run by a shell (bash -c "...", eval "...", eval $x) cannot be checked
        if cmd[0] in SHELLS and (
            any(HIDDEN_MERGE.search(t) for t in cmd[1:]) or any(DYNAMIC.search(t) for t in cmd[1:])
        ):
            parsed.unclear.append("a command run through a shell string or variable")
            continue
        if Path(cmd[0]).name != "git":
            # git as a later word (env -i git merge, sudo -u x git merge, xargs git merge): not parsed
            words = [Path(t).name for t in cmd]
            if "git" in words and {"merge", "pull"} & set(words[words.index("git"):]):
                parsed.unclear.append(f"a git merge/pull started through {cmd[0]}")
            continue
        i, git_dir = 1, None
        while i < len(cmd) and cmd[i].startswith("-"):
            if cmd[i] in GIT_GLOBAL_FLAGS_WITH_VALUE:
                if cmd[i] == "-C" and i + 1 < len(cmd):
                    git_dir = cmd[i + 1]
                i += 2
            else:
                i += 1
        if i >= len(cmd) or cmd[i] not in ("merge", "pull"):
            continue
        sub, args = cmd[i], cmd[i + 1:]
        if sub == "merge":
            if CONTROL_FLAGS & set(args):
                continue
            refs = _positional(args, MERGE_FLAGS_WITH_VALUE)
        else:  # git pull [<remote> [<ref>...]]: merges <remote>/<ref> into the current branch
            pos = _positional(args, {"-s", "-X", "--strategy", "--strategy-option", "--depth"})
            if len(pos) < 2:
                continue  # plain `git pull` / `git pull origin`: the upstream of the current branch
            remote = pos[0]
            refs = [r if remote == "." else f"{remote}/{r.split(':')[0]}" for r in pos[1:]]
        for ref in refs:
            if DYNAMIC.search(ref):
                parsed.unclear.append(f"a ref computed at run time ({ref})")
            else:
                parsed.merges.append(Merge(ref, git_dir))
    return parsed


def git(*args: str, cwd: str | Path) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ""


def problems_for(parsed: Parsed, cwd: str) -> list[str]:
    problems = list(parsed.unclear)
    for m in parsed.merges:
        if m.ref in ALWAYS_OK_REFS:
            continue
        repo = Path(cwd) / m.git_dir if m.git_dir else Path(cwd)
        tip = git("rev-parse", "--verify", "--quiet", f"{m.ref}^{{commit}}", cwd=repo)
        if not tip:
            continue  # unknown ref: git itself will refuse
        if subprocess.run(["git", "merge-base", "--is-ancestor", tip, "main"], cwd=repo).returncode == 0:
            continue  # already in main: nothing new to merge
        common = git("rev-parse", "--git-common-dir", cwd=repo)
        marks = (repo / common).resolve() / "feature-review"
        reviewed_tips = {
            f.read_text().splitlines()[0].strip() for f in marks.glob("*") if f.is_file() and f.read_text()
        } if marks.is_dir() else set()
        if tip in reviewed_tips:
            continue  # reviewed, whether named by branch, sha or tag
        name = m.ref.removeprefix("origin/").replace("/", "__")
        mark = marks / name
        reviewed = mark.read_text().splitlines()[0].strip() if mark.is_file() else ""
        state = "never reviewed" if not reviewed else f"reviewed at {reviewed[:7]}, now at {tip[:7]}"
        problems.append(f"{m.ref} ({state})")
    return problems


def main() -> int:
    data = json.load(sys.stdin)
    command = (data.get("tool_input") or {}).get("command") or ""
    if "merge" not in command and "pull" not in command:
        return 0
    problems = problems_for(parse(command), data.get("cwd") or ".")
    if problems:
        print(
            "Merge blocked: " + "; ".join(problems) + ". Run the feature-review skill on the branch first and "
            "fix or get the user's acceptance for every blocker; write the merge as a plain "
            "`git merge <branch>` command. The user can merge in their own terminal to skip the review.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
