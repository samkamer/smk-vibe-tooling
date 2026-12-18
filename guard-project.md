---
description: Initialize or refresh project agent guardrails (.scratch, permissions, policy)
---
Initialize or refresh this project for safe agent work. Safe to run repeatedly.

1. Locate `guard-project.py` in the toolkit directory. If it is not in the
   current repository, ask the user for the toolkit path.
2. Preview the changes:

   ```bash
   python3 <toolkit>/guard-project.py --dry-run
   ```

3. Apply them:

   ```bash
   python3 <toolkit>/guard-project.py
   ```

4. Optionally install/update the command templates (ask before overwriting
   customized project commands):

   ```bash
   python3 <toolkit>/guard-project.py --install-commands
   ```

The guard is idempotent and will:

- create `.scratch/{tmp,cache,toolchains,logs}` and gitignore `/.scratch/`;
- merge an OpenCode permission policy into `opencode.jsonc` (V1 `permission`
  now, V2 `permissions` when the installed CLI supports it);
- write `docs/agent-policy.md` with the external-access reason protocol;
- with `--install-commands`, additively install/update the catalog command
  templates (`handoff`, `resume`, `handoff-auto`, `resume-auto`, `guard-project`,
  `adopt-best-practices`, `review-design`, `review-code`, and `ux-review`) while
  preserving unrelated user-authored commands.

Do not weaken existing permissions or overwrite unrelated config keys. Report
the permission format emitted, files created, and any validation warning.
