# Issue 518: Security sprint: clear open Dependabot alerts and fixable image CVEs (2026-12-29)

Issue: https://github.com/hiteshjoshi1/capitalOS_core/issues/518

## Objective
- Take every available fix for the open Dependabot alerts and the HIGH/CRITICAL findings in pinned images.
- Make the weekly image check open its issue again.

## Changes
| What | From | To | Clears (fixable CRITICAL + HIGH) |
| --- | --- | --- | --- |
| vite | 8.3.6 | 8.3.8 | critical: dev server remote code execution |
| cross-spawn | 7.0.6 | 7.1.2 | 1 critical, 2 high (Windows only) |
| ws | 8.22.0 / 7.5.13 | 8.23.2 / 7.5.15 | high: memory exhaustion |
| minimatch (override) | 11.0.3 | 11.0.13 | 1 high, 2 more |
| parse5, semver | 8.0.1, 6.3.1 | 8.1.1, 6.3.2 | 1 high, 1 moderate |
| postgres | 16.15 | 16.16 | 71 |
| python:3.12-slim | 5e2bdb1 | df5f432 | 12 |
| grafana/alloy | 1.21.3 | 1.23.0 | 13 |
| grafana/grafana | 12.4.14 | 12.4.18 | 9 |
| grafana/loki | 3.7.9 | 3.7.11 | 3 |
| trivy, cosign | 0.76.2, 3.1.4 | 0.77.0, 3.1.7 | 12, 7 |

- npm versions are all at least 14 days old (`--before=2026-12-15`); images under D-18.
- CI `image-fixes`: it ran `make image-fixes`, and make turns the script's exit code 3 (fixes found) into 2, so the job failed before opening the issue. It now runs the script itself.
- `test_checklist_endpoint_is_scoped_to_the_caller` had a fixed November date and failed on every PR since 1 December.

## Not fixed, and why
- **orjson 3.13.0** (4 alerts, 1 critical; orchestration tooling only, not in the app): no patched release exists. Trail of Bits advises against downgrading and offers a temporary fork, `meteorjson` (maintained until 2027-05-31). A new dependency: Hitesh's call. Done in #521 (D-122).
- **MCP Toolbox 1.16.0**: 1.21.0 clears 7 of 13 HIGH but has no provenance, and D-90 accepts only the 1.16.0 digest. Hitesh's call (#89).
- **docker-socket-proxy 0.5.0** (22 HIGH): no newer release. Used only with observability on.
- **node 22.23.4** (build stage only, not shipped): 22.24.0 has as many findings.
- **nginx-unprivileged 1.31.7**: no newer release; our build runs `apk upgrade`, and the built image is what `make security-scan` gates on.
- **Playwright 1.66.1** (test only, clears 18 HIGH): its npm package is 12 days old; stays with #49 (PR #511).

## How To Test
- `cd web && npm audit`; `make security-scan`; `make verify`; `make e2e-smoke`; `make db-schema-check`.
- On the test instance: sign in and open the main pages (Postgres 16.16 on a copy of the real data).
