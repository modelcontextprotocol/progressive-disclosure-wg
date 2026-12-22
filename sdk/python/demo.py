import anyio
from mcp import Client
from mcp.shared.uri_template import UriTemplate

from mcp_skills_v2 import (
    MCPServer,
    Skill,
    Skills,
    SkillsV2ClientExtension,
    validate_output,
)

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


async def main():
    async with Client(server, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        visible = {t.name: t for t in (await client.list_tools()).tools}
        print("Top level:", sorted(visible))
        for entry in (await api.list_skills()).skills:
            result = await api.get_skill(entry.uri)
            print((await api.read_file(result.skill)).text)
            for resource in result.resources or []:
                print("Resource:", resource.uri)
            for template in result.resource_templates or []:
                uri = UriTemplate.parse(template.uri_template).expand(
                    {"order_id": "123"}
                )
                delivery = await client.read_resource(uri)
                print(delivery.contents[0].text)
            for tool in result.tools or []:
                if visible.setdefault(tool.name, tool) != tool:
                    raise ValueError(f"Conflicting tool: {tool.name}")
            print("Visible tools:", sorted(visible))

        policy = await client.read_resource("shop://policy")
        print(policy.contents[0].text)
        response = await client.call_tool("lookup_order", {"order_id": "123"})
        validate_output(visible["lookup_order"], response)
        print(response.content)


if __name__ == "__main__":
    anyio.run(main)
