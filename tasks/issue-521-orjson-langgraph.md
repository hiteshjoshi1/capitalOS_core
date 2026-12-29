# Issue 521: keep LangGraph without the vulnerable orjson

Issue: https://github.com/hiteshjoshi1/capitalOS_core/issues/521

## Objective
- Clear the 4 orjson alerts (1 critical, no patched release) and keep the LangGraph task tooling.

## Change (D-122)
- LangGraph's packages dropped orjson for `meteorjson` (Trail of Bits' patched fork) in December 2026. Upgraded to the newest releases at least 14 days old: langgraph 1.3.3, langgraph-sdk 0.4.17, langgraph-checkpoint 4.4.0, langgraph-checkpoint-sqlite 3.2.0, langgraph-prebuilt 1.1.3, langchain-core 1.9.5, langchain-protocol 0.0.22, langsmith 0.16.12.
- orjson is gone from `orchestration/requirements.txt`; meteorjson 3.13.0 is in. No code change. The app itself never used either.

## Checked
- `make orch-lock` (age check passes), `make orch-bootstrap`, `make orch-test`: 201 passed.
- `import orjson` fails in the new environment, and nothing installed imports it.
- Trivy and OSV: no known vulnerabilities in the 48 locked packages.
- A real graph saved to SQLite, stopped for input and resumed.

## Follow-up
- meteorjson is maintained until 2027-05-31. Before then, check that LangGraph has moved on.
