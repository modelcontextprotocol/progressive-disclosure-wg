# Skills

A **skill** is a directory of instructions that teaches an agent how to do one job. The agent sees its name and description up front, and reads the rest only when it needs it.

> **Working Group Prototype**
>
> The [Skills extension](https://modelcontextprotocol.io/extensions/skills/overview) lets your server ship skills next to the tools they describe. Revision 2 lets the server declare which tools and resources each skill needs, so a client can automatically load their definitions when it reads the skill.

Run the [Bookshop example](demo.py) from the repository root with [uv](https://docs.astral.sh/uv/). The client and server run in the same process.

```sh
cd sdk/python
uv sync --locked --python 3.13
uv run --frozen python demo.py
uv run --frozen pytest -q
```

## Serving a skill

In Bookshop, refunds and shipping both need the order lookup and store policy. Declare each once and pass both skills to the decorator. Register `issue_refund` directly on `refunds` because only that skill needs it.

```python
from mcp_skills_v2 import MCPServer, Skill, Skills

refunds = Skill(
    "refunds",
    "Process refunds",
    instructions="Check the order before requesting a refund.",
)
shipping = Skill(
    "shipping",
    "Manage shipments",
    instructions="Check the order before tracking a shipment.",
)
skills_extension = Skills(refunds, shipping)
server = MCPServer("Bookshop", extensions=[skills_extension])


@skills_extension.tool(skills=[refunds, shipping])
def lookup_order(order_id: str) -> str:
    """Look up an order."""
    return f"Order {order_id}: shipped"


@refunds.tool()
def issue_refund(order_id: str) -> str:
    """Ask the shop to refund an order."""
    return f"Requested for {order_id}"


@shipping.tool()
def track_shipment(order_id: str) -> str:
    return f"Shipment for {order_id}: in transit"


@skills_extension.resource("shop://policy", skills=[refunds, shipping])
def store_policy() -> str:
    return "Return a book within 30 days of delivery."


@shipping.resource("shop://orders/{order_id}/delivery")
def delivery_status(order_id: str) -> str:
    return f"Order {order_id} arrives on Friday."


@server.tool()
def store_hours() -> str:
    return "9–5"
```

* Import `MCPServer` from `mcp_skills_v2` to put the decorators before or after server construction. This subclass registers new handlers with the SDK as you declare them. The stock SDK collects extension bindings once at construction and has no binding for resource templates. Use the subclass for template handlers.
* Use `@server.tool()` and `@server.resource(uri)` for entries the agent should see immediately.

### Grouping existing tools and resources

If you already have functions and resources, pass them directly to `Skill`. A workflow generator can use this form in place of the decorators.

```python
from mcp.server.mcpserver.resources import TextResource

policy = TextResource(
    uri="shop://policy", text="Return a book within 30 days of delivery."
)
refunds = Skill(
    "refunds", "Process refunds", tools=[lookup_order, issue_refund], resources=[policy]
)
shipping = Skill(
    "shipping",
    "Manage shipments",
    tools=[lookup_order, track_shipment],
    resources=[policy],
)
skills_extension = Skills(refunds, shipping)
```

Each skill can include the same function or resource once. If your server already handles calls and reads, pass `mcp_types.Tool`, `mcp_types.Resource` or `mcp_types.ResourceTemplate` definitions to describe them.

For skills on disk, pass the directory to `Skills` as shown in the [SDK guide](https://github.com/modelcontextprotocol/python-sdk/blob/v2.4.1/docs/advanced/skills.md#serving-a-skill).

## Using skills in your agent

If you're building the agent, you need to tell the model which skills exist, and give it a tool that reads them.

Register `SkillsV2ClientExtension` and use the URI of a skill to fetch its entry.

```python
import anyio
from mcp import Client

from demo import server
from mcp_skills_v2 import SkillsV2ClientExtension


async def main():
    async with Client(server, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        for entry in (await api.list_skills()).skills:
            result = await api.get_skill(entry.uri)
            print((await api.read_file(result.skill)).text)
            print([tool.name for tool in result.tools or []])
            print([resource.uri for resource in result.resources or []])
            print([t.uri_template for t in result.resource_templates or []])


anyio.run(main)
```

`read_file` **verifies** each file before returning it. It checks that the entry lists the file, and compares the file's size and digest with the entry. For `SKILL.md`, it compares the frontmatter too. If a check fails, you get a `SkillVerificationError`.

Each digest covers one file’s contents. The server sends primitive definitions separately, so adding `issue_refund` to the refunds skill leaves the digest of `SKILL.md` unchanged.

## What changes in revision 2?

* `skills/get` can return `tools`, `resources` and `resourceTemplates` alongside `skill`. These optional arrays describe the primitives associated with the skill.
* `tools/list`, `resources/list` and `resources/templates/list` omit primitives associated with skills. Clients without revision 2 get the full lists.

**Deferred:** Prompt grouping. MCP Python 2.4.0 has no prompt binding hook for extensions.

Adapted from the MCP Python SDK [Skills guide](https://github.com/modelcontextprotocol/python-sdk/blob/v2.4.1/docs/advanced/skills.md) and [examples](https://github.com/modelcontextprotocol/python-sdk/tree/v2.4.1/docs_src/skills). See the [SDK license](LICENSE.python-sdk).
