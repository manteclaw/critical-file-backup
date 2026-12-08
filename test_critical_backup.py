#!/usr/bin/env python3
"""Tests for critical_backup.py. Run: python3 -m unittest -v

The git tests build a real throwaway repo plus a local bare remote,
so they exercise the actual stage/commit/push path end to end.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import critical_backup as cb

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
}


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, env=GIT_ENV,
                          capture_output=True, text=True, check=True)


class AllowlistTests(unittest.TestCase):
    def test_selection_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "keep.md").write_text("x")
            (root / "sub").mkdir()
            (root / "sub" / "cfg.json").write_text("{}")
            present, missing = cb.select_files(
                root, ["keep.md", "sub/cfg.json", "gone.txt"])
            self.assertEqual(present, ["keep.md", "sub/cfg.json"])
            self.assertEqual(missing, ["gone.txt"])

    def test_load_allowlist_skips_comments_and_blanks(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "list.txt"
            f.write_text("# comment\n\nkeep.md\n  spaced.txt  \n#x\n")
            self.assertEqual(cb.load_allowlist(f),
                             ["keep.md", "spaced.txt"])


class PushCommandTests(unittest.TestCase):
    def test_no_force_by_default(self):
        cmd = cb.build_push_command("backup", "main")
        self.assertEqual(cmd, ["git", "push", "backup", "main"])
        self.assertNotIn("--force", cmd)

    def test_force_only_when_opted_in(self):
        cmd = cb.build_push_command("backup", "main", force=True)
        self.assertEqual(cmd[-1], "--force")
        self.assertEqual(cmd.count("--force"), 1)


class GitBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.remote = base / "remote.git"
        git("init", "--bare", str(self.remote), cwd=base)
        self.root = base / "work"
        git("init", "-b", "main", str(self.root), cwd=base)
        git("config", "user.name", "Test", cwd=self.root)
        git("config", "user.email", "test@example.invalid", cwd=self.root)
        git("remote", "add", "backup", str(self.remote), cwd=self.root)
        (self.root / "critical.md").write_text("v1")
        (self.root / "scratch.txt").write_text("not backed up")
        git("add", "critical.md", "scratch.txt", cwd=self.root)
        git("commit", "-m", "initial", cwd=self.root)
        git("push", "backup", "main", cwd=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def remote_head(self):
        r = subprocess.run(
            ["git", "--git-dir", str(self.remote), "rev-parse", "main"],
            capture_output=True, text=True)
        return r.stdout.strip()

    def test_dry_run_does_not_push_or_commit(self):
        before_remote = self.remote_head()
        before_local = git("rev-parse", "HEAD", cwd=self.root).stdout.strip()
        (self.root / "critical.md").write_text("v2")
        out = cb.git_backup(self.root, ["critical.md"], [],
                            dry_run=True)
        self.assertIn("[dry-run]", out)
        self.assertEqual(self.remote_head(), before_remote)
        self.assertEqual(
            git("rev-parse", "HEAD", cwd=self.root).stdout.strip(),
            before_local)

    def test_real_backup_pushes_only_allowlisted(self):
        (self.root / "critical.md").write_text("v2")
        (self.root / "scratch.txt").write_text("changed but not listed")
        out = cb.git_backup(self.root, ["critical.md"], [])
        self.assertIn("pushed", out)
        tree = git("--git-dir", str(self.remote), "ls-tree", "-r",
                   "--name-only", "main", cwd=self.root).stdout
        # scratch.txt was in the initial commit, so check the backup
        # commit itself only touched the allowlisted file:
        changed = git("--git-dir", str(self.remote), "diff-tree",
                      "--no-commit-id", "--name-only", "-r", "main",
                      cwd=self.root).stdout
        self.assertEqual(changed.strip(), "critical.md")
        self.assertIn("critical.md", tree)

    def test_no_remote_reports_clearly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git("init", "-b", "main", str(root), cwd=tmp)
            (root / "a.txt").write_text("x")
            out = cb.git_backup(root, ["a.txt"], [])
            self.assertIn("No 'backup' remote", out)


if __name__ == "__main__":
    unittest.main()
