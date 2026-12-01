# Groups and tool search on a 3,036-tool catalog

From [olaservo](https://github.com/olaservo), 2026-11-30. The code, the task sets, the raw results and a file for every run are in [olaservo/mcp-progressive-disclosure-evals](https://github.com/olaservo/mcp-progressive-disclosure-evals). Its [experiment index](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/docs/results.md) lists every run. Each figure below links to the results file it was read from. Hand this file and that repo's README to your own LLM for the longer story.

## Terms

From Ola:

> Deferral: a tool is declared and its schema is kept out of context, so its not loaded up front if not needed.
>
> Loading: a tool schema becomes visible to the model mid-conversation, placed after the existing context so the cached prefix still matches. a.k.a. cache-safe tool changes
>
> Search: something decides which tools to load, either the vendor's hosted search or the client (or the mcp server). (this one is the most clear to me)
>
> Groups needs deferral and loading and does not need search. The model names a group and the client already knows its tools. So for each API the question is whether the client can choose what loads.
>
> Loading is cache-safe in one direction only: OpenAI's and Meta's docs both say changing the loaded set later breaks the cache from that point.

## Setup

Cloudflare's API MCP server, 3,036 generated tools from 136 products. The groups arm lists 271 groups from the draft [Groups extension (#19)](https://github.com/modelcontextprotocol/progressive-disclosure-wg/pull/19) in the system prompt and loads a group's tools by reference. The search arm defers every tool behind the Messages API's BM25 tool search. Cloudflare calls are dry runs. The Postgres toolbox calls in findings 6 and 7 execute.

## Hypotheses and questions

Each row is a claim someone holds and the findings that bear on it. Numbers in "Findings" point into the next table. To add a row, open an issue in the evals repo with its [hypothesis template](https://github.com/olaservo/mcp-progressive-disclosure-evals/issues/new?template=hypothesis.yml).

"18 Nov" is the core maintainer feedback in [discussion #3575](https://github.com/modelcontextprotocol/modelcontextprotocol/discussions/3575), whose speakers are unnamed. "Haoyu" is his slides from the working group meeting of 30 November: MCP Toolbox for Cloud SQL and AlloyDB, Haiku 5.5, a "review everything" request with 4 planted problems, 80 runs per cell.

| # | Hypothesis | Raised by | Findings | What the runs show | Not yet tested |
| :-- | :-- | :-- | :-- | :-- | :-- |
| H1 | Groups select tools more correctly than tool search. | Core maintainer, 18 Nov | 1, 2, 9, Haoyu | A gap for Haiku on jobs of several calls (187 against 209 of 210) and on Haoyu's open audit (50 against 79 of 80). No gap for Opus (206 against 210) or on jobs of one call. | An open audit on this catalog. |
| H2 | Search misses because the model does not know what to ask for. | Gateway maintainer, 18 Nov. Haoyu | 1, 3, Haoyu | Haoyu's example fits. Here most misses were tools the model searched for and the search did not return ([13 of 15](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/docs/experiments/2026-11-24-workflow-tasks.md#what-the-misses-are-from-a-review-of-the-trial-rows)). | Sort the misses in both sets by cause. |
| H3 | What a search finds depends on its limit and algorithm more than on descriptions. | These runs | 3, 4, Haoyu | 156, 193, 202 of 210 at limits 5, 10, 20. Rewriting every description: 192 before and after. Haoyu: regex 66 of 80, BM25 50. | Regex and a higher default limit on this catalog. |
| H4 | Groups beat search only when a server author tunes them. | SDK WG member, 18 Nov | 7, 8, Haoyu | Templated descriptions 10 to 19 of 20, rewritten 17 to 20. Haoyu: built-in toolset 54 to 60 of 80, one audit group with a checklist 79 or 80. | A search arm given the same checklist. The audit group on other requests. |
| H5 | A group listing costs more input tokens than search. | These runs | 5, 7, Haoyu | 2.3 to 3.2 times more with 271 groups. Haoyu, a handful of groups: 29k against 179k. | The same tasks at several listing sizes. |
| H6 | More attached servers hurt search more than groups. | Haoyu | 6, 7, Haoyu | Here neither arm changed (46 and 48 of 48 on three servers). Haoyu: BM25 fell from 50 to 19 of 80 with one unrelated server, and regex rose from 66 to 71. | More same-named servers than the search limit. |
| H7 | Groups and tool search can be used together. | Haoyu. Ola | 10 | Claude Code loaded group tools through the host's tool search. | Groups, search, and both, as three arms. |
| H8 | Groups "allow the skills pattern to be used for all primitives without relying on search", and give servers more control than search. | Ola | None | Every run so far is on tools. | Many skills as MCP resources: a local run on a bookshelf server that serves a book's 124 sections as resources. The book text stays local. |
| H9 | A full `tools/list` with a deferred flag and group metadata (Option B on the 30 November governance slide) keeps enumeration for governance and allows groups, without search being part of MCP. | Core maintainers, 18 Nov. Ola | 10, loosely | No run uses Option B's wire shape. | A server and client that implement it. |

## Findings

Figures were read or recomputed from the linked file on 2026-11-30.

| # | Finding | Runs | Source |
| :-- | :-- | :-- | :-- |
| 1 | Jobs of three or four calls, Haiku 5.5: search called 187 of 210 required steps, groups 209. Every step done in 39 of 54 trials against 53. | 18 tasks, 3 samples | [workflow v3](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/workflow/2026-11-25-workflow-haiku-v3.txt) |
| 2 | The same jobs, Opus 5.5: search 206, groups 210. Every step done in 51 of 54 trials against 54. | 18 tasks, 3 samples | `workflow-run.ts --replay` on the Opus [search](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/workflow/2026-11-24-workflow-opus-search.jsonl) and [groups](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/workflow/2026-11-24-workflow-opus-groups.jsonl) rows |
| 3 | Haiku's queries reach a fitting tool for 156 of 210 steps at limit 5, 193 at 10, 202 at 20. Opus's reach 192 at 5 and 209 at 10. The search returns five unless the model passes `limit`. | Queries of 1 and 2, sent again | [rewrite](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/search/2026-11-26-search-rewrite.txt), [Opus replay](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/search/2026-11-26-search-replay-opus.txt) |
| 4 | Starting every description with the tool's name in words left Haiku at 192 of 210 steps with a fitting tool returned. | Queries of 1 | [rewrite](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/search/2026-11-26-search-rewrite.txt) |
| 5 | Median input tokens per trial, groups against search: 340,221 against 146,310 on Haiku (2.3 times), 287,834 against 90,046 on Opus (3.2 times). | Runs of 1 and 2 | Same as 1 and 2 |
| 6 | Three servers with the same 28 tools, Haiku: groups 48 of 48 lookups, search 46. Neither called the wrong server. | 24 lookups, 2 samples, executed | [samename](https://github.com/olaservo/mcp-progressive-disclosure-evals/tree/2626482/results/samename) |
| 7 | Postgres toolbox beside the Cloudflare catalog: both arms 41 of 42 lookups. Groups read 2.6 and 4.9 times the input of search. The toolbox's groups have no descriptions, and the first one opened held the tool in 22 of 42 lookups. | Haiku, 11 repairs, 14 lookups by 3 samples | [second server](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/docs/experiments/2026-11-25-second-server.md), [db](https://github.com/olaservo/mcp-progressive-disclosure-evals/tree/2626482/results/db) |
| 8 | Picking a group, six open models: 10 to 19 of 20 on 139 templated groups, 17 to 20 on 271 groups with task vocabulary. | v2 tasks, 1 sample | [as generated](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/select/2026-11-09-select2-full-groups.txt), [rewritten](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/select/2026-11-09-select2-full-groups-rec.txt), and the 11-12 DeepSeek files |
| 9 | Jobs of one call: search returned a tool for the task in 117 of 120 trials. The same two models picked an accepted group on 19 or 20 of 20. | 20 held-out tasks | [replay](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/search/2026-11-24-search-replay-v3-full.txt) |
| 10 | In the Claude Code runs the groups arm loaded its tools through the host's tool search. | Sonnet, Haiku, Opus 5.5, 20 tasks | [second round](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/docs/experiments/2026-11-09-second-round.md#task-completion) |

## Limits

- One catalog, from one vendor's OpenAPI document. Group names and descriptions are this demo's.
- One vendor's models and one vendor's search in the search-against-groups runs.
- The 18 multi-call jobs were keyed by one person, who revised the key twice after seeing results. Finding 2 uses the current key. The stored [Opus summary](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/workflow/2026-11-24-workflow-opus.txt) uses the first and shows 201.
- Nothing on the Cloudflare side was executed.
- These task sets cannot detect a small difference between arms.
- Each run's own limits are at the end of its file in the evals repo.

## Opinions

Ola's, in her words. To be added.

## Questions for #19 and the positioning document

Not checked against the current text of either document.

1. Should #19 require a group description, or say what a client does when a group has none?
2. How should a client combine listings from several servers, and can it list some servers' groups and not others?
3. How should a client present groups of the same name from several servers?
4. Should a comparison of search against groups state how many tools a search returns?
