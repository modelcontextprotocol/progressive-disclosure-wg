# Skills revision 2 prototype

This local working group experiment adds tool discovery to the existing Skills extension (SEP-2640). The revision field and result shape are proposals. The Python package uses the extension, tool binding and middleware APIs in MCP 2.4.0. It runs independently of a python-sdk fork.

## Try it

From this directory with uv and Python 3.13 available, run

```sh
uv sync --locked --python 3.13
uv run --frozen python demo.py
uv run --frozen pytest -q
```

The Bookshop demo lists only `lookup`, loads the refunds manifest, verifies and reads its Markdown, discovers `issue_refund`, then calls it by name. The SDK may warn that the tool is absent from its flat schema cache. The example checks the result against the retrieved schema with `validate_output`.

To check against a sibling SDK checkout, run

```sh
PYTHONPATH=../../../python-sdk/src:../../../python-sdk/src/mcp-types uv run --frozen pytest -q
```

## Proposal for the working group

Both peers advertise the same extension identifier in their capabilities. Each provides the string revision below. The server retains existing settings such as `directoryRead`.

```json
{"extensions":{"io.modelcontextprotocol/skills":{"revision":"2"}}}
```

* `skills/list` retains the existing paged summaries and skill URIs.
* `skills/get` takes the existing URI. The result retains `skill` unchanged and optionally carries a sibling `tools` array of MCP Tool objects. Absence means no tools. The following fragment shows only the added field.

```json
{"tools":[{"name":"issue_refund","inputSchema":{"type":"object","properties":{"order":{"type":"string"}},"required":["order"]}}]}
```

* `resources/read` and directory reads keep the existing resource and verification semantics. Tools have names only. Their schemas are supplied by the connected server and are outside the Markdown digest.
* `tools/list` may be incomplete for negotiated clients. Reading a skill never changes the server's list. Ordinary `tools/call` uses the server-local name, including before discovery. The server must authorize each call independently.
* The prototype leaves flat discovery complete for clients without revision 2 and rejects their Skills requests. An older Skills client can see the identifier and fail on the first Skills method. The MVP assumes a coordinated opt-in. A deployment requiring concurrent support would need a separate compatibility decision.
* A tool may appear in several skills under the same name and definition. Conflicting definitions are rejected. Reserve a distinct name for each top-level tool. A code skill registers its decorated functions once. For an existing low-level server, supply `scoped_tools` keyed by skill URI and keep its call dispatcher.

The scope is a static catalog with one level of tools. Nested skills, prompts, server-side activation, durable schema caches and principal-specific catalogs are outside this experiment. Middleware filters returned pages, so a client should follow cursors even after an empty page. One SDK issue for follow-up is a public way to pass the retrieved output schema into ordinary calls without a redundant list lookup.
