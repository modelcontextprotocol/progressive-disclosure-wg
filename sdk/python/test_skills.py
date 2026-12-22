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
        assert [t.name for t in (await c.list_tools()).tools] == ["store_hours"]
        result = await c.call_tool("issue_refund", {"order": "123"})
        assert not result.is_error
        entries = {s.name: s for s in (await api.list_skills()).skills}
        assert entries.keys() == {"refunds", "shipping"}
        assert all("tools" not in entry.model_dump() for entry in entries.values())
        detail = await api.get_skill(entries["refunds"].uri)
        shipping = await api.get_skill(entries["shipping"].uri)
        refunds_tools = {t.name: t for t in detail.tools}
        shipping_tools = {t.name: t for t in shipping.tools}
        assert refunds_tools.keys() == {"lookup_order", "issue_refund"}
        assert shipping_tools.keys() == {"lookup_order", "track_shipment"}
        assert refunds_tools["lookup_order"] == shipping_tools["lookup_order"]
        assert not (await c.call_tool("lookup_order", {"order": "123"})).is_error
        tool = refunds_tools["issue_refund"]
        assert tool.name == "issue_refund" and tool.input_schema["required"] == [
            "order"
        ]
        validate_output(tool, result)
        with pytest.raises(ValueError):
            validate_output(
                tool, result.model_copy(update={"structured_content": {"result": 3}})
            )
        assert "Check the order" in (await api.read_file(detail.skill)).text
        assert [t.name for t in (await c.list_tools()).tools] == ["store_hours"]
    async with Client(server) as c:
        assert {t.name for t in (await c.list_tools()).tools} == {
            "store_hours",
            "lookup_order",
            "track_shipment",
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


@pytest.mark.anyio
async def test_existing_definitions_share_without_registering_handlers():
    shared = Tool(name="shared", input_schema={"type": "object"})
    ext = Skills(
        Skill("a", "First", tools=[shared]),
        Skill("b", "Second", tools=[shared.model_copy()]),
        Skill("guide", "Instructions only", tools=[]),
    )
    assert ext.tools() == []
    fixture = MCPServer("existing", extensions=[ext])
    async with Client(fixture, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        for entry in (await api.list_skills()).skills:
            expected = None if entry.name == "guide" else [shared]
            assert (await api.get_skill(entry.uri)).tools == expected


def test_conflicting():
    shared = Tool(name="shared", description="First", input_schema={})
    other = shared.model_copy(update={"description": "Second"})
    with pytest.raises(ValueError, match="Conflicting"):
        Skills(Skill("a", "First", tools=[shared]), Skill("b", "Second", tools=[other]))
    with pytest.raises(ValueError, match="Repeated"):
        Skills(Skill("a", "First", tools=[shared, shared]))


def test_conflicting_handlers():
    def first() -> int:
        return 1

    def second() -> int:
        return 2

    second.__name__ = first.__name__
    with pytest.raises(ValueError, match="Duplicate"):
        Skills(Skill("a", "First", tools=[first]), Skill("b", "Second", tools=[second]))


@pytest.mark.anyio
async def test_no_implicit_upgrade():
    from mcp.extensions.skills.client import SkillsClientExtension
    from mcp.shared.exceptions import MCPError

    async with Client(server, extensions=[SkillsClientExtension()]) as c:
        assert len((await c.list_tools()).tools) == 4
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
