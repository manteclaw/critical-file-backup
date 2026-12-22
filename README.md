# critical-file-backup

Back up **only the files that would hurt to lose**: an explicit
allowlist of critical files, pushed to a secondary git remote and/or
archived to IPFS. No full-workspace sync, no bulk history — anything
not on the list is deliberately not backed up.

For devs and agent operators whose workspace is 95% regenerable
(dependencies, build output, caches) except for a handful of files
that define the operation: identity, memory, config, a few scripts.
Losing the workspace hurts; losing *those* files is the disaster.
This tool exists so the second copy of exactly those files is one
command away.

## The allowlist

`critical-files.txt` in your project root, one relative path per
line; blank lines and `#` comments are ignored:

```
# Files that would hurt to lose
identity.md
notes/long-term-memory.md
config/app-config.json
scripts/deploy.sh
```

See `critical-files.example.txt`. **Maintaining this list is part of
the workflow** — when a file becomes load-bearing, add it. Files on
the list that don't exist are reported as warnings and skipped.

## Usage

```bash
# Set up once: a second remote (another host, a USB-backed repo, ...)
git remote add backup <url>

cp critical-files.example.txt critical-files.txt   # then edit it

# See exactly what would happen, changing nothing
python3 critical_backup.py --root ~/myproject --dry-run

# Back up (git + IPFS)
python3 critical_backup.py --root ~/myproject

# One target only
python3 critical_backup.py --root ~/myproject --target git
python3 critical_backup.py --root ~/myproject --target ipfs
```

Options: `--allowlist PATH`, `--remote NAME` (default `backup`),
`--branch NAME` (default: current branch), `--log-file PATH`
(appends a JSONL run record).

## Safety defaults

- **Normal pushes only.** Force-push is available solely as the
  explicit `--force` opt-in. A backup tool must never silently
  rewrite the remote it is protecting.
- **Only allowlisted files are staged.** Unrelated working-tree
  changes are never swept into the backup commit.
- **`--dry-run` mutates nothing** — no stage, no commit, no push, no
  IPFS add.
- The git target commits only when an allowlisted file actually
  changed.

## Tests

```bash
python3 -m unittest -v
```

The git tests build a real throwaway repo with a local bare remote
and exercise the stage/commit/push path end to end, including the
dry-run guarantee.

## Limits

- It protects the listed files only. That is the design, and the
  risk: review the list when your project changes shape.
- The git target commits in the repo at `--root`; if you don't want
  backup commits in that repo's history, point `--root` at a small
  dedicated repo that holds just the critical files.
- The IPFS target needs the `ipfs` CLI on PATH; without it, that
  target reports and skips.

## License

MIT — see `LICENSE`.

---
<!-- manteclaw-funnel -->
**More from Manteclaw:** free MCP server with 100 tools (no API key) — add `https://manteclaw-mcp-lite.fly.dev/mcp` to your MCP client. Paid per-call x402 APIs (signed receipts, five chains): https://manteclaw-x402.fly.dev/ · Offline dev-tool bundles: [Protocol Dev Toolkit](https://payhip.com/b/ek1vQ) and more at https://payhip.com/Manteclaw
