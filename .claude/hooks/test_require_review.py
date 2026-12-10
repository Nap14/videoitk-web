"""Tests for the merge hook's command parsing: python3 -m unittest discover -s .claude/hooks"""
import importlib.util
import sys
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("require_review", Path(__file__).with_name("require-review.py"))
hook = importlib.util.module_from_spec(_spec)
sys.modules["require_review"] = hook  # dataclasses look the module up by name
_spec.loader.exec_module(hook)


def refs(command: str) -> list[str]:
    return [m.ref for m in hook.parse(command).merges]


def unclear(command: str) -> bool:
    return bool(hook.parse(command).unclear)


class ParseTest(unittest.TestCase):
    def test_plain_and_chained_merges(self):
        self.assertEqual(refs("git merge feat/x"), ["feat/x"])
        self.assertEqual(refs('git checkout main && git merge --no-ff -m "Merge feat/x" feat/x'), ["feat/x"])

    def test_git_global_options_before_merge(self):
        self.assertEqual(refs("git --no-pager merge feat/x"), ["feat/x"])
        self.assertEqual(refs("git -C ../repo --no-pager -c core.pager=cat merge feat/x"), ["feat/x"])
        self.assertEqual(hook.parse("git -C ../repo merge feat/x").merges[0].git_dir, "../repo")
        self.assertEqual(refs("git --git-dir .git merge feat/x"), ["feat/x"])

    def test_newline_separates_commands(self):
        self.assertEqual(refs("git merge --abort\ngit merge feat/x"), ["feat/x"])
        self.assertEqual(refs("git merge main\ngit merge feat/x"), ["main", "feat/x"])

    def test_control_flags_allow_only_their_own_merge(self):
        self.assertEqual(refs("git merge --abort"), [])
        self.assertEqual(refs("git merge --continue; git merge feat/x"), ["feat/x"])

    def test_flags_with_values_are_not_refs(self):
        self.assertEqual(refs("git merge --into-name main -s ort -X theirs feat/x"), ["feat/x"])

    def test_pull_of_a_branch(self):
        self.assertEqual(refs("git pull . feat/x"), ["feat/x"])
        self.assertEqual(refs("git pull origin feat/x"), ["origin/feat/x"])
        self.assertEqual(refs("git pull"), [])
        self.assertEqual(refs("git pull --rebase origin"), [])

    def test_prefixes_are_skipped(self):
        self.assertEqual(refs("GIT_PAGER=cat env git merge feat/x"), ["feat/x"])

    def test_fails_closed_when_the_ref_is_not_literal(self):
        self.assertTrue(unclear("git merge $BRANCH"))
        self.assertTrue(unclear("git merge $(git branch --show-current)"))
        self.assertTrue(unclear('bash -c "git merge feat/x"'))
        self.assertTrue(unclear("eval 'git merge feat/x'"))

    def test_text_that_only_mentions_a_merge_is_ignored(self):
        self.assertFalse(unclear('git commit -m "git merge feat/x later"'))
        self.assertEqual(refs('echo "git merge feat/x"'), [])
        self.assertFalse(unclear('gh pr create --body "then git merge feat/x"'))
        self.assertEqual(refs("grep -n merge file.txt"), [])


if __name__ == "__main__":
    unittest.main()
