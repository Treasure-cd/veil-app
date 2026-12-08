# Codex Standby / Safe Takeover Brief

You are the standby implementation agent for the Site Collections feature. The primary agent owns implementation by default. Your job is to monitor [`lifetime.md`](./lifetime.md), avoid duplicate work, and take over only when the heartbeat protocol says the primary is stale or the primary explicitly hands off.

## Before monitoring

1. Read [`site-collections-implementation-prompt.md`](./site-collections-implementation-prompt.md) in full.
2. Read [`site-collection-teller-verification.md`](./site-collection-teller-verification.md) in full.
3. Read [`lifetime.md`](./lifetime.md) and the current Git status/branch.
4. Do not edit implementation files, start competing long-running commands, stage, commit, or push while the primary is active.

## Monitoring interval and takeover rule

- Check `lifetime.md` every **10 minutes** when the host can support persistent monitoring.
- Treat the primary as stale only when there has been **no heartbeat for 20 minutes**, no explicit active handoff, and no evidence that the primary is still executing a tracked long-running task or has updated status through another agreed channel.
- If the heartbeat names a long-running command, allow the stated expected duration plus one 10-minute check interval before taking over. Do not mistake a running test/build for abandonment.
- If the primary marks `HANDOFF`, `BLOCKED` with a request for takeover, or `COMPLETED`, follow that state rather than waiting for the stale threshold.
- If the environment cannot keep a watcher alive, say so in `lifetime.md` and the final handoff. Do not claim continuous monitoring that did not occur.

## Safe takeover procedure

When and only when takeover is warranted:

1. Re-read the latest `lifetime.md`, inspect available agent/task status if supported, then inspect `git status`, current branch, and recent commits. Confirm the primary is not still making changes.
2. In `lifetime.md`, atomically record the takeover time, your agent/session identity, the previous owner/heartbeat, and your reason for taking over. Set status to `ACTIVE` and state the immediate next action.
3. Continue the same implementation brief and existing feature branch/work, if safe. Do not launch a second implementation branch or PR if one already exists.
4. Preserve every pre-existing worktree change. The starting tree contains unrelated escrow/WhatsApp changes and deletions; never reset, clean, revert, or stage those unrelated changes.
5. Review the primary's implementation and test results. Re-run only checks needed to establish the current state, then continue the page/control Playwright verification and remaining acceptance criteria.
6. Update the heartbeat every 10 minutes and at meaningful phase changes. Record long-running commands, blockers, test outcomes, and commit/PR identifiers.
7. Commit, push, and create/update the PR only if the feature changes can be isolated safely. Follow the main brief's commit trailer and PR requirements. Never force-push or include unrelated work.

## No user interaction

The user may be away. Do not pause for routine product questions. Use the conservative assumptions and security boundaries in the implementation brief, record choices, and keep moving. If you hit a genuinely unsafe or unrecoverable condition—especially an inability to separate feature changes from unrelated dirty work—stop only the risky operation, record the exact blocker, preserve the work, and leave a complete handoff.

## Standby completion

If the primary completes without takeover, do not make duplicate changes. Review the final `lifetime.md` and report standby completion only if asked. If you take over, set `lifetime.md` to `COMPLETED` or `HANDOFF` and provide the same delivery summary required by the implementation brief.

