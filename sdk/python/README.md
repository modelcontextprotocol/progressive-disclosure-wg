# Skills revision 2 prototype

This local working group experiment adds tool discovery to the existing Skills extension (SEP-2640). The revision field and result shape are proposals. The Python package uses the extension, tool binding and middleware APIs in MCP 2.4.0. It runs independently of a python-sdk fork.

## Try it

From this directory with uv and Python 3.13 available, run

```sh
uv sync --locked --python 3.13
uv run --frozen python demo.py
uv run --frozen pytest -q
```

## Shared tools and workflow membership

Create the extension, declare each tool's memberships, then construct the server. The SDK collects extension bindings during server construction. Use `@server.tool()` for tools that should always be visible.

```python
from mcp.server import MCPServer
from mcp_skills_v2 import Skill, Skills

refunds = Skill("refunds", "Process refunds")
shipping = Skill("shipping", "Manage shipments")
extension = Skills(refunds, shipping)

@extension.tool(skills=[refunds, shipping])
def lookup_order(order_id: str) -> str:
    return f"Order {order_id}: shipped"

@extension.tool(skills=[refunds])
def issue_refund(order_id: str) -> str:
    return f"Requested for {order_id}"

@extension.tool(skills=[shipping])
def track_shipment(order_id: str) -> str:
    return f"Shipment for {order_id}: in transit"

server = MCPServer("Bookshop", extensions=[extension])

@server.tool()
def store_hours() -> str:
    return "9–5"
```

The decorator takes one or more distinct `Skill` objects from this extension. Use the same instances you passed to `Skills`. The [runnable demo](demo.py) shows registration and client discovery.

For a client using revision 2, this server's `tools/list` always returns just `store_hours`. The client combines it with the definitions from the skills it has read.

| Skills read | Callable tools shown by the demo client |
|---|---|
| None | `store_hours` |
| Refunds | `store_hours`, `lookup_order`, `issue_refund` |
| Shipping | `store_hours`, `lookup_order`, `track_shipment` |
| Both | `store_hours`, `lookup_order`, `issue_refund`, `track_shipment` |

Each `skills/get` carries the full definition of `lookup_order`. The demo verifies the Markdown and merges identical definitions by name within the server. The call uses `lookup_order` alone. The SDK may warn that the tool is absent from its flat schema cache. The example checks the result against the retrieved schema with `validate_output`.

### Existing tools and generated workflows

When functions or MCP definitions already exist, supply membership on each skill. Given the same three functions, the following alternative registers the same tools.

```python
refunds = Skill("refunds", "Process refunds", tools=[lookup_order, issue_refund])
shipping = Skill("shipping", "Manage shipments", tools=[lookup_order, track_shipment])
extension = Skills(refunds, shipping)
```

Both styles can be combined in one extension. Declare each skill–tool pair once. Use `tools=[]` or omit the argument for an instructions-only skill. The `@skill.tool()` decorator appends a function to the same list before constructing `Skills`. Reuse the same function object across skills to register a single handler. A low-level server can instead pass existing `mcp_types.Tool` definitions in each list and retain its own dispatcher. Repeated names within a skill, conflicting definitions and different functions with the same name are rejected.

### What about nested skills?

The graph has two kinds of nodes, skills and tools. An edge means the skill discloses that tool. Two skills can share a tool without either one loading the other. For example, reading refunds does not expose `track_shipment`. A skill can mention another workflow in its instructions, but there is no child-skill field, recursive loading or inherited membership. To share a prerequisite today, include it explicitly in each workflow that needs it.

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

The scope is a static catalog with one level of tools. Nested skills, prompts, server-side activation, durable schema caches and principal-specific catalogs are outside this experiment. Middleware filters returned pages, so a client should follow cursors even after an empty page. One SDK issue for follow-up is a public way to pass the retrieved output schema into ordinary calls without a redundant list lookup.
