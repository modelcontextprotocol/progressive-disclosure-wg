"""Two independent workflows share one server-local lookup tool."""

import anyio
from mcp import Client
from mcp.server import MCPServer

from mcp_skills_v2 import Skill, Skills, SkillsV2ClientExtension, validate_output


def lookup_order(order: str) -> str:
    """Look up an order."""
    return f"Order {order}: shipped"


def issue_refund(order: str) -> str:
    """Request a refund."""
    return f"Requested for {order}"


def track_shipment(order: str) -> str:
    """Check a shipment."""
    return f"Shipment for {order}: in transit"


refunds = Skill(
    "refunds",
    "Process refunds",
    instructions="Check the order before requesting a refund.",
    tools=[lookup_order, issue_refund],
)
shipping = Skill(
    "shipping",
    "Manage shipments",
    instructions="Check the order before tracking a shipment.",
    tools=[lookup_order, track_shipment],
)
server = MCPServer("Bookshop", extensions=[Skills(refunds, shipping)])


@server.tool()
def store_hours() -> str:
    """Available without opening either skill."""
    return "9–5"


async def main():
    async with Client(server, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        print("Top level:", [t.name for t in (await client.list_tools()).tools])
        # This demo has one server. Deduplicate by server and name across servers.
        visible = {}
        for entry in (await api.list_skills()).skills:
            result = await api.get_skill(entry.uri)
            print((await api.read_file(result.skill)).text)
            for tool in result.tools or []:
                if visible.setdefault(tool.name, tool) != tool:
                    raise ValueError(f"Conflicting tool: {tool.name}")
            print("Workflow tools so far:", sorted(visible))

        response = await client.call_tool("lookup_order", {"order": "123"})
        validate_output(visible["lookup_order"], response)
        print(response.content)


if __name__ == "__main__":
    anyio.run(main)
