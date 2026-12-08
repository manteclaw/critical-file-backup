#!/usr/bin/env python3
"""Critical-file backup: back up only the files that would hurt to lose.

You maintain an explicit allowlist of critical files (identity,
config, the handful of scripts that define your operation). This tool
copies exactly those files — and nothing else — to a second location:

  * **git**: stage the allowlisted files in the repo at --root,
    commit, and push to a secondary remote (default remote name
    "backup").
  * **ipfs**: tar the allowlisted files and `ipfs add` the archive,
    printing the CID.

No full-workspace sync, no bulk history. Anything not on the list is
deliberately NOT backed up — maintaining the list is part of the
workflow.

Safety defaults:

  * Pushes are **normal pushes**. `--force` exists only as an explicit
    opt-in; a backup tool must never silently rewrite the remote it
    is protecting.
  * `--dry-run` prints exactly what would be staged, committed, and
    pushed, and runs no mutating command.
  * Only allowlisted paths are ever staged — unrelated working-tree
    changes are left alone.

Usage:
    python3 critical_backup.py --root ~/myproject
    python3 critical_backup.py --root ~/myproject --dry-run
    python3 critical_backup.py --root ~/myproject --target ipfs
    python3 critical_backup.py --root ~/myproject --force   # opt-in only

The allowlist (default: critical-files.txt in --root) holds one
relative path per line; blank lines and `#` comments are ignored.
See critical-files.example.txt.

Deps: python3 + git. IPFS target additionally needs the `ipfs` CLI.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def load_allowlist(path):
    """Read an allowlist file: one relative path per line, `#`
    comments and blank lines ignored."""
    entries = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            entries.append(line)
    return entries


def select_files(root, allowlist):
    """Split the allowlist into (present, missing) relative paths."""
    root = Path(root)
    present, missing = [], []
    for rel in allowlist:
        if (root / rel).is_file():
            present.append(rel)
        else:
            missing.append(rel)
    return present, missing


def build_push_command(remote, branch, force=False):
    """The push command. Force is opt-in only — never the default."""
    cmd = ["git", "push", remote, branch]
    if force:
        cmd.append("--force")
    return cmd


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)


def current_branch(root):
    r = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=root)
    branch = r.stdout.strip()
    return branch if r.returncode == 0 and branch and branch != "HEAD" else "main"


def git_backup(root, present, missing, remote="backup", branch=None,
               force=False, dry_run=False):
    root = Path(root)
    branch = branch or current_branch(root)
    push_cmd = build_push_command(remote, branch, force)

    r = run(["git", "remote", "get-url", remote], cwd=root)
    if r.returncode != 0:
        return (f"No '{remote}' remote configured in {root}. "
                f"Add one: git -C {root} remote add {remote} <url>")

    if dry_run:
        lines = [f"[dry-run] would stage {len(present)} file(s):"]
        lines += [f"[dry-run]   {rel}" for rel in present]
        lines.append(f"[dry-run] would commit and run: "
                     f"{' '.join(push_cmd)} (in {root})")
        return "\n".join(lines)

    if not present:
        return "No allowlisted files exist — nothing to back up"

    run(["git", "add", "--"] + present, cwd=root)
    staged = run(["git", "diff", "--cached", "--quiet"], cwd=root)
    if staged.returncode == 0:
        return "Allowlisted files unchanged — nothing to commit"
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    commit = run(["git", "commit", "-m", f"critical-backup {stamp}"],
                 cwd=root)
    if commit.returncode != 0:
        return f"Git commit failed: {commit.stderr.strip()[:200]}"
    push = run(push_cmd, cwd=root)
    if push.returncode != 0:
        return f"Git push failed: {push.stderr.strip()[:200]}"
    return f"Git backup pushed to '{remote}' ({branch}): " \
           f"{len(present)} file(s)"


def ipfs_backup(root, present, dry_run=False):
    root = Path(root)
    if shutil.which("ipfs") is None:
        return "IPFS not installed (ipfs CLI not on PATH)"
    if not present:
        return "No allowlisted files exist — nothing to archive"
    if dry_run:
        return (f"[dry-run] would tar {len(present)} file(s) and run: "
                f"ipfs add -q <archive.tar.gz>")
    with tempfile.TemporaryDirectory() as tmp:
        tar_path = Path(tmp) / "critical-backup.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tar:
            for rel in present:
                tar.add(root / rel, arcname=rel)
        r = run(["ipfs", "add", "-q", str(tar_path)])
    if r.returncode == 0:
        return f"IPFS backup: {r.stdout.strip()}"
    return f"IPFS add failed: {r.stderr.strip()[:200]}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Back up only allowlisted critical files, "
                    "via a secondary git remote and/or IPFS.")
    ap.add_argument("--root", default=".",
                    help="project root the allowlist paths are "
                         "relative to (default: current directory)")
    ap.add_argument("--allowlist", default=None,
                    help="allowlist file (default: critical-files.txt "
                         "in --root)")
    ap.add_argument("--remote", default="backup",
                    help="git remote name (default: backup)")
    ap.add_argument("--branch", default=None,
                    help="branch to push (default: current branch)")
    ap.add_argument("--target", choices=["git", "ipfs", "both"],
                    default="both", help="backup target (default: both)")
    ap.add_argument("--force", action="store_true",
                    help="allow force-push (default: never; a normal "
                         "push is used unless you pass this)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print what would happen; change nothing")
    ap.add_argument("--log-file", default=None,
                    help="append a JSONL run record to this file")
    args = ap.parse_args(argv)

    root = Path(args.root)
    allowlist_path = Path(args.allowlist) if args.allowlist \
        else root / "critical-files.txt"
    if not allowlist_path.is_file():
        print(f"ERROR: allowlist not found: {allowlist_path}",
              file=sys.stderr)
        return 2

    allowlist = load_allowlist(allowlist_path)
    present, missing = select_files(root, allowlist)
    for rel in missing:
        print(f"[critical-backup] WARNING: allowlisted file missing, "
              f"skipped: {rel}")

    results = {}
    if args.target in ("git", "both"):
        results["git"] = git_backup(root, present, missing,
                                    remote=args.remote,
                                    branch=args.branch,
                                    force=args.force,
                                    dry_run=args.dry_run)
        print(f"[critical-backup] {results['git']}")
    if args.target in ("ipfs", "both"):
        results["ipfs"] = ipfs_backup(root, present,
                                       dry_run=args.dry_run)
        print(f"[critical-backup] {results['ipfs']}")

    if args.log_file:
        record = {"time": datetime.now(timezone.utc).isoformat(),
                  "root": str(root), "files": present,
                  "missing": missing, "dry_run": args.dry_run,
                  "results": results}
        with open(args.log_file, "a") as fh:
            fh.write(json.dumps(record) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
