# Working on oneui9.5-pipa

## Coordination

- Team hierarchy and roles (shared workspace `/home/user/orca/projects/oneui9.5-pipa`):
  - **User (`Owner / Decision Maker`):** approves flashing, destructive actions, release publication, and scope/product choices.
  - **Hermes (`Master Orchestrator`):** coordinates the Orca Run (`run_386d3ebd6334`), manages memory, planning, and delegation across agents, and defines worker tasks.
  - **Claude Code (`Technical Lead`):** owns architecture and code review.
  - **Codex (`Lead Engineer`):** owns implementation and debugging (respect Codex usage quota on long runs).
  - **Antigravity (`QA & Research`):** owns verification and research.
- Include a reference to this file in worker briefs. If a worker's checkout does not contain it, include the relevant instructions in the brief.
- Keep log and screenshot reviews local. Run large image extraction, decompilation, and builds on `pipa-jakarta-vps`, one heavy job at a time. Transfer only the inputs needed for the task.

## ROM branding

- For A11, audit every user-visible XGSI label, banner, and asset in the ROM, including About and Software information. Remove those surfaces' XGSI branding and use the corresponding verified OneOS One UI donor resources where available. Verify that the resource is used at runtime before changing it. Keep donor credits in the project documentation and preserve device identity and attestation configuration.

## Automatic skill use

- Use Ponytail `full` by default for coding, build tooling, and reviews. Reuse existing code, prefer the smallest complete change, and verify the affected behavior. Follow any mode the user explicitly selects for the session.
- Load `antislop-code` with the core when writing or editing comments. Keep comments that explain constraints, workarounds, or behavior the code does not show.
- Follow `antislop-copywriting` with the core for replies, status updates, reports, documentation, and UI copy. Lead with the result, use plain language and concrete evidence, and cut repetition, filler, and unsupported claims.
- For UI work, load the Anti-Slop core and the matching skill. Apply the chosen UI mode. Use `antislop-human` for accessibility and the matching UI skill for layout or visual changes.
- Select the Matt Pocock skill that fits the task. Use `diagnosing-bugs` for hard failures or regressions, `tdd` for test-first work, and `code-review` when reviewing changes against the spec and project standards. Use the plugin manifest and skill descriptions to find other relevant skills.
- Claude can use its installed `mattpocock-skills` plugin directly. If Codex does not have the skill in its catalog, look up `mattpocock-skills@claude-plugins-official` in `~/.claude/plugins/installed_plugins.json`, then read the matching `SKILL.md` and required references from the registered `installPath`.
- Apply skill workflows within the requested scope. On a build-only task, use the existing Orca task and verification criteria as the spec, and keep any hardware writes behind the project's flash approval.
