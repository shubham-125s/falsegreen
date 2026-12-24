# How to use this kit

## Setup (once)
1. Create an empty git repo named `falsegreen` and copy this kit's contents into it (including the hidden `.claude/` folder).
2. Make a first commit. Open Claude Code in the repo root.
3. Set your hard budget in `config/budget.yaml` during M0 (suggested: $60 of your $80, keep $20 in reserve).

## The loop (every milestone)
1. Start a fresh session (`/clear` or a new terminal).
2. Run `/start`. Read the plan. Press Shift+Tab to use plan mode if you want it to propose before editing. Approve or correct.
3. Let it work. Review diffs and run tests yourself at the end.
4. Ask the `reviewer` subagent to check the milestone ("use the reviewer agent on M3"). Fix blocking issues.
5. Run `/wrap`. Confirm `docs/STATUS.md` and the commit.
6. `/clear`, then start the next milestone.

## Keeping context small
- One milestone per session. If the session is getting long, run `/wrap` and restart instead of letting it degrade.
- Permanent knowledge lives in files (`CLAUDE.md`, `STATUS.md`, `DECISIONS.md`), not in chat history.
- Large outputs go to `runs/` or temp files; the agent reads summaries.
- Do not paste the whole roadmap into a prompt. The agent reads one milestone file at a time.

## Your checkpoints (do not skip)
- End of M1: read the pre-registration and approve it. This is the scientific contract.
- Before M5 scale-up: approve the projected cost from the pilot.
- Before M7: confirm nothing has touched the test split.
- Run the reviewer after every milestone.

## If results are bad
Report them. A clear negative result with a failure taxonomy is a legitimate outcome and often more convincing than a suspiciously clean one.
