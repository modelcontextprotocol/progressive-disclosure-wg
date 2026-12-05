# Groups, search and flat listings: tools and resources

From [olaservo](https://github.com/olaservo), 2026-11-30, with book sections added 2026-12-02. The code, the task sets, the raw results and a file for every run are in [olaservo/mcp-progressive-disclosure-evals](https://github.com/olaservo/mcp-progressive-disclosure-evals). Its [experiment index](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/docs/results.md) lists every run. Each figure below links to the results file it was read from. Hand this file and that repo's README to your own LLM for the longer story.

## In brief, for the extension's design

Each line names a choice #19 makes or leaves open, then the results that bear on it. Numbers are counts, not rates. The questions are at the end of this page.

- Group descriptions (question 1). Six open models picked the right group 10 to 19 times of 20 with templated descriptions and 17 to 20 with task vocabulary (finding 8).
- Primitives other than tools (H8). A fast-agent client and a bookshelf server implementing #19 served book sections as a chapter group's resources, read with `resources/read`. Chapter groups were not separable from a flat listing for Haiku 5.5 or DeepSeek V4.1 Flash (findings 11 and 12).
- What `groups/list` returns at the top level. Through the same client, with the four books as the top-level groups, 27 of the 47 trials that read no key section never opened the right book, and 74 and 55 answers were correct. With the 56 chapters at the top, 78 and 69 (finding 11). The book level adds a choice before the chapter.
- Listing size. With 271 tool groups, groups used 2.3 to 3.2 times the input tokens of search (finding 5). Through the #19 client, 56 chapter groups used about half the input tokens of a flat listing (findings 11 and 12).
- Groups without search. On jobs of three or four tool calls, Haiku 5.5 did 187 of 210 required steps with search and 209 with groups, and Opus 5.5 did 206 and 210. Most search misses were tools the model asked for and the search did not return, and raising the result limit from 5 to 20 raised Haiku's reach from 156 to 202 (findings 1 to 3, question 4). The task key was revised twice after results.
- Groups with search. In Claude Code the groups arm loaded its tools through the host's tool search (finding 10), so the two can be combined.
- Search over resources. No client implements it. The eval's own loop imitated groups and search over book sections in memory (findings 13 to 17). Finding 13 compares that loop with the client.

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

Cloudflare's API MCP server, 3,036 generated tools from 136 products. The server implements the draft [Groups extension (#19)](https://github.com/modelcontextprotocol/progressive-disclosure-wg/pull/19). The client is the eval's own loop. It reads `groups/list` and `groups/get` from the server at start, lists the 271 groups in the system prompt, and loads a group's tools through the Messages API's `tool_reference` blocks. The search arm defers every tool behind the Messages API's BM25 tool search. Cloudflare calls are dry runs. The Postgres toolbox calls in findings 6 and 7 execute.

Findings 11 to 17 use a second setup: book sections served as MCP resources by a local bookshelf server. The tasks come from *MCP Engineering Handbook* (Packt, 2026), and three other books on the shelf add 220 units to the listing. A unit is a chapter opening or one of its top-level sections, 344 in all, and a group is a chapter, 56 in all. The book text stays on the machine that ran the tasks.

- Findings 11 and 12 run through implementations of #19 on both sides. The server's `groups/list` returns the four books, or with a setting the 56 chapters, and `groups/get` returns a chapter's sections as resources. The client is fast-agent, branch `groups-extension` of [olaservo/fast-agent](https://github.com/olaservo/fast-agent). Its `get_group` tool calls `groups/get`, and its built-in `read_resource` tool calls `resources/read` on each use. The flat arm lists every unit in the instruction and does not negotiate groups.
- Findings 13 to 17 run in the eval's own loop, `bookshelf-run.ts`. It reads every unit once at start and answers from memory, with no `groups/*` calls. Its `open_group` and `search_sections` tools imitate a groups client and a search over resources. Arms: `flat` lists every unit in the system prompt, `groups` lists the chapters and opens one with a tool, `search` runs BM25 over unit titles and descriptions, and `fulltext` runs BM25 over titles and text. Anyone with the books can rerun it: see the [write-up](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md).

## Hypotheses and questions

Each row is a claim someone holds and the findings that bear on it. Numbers in "Findings" point into the next table. To add a row, open an issue in the evals repo with its [hypothesis template](https://github.com/olaservo/mcp-progressive-disclosure-evals/issues/new?template=hypothesis.yml).

"18 Nov" is the core maintainer feedback in [discussion #3575](https://github.com/modelcontextprotocol/modelcontextprotocol/discussions/3575), whose speakers are unnamed. "Haoyu" is his slides from the working group meeting of 30 November: MCP Toolbox for Cloud SQL and AlloyDB, Haiku 5.5, a "review everything" request with 4 planted problems, 80 runs per cell.

| # | Hypothesis | Raised by | Findings | What the runs show | Not yet tested |
| :-- | :-- | :-- | :-- | :-- | :-- |
| H1 | Groups select tools more correctly than tool search. | Core maintainer, 18 Nov | 1, 2, 9, Haoyu | A gap for Haiku on jobs of several calls (187 against 209 of 210) and on Haoyu's open audit (50 against 79 of 80). No gap for Opus (206 against 210) or on jobs of one call. | An open audit on this catalog. |
| H2 | Search misses because the model does not know what to ask for. | Gateway maintainer, 18 Nov. Haoyu | 1, 3, Haoyu | Haoyu's example fits. Here most misses were tools the model searched for and the search did not return ([13 of 15](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/docs/experiments/2026-11-24-workflow-tasks.md#what-the-misses-are-from-a-review-of-the-trial-rows)). | Sort the misses in both sets by cause. |
| H3 | What a search finds depends on its limit and algorithm more than on descriptions. | These runs | 3, 4, 14, Haoyu | 156, 193, 202 of 210 at limits 5, 10, 20. Rewriting every description: 192 before and after. Haoyu: regex 66 of 80, BM25 50. On book sections, BM25 over the text found the key section in 91 of 117 trials, and over titles and descriptions in 28. | Regex and a higher default limit on this catalog. |
| H4 | Groups beat search only when a server author tunes them. | SDK WG member, 18 Nov | 7, 8, Haoyu | Templated descriptions 10 to 19 of 20, rewritten 17 to 20. Haoyu: built-in toolset 54 to 60 of 80, one audit group with a checklist 79 or 80. | A search arm given the same checklist. The audit group on other requests. |
| H5 | A group listing costs more input tokens than search. | These runs | 5, 7, 11, 12, 14, 17, Haoyu | 2.3 to 3.2 times more with 271 groups. Haoyu, a handful of groups: 29k against 179k. On book sections through the #19 client, 56 groups used about half the input of a flat listing. In the eval's loop they used about 5 times the input of search on 344 units and 11 times on 1,677, and a sixth of a flat listing on 1,677. | The same tool tasks at several listing sizes. Search over resources in a client. |
| H6 | More attached servers hurt search more than groups. | Haoyu | 6, 7, Haoyu | Here neither arm changed (46 and 48 of 48 on three servers). Haoyu: BM25 fell from 50 to 19 of 80 with one unrelated server, and regex rose from 66 to 71. | More same-named servers than the search limit. |
| H7 | Groups and tool search can be used together. | Haoyu. Ola | 10 | Claude Code loaded group tools through the host's tool search. | Groups, search, and both, as three arms. |
| H8 | Groups "allow the skills pattern to be used for all primitives without relying on search", and give servers more control than search. | Ola | 11 to 17 | Through a #19 client and server, chapter groups over book sections were not separable from a flat listing for Haiku 5.5 or DeepSeek V4.1 Flash. With books as the top-level groups, most misses never opened the right book. In the eval's loop, groups also tied search over section text and beat search over titles and descriptions. | Search over resources in a client. Prompts as grouped primitives. Groups a server author tunes, against chapters. A shelf too large for a flat listing, through the client. |
| H9 | A full `tools/list` with a deferred flag and group metadata (Option B on the 30 November governance slide) keeps enumeration for governance and allows groups, without search being part of MCP. | Core maintainers, 18 Nov. Ola | 10, loosely | No run uses Option B's wire shape. | A server and client that implement it. |

## Findings

Figures were read or recomputed from the linked file on 2026-11-30, and findings 11 to 17 on 2026-12-02 and 2026-12-05. In those, "correct" is a model grader's verdict against a reference answer, given as Sonnet 5.5's count then GPT-6.2 Sol's. Each cell is 39 tasks with 3 samples, 117 trials, on Haiku 5.5 unless noted.

### Tools: Cloudflare catalog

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

### Resources through a #19 client and server

| # | Finding | Runs | Source |
| :-- | :-- | :-- | :-- |
| 11 | Haiku 5.5 through the fast-agent client. A flat listing of the 344 units: 86 and 72 correct, median input 141,162 tokens. The 56 chapters at the top of `groups/list`: 78 and 69, 72,052 tokens. Flat minus chapters 8 (95% interval -2 to 21) and 3 (-7 to 14). The four books at the top: 74 and 55, 34,810 tokens. In 27 of the 47 trials that read no key section, the model never opened the Handbook's group. | Server lists books or chapters in `groups/list` | [fast-agent](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#fast-agent-with-the-draft-groups-extension) |
| 12 | DeepSeek V4.1 Flash through the same client. Flat: 99 and 88, 91,612 tokens. Chapters at the top: 97 and 86, 47,784 tokens. Flat minus chapters 2 (-6 to 10) and 2 (-7 to 11). | Hugging Face router | [DeepSeek](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#deepseek-v41-flash-through-fast-agent) |

### Resources in the eval's own loop

Groups and search imitated in memory, with no `groups/*` calls.

| # | Finding | Runs | Source |
| :-- | :-- | :-- | :-- |
| 13 | The eval's loop against the client, Haiku 5.5. Flat listings: 91 against 86, not separable. Chapter groups with the same thinking setting sent: 90 and 77 in the loop, 78 and 69 through the client, 12 (2 to 23) with Sonnet's grades and 8 (-2 to 21) with GPT-6.2 Sol's. Without a thinking setting the loop's groups arm scored 98. | `bookshelf-run.ts` and fast-agent cells | [fast-agent](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#fast-agent-with-the-draft-groups-extension) |
| 14 | Book sections, four books: correct answers for `flat` 91 and 84, `groups` 98 and 82, `search` 59 and 47, `fulltext` 96 and 83. Flat minus groups: -7 (95% interval -17 to 4) and 2 (-9 to 12). Median input tokens per trial 143,186, 80,681, 16,167 and 14,849. | First task set, written by Sonnet 5.5 | [results](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#book-sections-as-resources-2026-12-02), [full-text search](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#full-text-search) |
| 15 | A second task set written by GPT-6.2 Sol without the first set's rule against the section's wording: `flat` 88 and 60, `groups` 89 and 64, `search` 56 and 28, `fulltext` 83 and 59. | 39 new tasks | [second task set](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#a-second-task-set) |
| 16 | With no book, 68 and 45 correct. With the key sections in the prompt, 108 and 110. | First task set | [floor and ceiling](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#floor-and-ceiling) |
| 17 | Sections split into 1,677 parts of at most 4,000 characters: `flat` 93 and 81, `groups` 91 and 79, `fulltext` 91 and 82. Median input tokens per trial 492,889, 84,390 and 7,480. Median trial time 5.5, 6.8 and 5.1 seconds. | First task set | [over 1,000 units](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/4025f23/docs/experiments/2026-12-02-bookshelf-resources.md#over-1000-units) |

## Limits

- One catalog, from one vendor's OpenAPI document. Group names and descriptions are this demo's.
- One vendor's models and one vendor's search in the search-against-groups runs.
- The 18 multi-call jobs were keyed by one person, who revised the key twice after seeing results. Finding 2 uses the current key. The stored [Opus summary](https://github.com/olaservo/mcp-progressive-disclosure-evals/blob/2626482/results/workflow/2026-11-24-workflow-opus.txt) uses the first and shows 201.
- Nothing on the Cloudflare side was executed.
- These task sets cannot detect a small difference between arms.
- Book sections: the task writers read the section they wrote for, so 61 to 67% of a question's terms appear in its section's text, against 5 to 6% in its title and description. That favours `fulltext` over `search`. Findings 13 to 17 come from the eval's loop, not a client. All tasks come from one book, the graders are models with no human check, and the 1,677 parts are pieces of the same sections.
- Each run's own limits are at the end of its file in the evals repo.

## Opinions

Ola's, in her words. To be added.

## Questions for #19 and the positioning document

Not checked against the current text of either document.

1. Should #19 require a group description, or say what a client does when a group has none?
2. How should a client combine listings from several servers, and can it list some servers' groups and not others?
3. How should a client present groups of the same name from several servers?
4. Should a comparison of search against groups state how many tools a search returns?
5. #19 names `-32002` for an unknown group. Protocol revision 2026-07-28 answers a missing resource with `-32602`, and the TypeScript SDK maps `-32002` to it. Which should a server send?
6. Should tools a group disclosed stay callable after the server sends `tools/list_changed`? The fast-agent client keeps them, since they are not in `tools/list`.
7. `ListGroupsResult` and `GetGroupResult` extend `CacheableResult`, so 2026-07-28 requires `ttlMs` and `cacheScope`. #19 gives no values for them, and the TypeScript SDK adds them only to its own methods, so the bookshelf server sends neither. What should a server send, and must a client re-fetch at `ttlMs`?
8. When should `groups/list` paginate? With the 56 chapters at the top, the bookshelf server's single page was about 50 KB of JSON.
