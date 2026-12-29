# Issue 517: IBKR Flex: stop retrying when the token has expired, and say so in the Inbox

Issue: https://github.com/hiteshjoshi1/capitalOS_core/issues/517

## Objective
- An expired IBKR token (1012) stops the scheduled imports until it's renewed, instead of 20 to 30 failed tries a day that end in a block (1025).
- The Inbox says so, with the steps.

## Architecture Decisions
- D-121: the hold is read from `job_runs` (error code + one-way token fingerprint), not kept in memory. No migration: `details` already exists.

## Acceptance Criteria
- [x] 1012 stops scheduled tries, also after a restart with the same token; a changed token resumes them.
- [x] 1025 waits 24 hours; other errors keep the normal retry gap.
- [x] Inbox item on 1012, stays through a later 1025, clears after a good import.
- [x] A manual refresh still runs, and its error says how to renew the token.
- [x] The token itself is never stored.

## How To Test
- `docker compose run --rm --build --no-deps api-dev pytest tests/test_flex_hold.py`
- Not visible on the test instance: it runs without schedulers, and needs an expired token.
