import pytest
from mcp import Client
from mcp.server import MCPServer
from mcp_types import Tool

from demo import server
from mcp_skills_v2 import (
    Skill,
    Skills,
    SkillsV2ClientExtension,
    supports_v2,
    validate_output,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_stateless():
    async with Client(server, extensions=[SkillsV2ClientExtension()]) as c:
        assert supports_v2(c.server_capabilities)
        api = c.extension(SkillsV2ClientExtension)
        assert [t.name for t in (await c.list_tools()).tools] == ["lookup"]
        result = await c.call_tool("issue_refund", {"order": "123"})
        assert not result.is_error
        (entry,) = (await api.list_skills()).skills
        assert "tools" not in entry.model_dump()
        detail = await api.get_skill(entry.uri)
        (tool,) = detail.tools
        assert tool.name == "issue_refund" and tool.input_schema["required"] == [
            "order"
        ]
        validate_output(tool, result)
        with pytest.raises(ValueError):
            validate_output(
                tool, result.model_copy(update={"structured_content": {"result": 3}})
            )
        assert "Check the order" in (await api.read_file(detail.skill)).text
        assert [t.name for t in (await c.list_tools()).tools] == ["lookup"]
    async with Client(server) as c:
        assert {t.name for t in (await c.list_tools()).tools} == {
            "lookup",
            "issue_refund",
        }


@pytest.mark.anyio
async def test_plain_files(tmp_path):
    p = tmp_path / "policy"
    p.mkdir()
    (p / "SKILL.md").write_text(
        "---\nname: policy\ndescription: Rules\n---\nRead this."
    )
    async with Client(
        MCPServer("docs", extensions=[Skills(tmp_path)]),
        extensions=[SkillsV2ClientExtension()],
    ) as c:
        api = c.extension(SkillsV2ClientExtension)
        assert (await api.get_skill("skill://policy/SKILL.md")).tools is None


def test_conflicting():
    with pytest.raises(ValueError, match="Conflicting"):
        Skills(
            Skill("a", "First"),
            Skill("b", "Second"),
            scoped_tools={
                f"skill://{k}/SKILL.md": [
                    Tool(name="shared", description=k, input_schema={})
                ]
                for k in "ab"
            },
        )


@pytest.mark.anyio
async def test_no_implicit_upgrade():
    from mcp.extensions.skills.client import SkillsClientExtension
    from mcp.shared.exceptions import MCPError

    async with Client(server, extensions=[SkillsClientExtension()]) as c:
        assert len((await c.list_tools()).tools) == 2
        with pytest.raises(MCPError, match="revision 2 required"):
            await c.extension(SkillsClientExtension).list_skills()


@pytest.mark.anyio
async def test_no_implicit_downgrade():
    from mcp.extensions.skills.server import Skills as LegacySkills

    old = MCPServer(
        "old", extensions=[LegacySkills(Skill("example", "Example").definition)]
    )
    async with Client(old, extensions=[SkillsV2ClientExtension()]) as c:
        with pytest.raises(ValueError, match="revision 2 required"):
            await c.extension(SkillsV2ClientExtension).list_skills()


@pytest.mark.anyio
async def test_shared_binding():
    a, b = Skill("a", "First"), Skill("b", "Second")

    @a.tool()
    @b.tool()
    def shared() -> int:
        return 1

    fixture = MCPServer("shared", extensions=[Skills(a, b)])
    async with Client(fixture, extensions=[SkillsV2ClientExtension()]) as c:
        api = c.extension(SkillsV2ClientExtension)
        first, second = (await api.list_skills()).skills
        assert (await api.get_skill(first.uri)).tools == (
            await api.get_skill(second.uri)
        ).tools
        assert not (await c.list_tools()).tools
        assert not (await c.call_tool("shared", {})).is_error
