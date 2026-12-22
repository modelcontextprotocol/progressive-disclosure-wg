# Discover MCP tools through Skills

Can a client find the tools for a refund without loading every shipping tool?
This Python prototype lets a server return tool definitions alongside a skill.
In the Bookshop example, refunds and shipping share one order lookup. Each
workflow also has one action of its own.

This is a working group experiment based on the Skills extension (SEP-2640).
The revision flag, the extra field on `skills/get` and the incomplete
`tools/list` are proposals.

## Run the Bookshop demo

From the repository root on this branch, use [uv](https://docs.astral.sh/uv/)
to run the client and server in the same process. The demo uses mock orders
and the published MCP Python SDK 2.4.0. You don't need an SDK checkout,
a model or API keys.

```sh
cd sdk/python
uv sync --locked --python 3.13
uv run --frozen python demo.py
uv run --frozen pytest -q
```

Watch the client's tool list grow as it reads each skill.

| Step | Tools the client has discovered |
| --- | --- |
| Connect | `store_hours` |
| Read refunds | `store_hours`, `lookup_order`, `issue_refund` |
| Read shipping too | `store_hours`, `lookup_order`, `issue_refund`, `track_shipment` |

The client keeps one copy of `lookup_order` and calls it with
`{"order_id": "123"}`. Look for **Order 123: shipped** in the final line.

**Expect an SDK warning** that `lookup_order` is missing from the server's
tool list. The SDK looks there for output schemas. [The demo](demo.py)
uses `validate_output` to check the result against the schema from the skill.

**Try it yourself.** In the loop in `demo.py`, skip the refunds entry with
`if entry.name == "refunds": continue` before calling `get_skill`. You should
still see the order status, but `issue_refund` should never appear.

## Put a tool in more than one skill

Use the same `Skill` objects when creating the extension and decorating
functions. Finish registering skill tools **before** constructing
`MCPServer`, which collects their handlers. Use `@server.tool()` for tools
everyone should see immediately.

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

### Group existing tools or generate workflows

If the three functions already exist, you can group them directly. Use this
in place of the skill decorators above, then pass `extension` to `MCPServer`.

```python
refunds = Skill("refunds", "Process refunds", tools=[lookup_order, issue_refund])
shipping = Skill("shipping", "Manage shipments", tools=[lookup_order, track_shipment])
extension = Skills(refunds, shipping)
```

- Reuse the same function in several skills to register one handler. You can
  mix both styles if you declare each tool only once per skill. Conflicting
  definitions or different functions with the same name raise an error.
- If your server already dispatches calls, pass `mcp_types.Tool` definitions
  in `tools`. The extension advertises them and leaves dispatch to your server.
- For instructions alone, omit `tools`.

If you prefer `@refunds.tool()`, use it **before** creating `Skills`. The
extension copies the tool list at construction. Using that decorator later
raises an error. Once you have an extension, use
`@extension.tool(skills=[refunds])` until you create the server.

Skills can overlap without nesting. Reading refunds never loads shipping.
If two workflows need the same prerequisite, include it in both. The
prototype doesn't follow references to other skills in the instructions.

## What changes on the wire?

Both peers advertise the existing extension identifier with the proposed
string revision `"2"` in their capabilities. The server also retains settings
such as `directoryRead`.

```json
{"extensions": {"io.modelcontextprotocol/skills": {"revision": "2"}}}
```

1. **List.** `skills/list` still returns paged summaries and skill URIs.
   In Bookshop, `tools/list` returns only `store_hours`, even after the client
   reads both skills. Follow the cursor even if filtering leaves a page empty.
2. **Read.** Call `skills/get` with `{"uri": "skill://refunds/SKILL.md"}`.
   The result keeps the existing `skill` field and adds an optional sibling
   `tools` array of MCP Tool definitions. An absent array means no tools.
   Here's an abbreviated result with just the shared tool and its input schema.

```json
{
  "skill": {"uri": "skill://refunds/SKILL.md"},
  "tools": [
    {
      "name": "lookup_order",
      "inputSchema": {
        "type": "object",
        "properties": {"order_id": {"type": "string"}},
        "required": ["order_id"]
      }
    }
  ]
}
```

3. **Merge.** The demo client uses `SkillsV2ClientExtension` to read the
   instructions and verify the Markdown. Resource and directory reads are
   unchanged. The digest covers the file only. Tool schemas come from the
   connected server. Keep one definition per server and tool name, and
   reject conflicting definitions.
4. **Call.** Use ordinary `tools/call` with
   `{"name": "lookup_order", "arguments": {"order_id": "123"}}`.
   Tools keep their names. They get no URI or activation step.

### What about prompts and resources?

The prototype groups tools only. Skill files such as `SKILL.md` are already
MCP resources. To include supporting files, pass the SDK’s
`SkillDefinition(..., files=...)` directly to `Skills`. The `Skill` constructor
above doesn’t group arbitrary server resources or prompts. Their discovery
stays unchanged.

## Questions for working group review

- **Can clients work with an incomplete list?** The client builds its own
  catalog. How should the SDK use a retrieved output schema without another
  `tools/list` lookup?
- **What happens when revisions differ?** This prototype requires both peers to
  choose revision 2. Clients without it get the full flat tool list. An older
  Skills client can recognize the identifier but its first Skills request
  will fail. The revision 2 client also refuses Skills requests against an
  older server.
- **What does discovery guarantee?** A client that knows a tool name can
  call it before reading a skill. Servers must authorize each call
  independently. [The tests](test_skills.py) exercise this behavior, shared
  handlers and revision mismatches.
