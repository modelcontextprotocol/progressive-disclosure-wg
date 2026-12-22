import anyio
from mcp import Client
from mcp.server import MCPServer

from mcp_skills_v2 import Skill, Skills, SkillsV2ClientExtension, validate_output

refunds = Skill(
    "refunds", "Handle returned orders", "Check the order before requesting a refund."
)


@refunds.tool()
def issue_refund(order: str) -> str:
    """Request a refund."""
    return f"Requested for {order}"


server = MCPServer("Bookshop", extensions=[Skills(refunds)])


@server.tool()
def lookup() -> str:
    return "book"


async def main():
    async with Client(server, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        print([t.name for t in (await client.list_tools()).tools])
        (entry,) = (await api.list_skills()).skills
        result = await api.get_skill(entry.uri)
        print((await api.read_file(result.skill)).text)
        print([t.name for t in result.tools])
        response = await client.call_tool("issue_refund", {"order": "book"})
        validate_output(result.tools[0], response)
        print(response.content)


if __name__ == "__main__":
    anyio.run(main)
