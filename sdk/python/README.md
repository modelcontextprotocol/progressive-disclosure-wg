# Skills

A **skill** is a directory of instructions that teaches an agent how to do one job. The agent sees its name and description up front, and reads the rest only when it needs it.

The [Skills extension](https://modelcontextprotocol.io/extensions/skills/overview) lets your server ship skills next to the tools they describe.

> **Working group prototype.** Revision 2 also lets a skill describe the tools and resources an agent needs for a job. This is an experiment based on [SEP-2640](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/2640).

Run the [Bookshop example](demo.py) from the repository root with [uv](https://docs.astral.sh/uv/). The client and server run in the same process.

```sh
cd sdk/python
uv sync --locked --python 3.13
uv run --frozen python demo.py
uv run --frozen pytest -q
```

The agent sees `store_hours` up front. Reading refunds adds `lookup_order`, `issue_refund` and the store policy. Reading shipping adds shipment tracking and delivery information. Both skills share the same order lookup and policy.

## Serving a skill

Your bookshop server has tools to look up an order and request a refund. The agent also needs your returns policy and the steps to follow, which are too long for a tool description. Put them in a skill, in its own directory:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` follows the [Agent Skills](https://agentskills.io/) format. Its YAML **frontmatter** has a `name`, which must match the directory name, and a `description`:

```markdown
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

1. Ask for the order number and the reason for the return.
2. Call `lookup_order`, and check the order against `references/policy.md`.
3. If it qualifies, confirm the amount with the customer, then call `issue_refund`.
4. If it doesn't, tell the customer which rule applies.
```

Write your returns policy in `references/policy.md`, then pass the `skills/` directory to `Skills`.

```python
from pathlib import Path

from mcp_skills_v2 import MCPServer, Skills

mcp = MCPServer("Bookshop", extensions=[Skills(Path(__file__).parent / "skills")])
```

* Every directory with a `SKILL.md` is a skill, at any depth. To load skills from more than one path, write `Skills(first, second)`.
* Every file in a skill becomes a resource, such as `skill://refunds/references/policy.md`. Hidden files like `.env` are left out, and a symlink raises `ValueError` by default.
* The files are read once, at startup. Restart the server to pick up an edit.

## Writing a skill in Python

To build a skill from your code or data, create a `Skill` and pass it to `Skills`. The SDK writes the `SKILL.md`, with `instructions` as its body.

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
extension = Skills(refunds, shipping)
server = MCPServer("Bookshop", extensions=[extension])


@extension.tool(skills=[refunds, shipping])
def lookup_order(order_id: str) -> str:
    """Look up an order."""
    return f"Order {order_id}: shipped"


@refunds.tool()
def issue_refund(order_id: str) -> str:
    """Ask the shop to refund an order."""
    return f"Requested for {order_id}"


@extension.tool(skills=[shipping])
def track_shipment(order_id: str) -> str:
    return f"Shipment for {order_id}: in transit"


@extension.resource("shop://policy", skills=[refunds, shipping])
def store_policy() -> str:
    return "Return a book within 30 days of delivery."


@shipping.resource("shop://delivery")
def delivery_policy() -> str:
    return "Delivery takes 3–5 days."


@server.tool()
def store_hours() -> str:
    return "9–5"
```

* Use `@refunds.tool()` or `@shipping.resource(uri)` for one skill. Use the extension decorators to share a function across skills.
* Import `MCPServer` from `mcp_skills_v2` to put the decorators before or after server construction. This subclass registers new handlers with the SDK as you declare them. The stock SDK collects extension bindings once when it constructs the server.
* Use `@server.tool()` and `@server.resource(uri)` for entries the agent should see immediately.
* To group existing functions and resources, pass them directly. For example, a workflow generator could use the following in place of the decorators.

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
extension = Skills(refunds, shipping)
```

Each skill can include the same function or resource once. If your server already handles calls and reads, pass `mcp_types.Tool` and `mcp_types.Resource` definitions to describe them.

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


anyio.run(main)
```

`read_file` **verifies** each file before returning it. It checks that the entry lists the file, and compares the file's size and digest with the entry. For `SKILL.md`, it compares the frontmatter too. If a check fails, you get a `SkillVerificationError`.

## What changes in revision 2?

Both peers advertise `{"revision": "2"}` under `io.modelcontextprotocol/skills` in their extension settings.

* `skills/list` and the `skill` field of `skills/get` stay unchanged. In particular, `skill.resources` still describes the skill's files and their digests.
* `skills/get` can also return `tools` and `resources` alongside `skill`. These optional arrays contain MCP definitions from the server. The file digests don't cover them.
* `tools/list` and `resources/list` omit grouped entries even after a read. Follow pagination cursors through empty pages. Clients without revision 2 get the full lists. Skills requests require matching revisions.
* Call tools by name and read resources by URI. A caller can do either before reading the skill, so check access in each handler.
* The SDK may warn that `lookup_order` is missing from its tool list. The demo checks the output against the retrieved schema. Look for `Order 123: shipped` in the final line.

This prototype groups concrete resources. Resource templates and prompts retain ordinary SDK discovery. Prompt grouping is deferred because MCP Python 2.4.0 has no prompt binding hook for extensions.

Adapted from the MCP Python SDK [Skills guide](https://github.com/modelcontextprotocol/python-sdk/blob/v2.4.1/docs/advanced/skills.md) and [examples](https://github.com/modelcontextprotocol/python-sdk/tree/v2.4.1/docs_src/skills). See the [SDK license](LICENSE.python-sdk).
