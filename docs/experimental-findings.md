# Experimental Findings
[Problem Statement](problem-statement.md) |
[Use Cases](use-cases.md) |
[Approaches](approaches.md) |
[Open Questions](open-questions.md) |
Experimental Findings |
[Related Work](related-work.md) |
[Contributing](../CONTRIBUTING.md)

## Server-side code mode with a grant, a budget and a receipt

Contributed by Mikhail Savchenko ([@Mikefluff](https://github.com/Mikefluff)). Prepared with AI assistance (Claude); reviewed and run by the author.
Source, reference implementation and every eval episode: https://github.com/inite-ai/mcp-metered-execution

**Approach.** Code mode ([discussion #5](https://github.com/modelcontextprotocol/progressive-disclosure-wg/discussions/5)), with the program run by the MCP server. An unofficial extension (SEP-2133), `ai.inite/metered-execution`, adds `execution/run` and `execution/get`. The host sends the program with a grant (tools, call counts, effect classes) and a budget (wall time, tool calls, output bytes, memory, cost); the server returns the output and a receipt listing every nested call and the usage against each limit. Two implementations: TypeScript (QuickJS compiled to WebAssembly, one worker thread per program) and Python (QuickJS in a process per program), each on the official SDK and checked against the other in both directions.

**Tested on.**

| | Server A | Server B |
| --- | --- | --- |
| Kind | public catalogue, no sign-in | signed-in callers with roles |
| Stack | hand-rolled JSON-RPC, revision 2026-07-28 | TypeScript SDK 1.32.1, revision 2025-11-25 |
| Tools offered to programs | 5 read tools | 25 read tools, one priced |
| Per nested call | counted like a direct call | authorization, spend check and audit row, like a direct call |
| Client | reference client (TypeScript SDK 2.4.0) | same |

No third-party client was tested: none declares the extension.

**Scripted comparison** (no model; a list call, then one read per item; 11 calls; 3 repetitions, 2026-12-02):

| Server | | round trips | chars into context | wall time, median |
| --- | --- | ---: | ---: | ---: |
| A | direct | 11 | 10,054 | 31.0 s |
| A | program | 1 | 1,851 | 1.5 s |
| B | direct | 11 | 34,424 | 5.2 s |
| B | program | 1 | 2,645 | 1.7 s |

Read the round trips and the context for server A, not its time: its direct time includes the server's rate pacing of one address. A rerun on 2026-12-06 gave the same round trips and context (10,049 and 1,851 chars) with a direct time of 2.8 s and a program time of 0.6 s.

**Model-driven comparison** (12 tasks, 6 read-only tools among 40 unrelated ones, 3 repetitions, Claude Opus 5.5, mean per task):

| Arm | Correct | Round trips | Tokens processed | Cost, USD | Model time, s |
| --- | ---: | ---: | ---: | ---: | ---: |
| all definitions in context | 35/36 | 3.9 | 58,014 | 0.0893 | 16.6 |
| tool search, then direct calls | 34/36 | 3.8 | 27,808 | 0.0789 | 18.1 |
| program | 36/36 | 2.0 | 8,869 | 0.0157 | 4.1 |
| search + direct + program | 36/36 | 2.3 | 8,343 | 0.0207 | 6.6 |

**What worked.**

- On tasks needing 5 to 125 calls, a program cost about a sixth of the tool-search arm and a fifth of the model time. Offered all three, the model chose a program in 27 of 36 episodes and never for a single lookup.
- Routing nested calls through the server's existing `tools/call` path kept authorization, spend limits and audit unchanged on both servers.
- A server on revision 2025-11-25 could negotiate the extension at `initialize`.

**What did not.**

- On single lookups a program was no better than a direct call.
- A limit enforced inside the interpreter is not a hard limit: a loop of native string searches ran 6.2 s under a 300 ms budget. A second enforcer outside the interpreter was needed.
- Approval given in the grant did not fit a server that binds a confirmation to one prepared request. That server offers programs read tools only.
- One fixed maximum price per tool was too coarse: prices depend on arguments, and one read could buy data upstream outside its price. That call is refused inside programs.

**To reproduce.** Server A takes no sign-in: `npx tsx examples/atlas-live.ts` in `reference/` of the repository above runs the scripted comparison against it. The model-driven comparison is `bench/` there, with every episode in `bench/results/`; a full run costs about 8 USD.

**Untested.**

- Write and destructive tools on a live server; cancellation and progress; any model outside one vendor; tool latency in the model-driven numbers (tools answered locally).
