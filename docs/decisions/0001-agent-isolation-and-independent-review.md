# 0001. Agent isolation, owner-held boundaries and independent review

- Status: accepted
- Date: 2026-12-02 (records a decision implemented 2026-11-24)
- Applies to: `bin/agent`, `tools/agent-container/`, `tools/policy/`, `tools/harness/`, `.github/`, `.claude/`, `.agents/`, `CLAUDE.md`, `GEMINI.md`

## Context
Coding agents do most of the implementation work, and they work autonomously: no permission prompts and no plan approval for ordinary work. Their instructions live in files they can edit, and their local checks write a ledger they can also write (`CLAUDE.md`, Risk lifecycle: "they prove nothing"). One person owns the repository, production credentials and billing.

Evidence: `ea2c5a5`, `ebac264` and `440b29e` (all 2026-11-24) introduced the container, the trusted policy check, risk tiers, the delegation contract and the `reviewer` and `advisor` agents.

## Decision
Autonomous agents run only inside an isolated container that has no production credentials and can only push `agent/*` branches and open PRs. The owner keeps merging, guard paths, migrations, tags and deploys, and enforcement of those lives outside the agent's reach (GitHub rulesets and a policy check that runs from `main`). Review depth follows a risk tier computed from the diff.

## Alternatives considered
- **Host sessions with permission prompts only.** These still exist for the owner's own work (`CLAUDE.md`, Where agents run). For autonomous work they lost because safety would depend on prompts and instructions the session can bypass or edit. *Inferred* from `CLAUDE.md`: "enforced by GitHub, not by these instructions".
- Other options (another sandbox, a hosted agent runner) are *Not recorded*.

## Rationale and trade-offs
Verified in the code:
- The host CLI holds the GitHub App key. The container only gets 1-hour installation tokens for this repository, passed on stdin and revoked after use (`bin/agent` header).
- Run the copy of `bin/agent` installed from `origin/main`, because "a checked-out agent branch could otherwise change the code that handles your key" (`bin/agent` header).
- Egress is DROP by default with an allowlist. Only a separate short-lived container holds NET_ADMIN, so the agent can't change the rules (`tools/agent-container/init-firewall.sh`).
- The policy check runs from `main`'s revision, uses the stdlib only, and reads the PR as data, never executing it (`tools/policy/check_pr.py`).
- The tier comes from what the diff touches, not the agent's opinion (`tools/harness/risk.py`). `reviewer` and `advisor` are separate read-only agents, so the code's author doesn't judge it.

Trade-off: inside the container the agent runs with `bypassPermissions` (`tools/agent-container/managed-settings.json`). The safety comes from the box, not from prompts.

## Consequences and limitations
- Workflow changes (instructions, agents, hooks, this ADR system) are guard paths: the owner commits them, and agents propose them in PR descriptions.
- `.claude/` and `.agents/` + `GEMINI.md` mirror the same workflow for two tools and are kept in sync by hand.
- Local gates and the ledger are telemetry, not proof. The merge gate is CI, the `policy` check and the owner's approval of the exact commit.
- Nothing mechanically stops an agent PR from setting an ADR to `accepted`. The owner's approval and the `reviewer` check cover it.

## Boundaries
Governs where agents run, what they can reach, what they may change and how changes are reviewed and merged. It says nothing about application architecture.
