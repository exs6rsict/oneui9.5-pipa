---
name: port95-orchestration
description: >-
  Runbook for coordinating Orca workers on oneui9.5-pipa (run_386d3ebd6334):
  safe parallel dispatch under tight local RAM, VPS heavy-job serialization,
  and recovering Codex workers left idle after a start-blocked hooks prompt.
  Use when dispatching, checking, or unsticking Orca workers in this project.
---

# Port95 Orca Orchestration Runbook

Use the resolved Orca executable from `ORCA_CLI_COMMAND` (never bare `orca`).

## 1. Pre-dispatch checks

1. Route workers cleanly: launch Orca tab workers on `claude` (Technical/Build Lead) and `codex` (Engineer/Independent Verifier); keep Antigravity delegation inside native subagents (or swarm when requested) rather than spawning `antigravity` as an Orca tab worker.
2. Check local available RAM (`free -m`). Keep active Orca workers at 2 or fewer when available RAM is under 2 GiB.
3. Write worker specs with a file tool into the scratch directory and pass `--spec-file` (never heredocs `<<` or here-strings `<<<`).
4. Include in every worker spec:
   - Reference to `/home/user/orca/projects/oneui9.5-pipa/AGENTS.md`.
   - Required skills: Ponytail `full`, Anti-Slop (`antislop-copywriting` / `antislop-code`, zero em dashes), and matching `mattpocock-skills` (plus `~/.claude/plugins/installed_plugins.json` lookup path for Codex).
   - Sole output file ownership, read-only/no-flash/no-commit bounds, and `flock /root/heavy.lock` for any VPS `dump.erofs` or heavy command on `pipa-jakarta-vps`.
5. For read-only research workers writing separate files under `reports/port95/`, use `--worktree current` instead of creating new worktrees.

## 2. Recovering a worker after `start-blocked` (Codex hooks prompt)

When a worker hits `start-blocked` (such as Codex's `Hooks need review` screen):

1. Report the exact prompt to the user and wait until they answer it in that terminal.
2. After the user answers, inspect both status and recent output:
   ```sh
   "$ORCA_CLI_COMMAND" orchestration worker-show --dispatch <dispatch_id> --json
   "$ORCA_CLI_COMMAND" orchestration worker-read --dispatch <dispatch_id> --limit 40
   ```
   Use `--limit` (not `--lines`).
3. If `worker-show` reports `state: "ready"` and `activity: "idle"` while `worker-read` shows an empty prompt (for example `Ask Codex to do anything`) and `inbox` is empty, do NOT inject terminal text and do NOT start a duplicate worker. Wake it cleanly via Orca mail:
   ```sh
   "$ORCA_CLI_COMMAND" orchestration send \
     --environment local \
     --to dispatch:<dispatch_id> \
     --type handoff \
     --subject "Start <task_id>" \
     --body "The initial brief was missed after the hooks screen closed. Run $ORCA_CLI_COMMAND orchestration brief --dispatch <dispatch_id>, execute <task_id>, and finish with worker_done." \
     --json
   ```
4. Confirm activation with one `worker-show` (`activity: "working"`) or `worker-read`, then end your turn and wait for Orca to wake you. Never poll in a loop.
