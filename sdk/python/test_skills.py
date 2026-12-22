import pytest
from mcp import Client
from mcp.server import MCPServer as StockServer
from mcp.server.mcpserver.resources import ResourceTemplate as ServerTemplate
from mcp.server.mcpserver.resources import TextResource
from mcp.shared.uri_template import UriTemplate
from mcp_types import Resource, ResourceTemplate, Tool

from demo import server
from mcp_skills_v2 import (
    MCPServer,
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
        result = await c.call_tool("issue_refund", {"order_id": "123"})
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
        assert not (await c.call_tool("lookup_order", {"order_id": "123"})).is_error
        tool = refunds_tools["issue_refund"]
        assert tool.name == "issue_refund" and tool.input_schema["required"] == [
            "order_id"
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

    fixture = StockServer("shared", extensions=[Skills(a, b)])
    async with Client(fixture, extensions=[SkillsV2ClientExtension()]) as c:
        api = c.extension(SkillsV2ClientExtension)
        first, second = (await api.list_skills()).skills
        assert (await api.get_skill(first.uri)).tools == (
            await api.get_skill(second.uri)
        ).tools
        assert not (await c.list_tools()).tools
        assert not (await c.call_tool("shared", {})).is_error


@pytest.mark.anyio
async def test_constructor_and_extension_decorator_are_equivalent():
    def lookup(order_id: str) -> str:
        return order_id

    explicit = Skills(
        Skill("a", "First", tools=[lookup]), Skill("b", "Second", tools=[lookup])
    )
    a, b = Skill("a", "First"), Skill("b", "Second")
    decorated = Skills(a, b)
    assert decorated.tool(skills=[a, b])(lookup) is lookup
    a, b = Skill("a", "First", tools=[lookup]), Skill("b", "Second")
    mixed = Skills(a, b)
    mixed.tool(skills=[b])(lookup)

    async def exercise(ext):
        fixture = MCPServer("shop", extensions=[ext])
        assert len(ext.tools()) == 1
        async with Client(fixture, extensions=[SkillsV2ClientExtension()]) as client:
            api = client.extension(SkillsV2ClientExtension)
            assert not (await client.list_tools()).tools
            definitions = {
                entry.uri: (await api.get_skill(entry.uri)).tools
                for entry in (await api.list_skills()).skills
            }
            assert len(definitions) == 2
            assert all(
                [t.name for t in tools] == ["lookup"] for tools in definitions.values()
            )
            result = await client.call_tool("lookup", {"order_id": "123"})
            assert not result.is_error
            return definitions, result.content

    expected = await exercise(explicit)
    assert await exercise(decorated) == expected
    assert await exercise(mixed) == expected


def test_decorator_rejects_invalid_membership_without_partial_registration():
    a, b = Skill("a", "First"), Skill("b", "Second")
    ext = Skills(a, b)

    def lookup() -> int:
        return 1

    for targets in ([], [a, a], [a, Skill("b", "Second")]):
        with pytest.raises(ValueError):
            ext.tool(skills=targets)(lookup)
    assert not ext.tools()
    ext.tool(skills=[b])(lookup)
    with pytest.raises(ValueError, match="Repeated"):
        ext.tool(skills=[a, b])(lookup)
    ext.tool(skills=[a])(lookup)
    assert len(ext.tools()) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    "stage",
    [
        "constructor",
        "before_extension",
        "after_extension",
        "before_server",
        "after_server",
    ],
)
async def test_shared_declarations(stage):
    def lookup(order_id: str) -> str:
        return order_id

    def policy() -> str:
        return "30 days"

    uri = "shop://returns"
    a, b = Skill("a", "First"), Skill("b", "Second")
    if stage == "constructor":
        shared = TextResource(uri=uri, name="policy", text=policy())
        a = Skill("a", "First", tools=[lookup], resources=[shared])
        b = Skill("b", "Second", tools=[lookup], resources=[shared])
    elif stage == "before_extension":
        for skill in (a, b):
            skill.tool()(lookup)
            skill.resource(uri)(policy)

    ext = Skills(a, b)
    if stage == "after_extension":
        for skill in (a, b):
            skill.tool()(lookup)
            skill.resource(uri)(policy)
    elif stage == "before_server":
        ext.tool(skills=[a, b])(lookup)
        ext.resource(uri, skills=[a, b])(policy)

    shop = MCPServer("shop", extensions=[ext])
    if stage == "after_server":
        a.tool()(lookup)
        ext.tool(skills=[b])(lookup)
        ext.resource(uri, skills=[a])(policy)
        b.resource(uri)(policy)

    @shop.resource("shop://hours")
    def hours() -> str:
        return "9–5"

    @shop.prompt()
    def greeting() -> str:
        return "Welcome"

    assert len(ext.tools()) == 1
    assert sum(r.resource.uri == uri for r in ext.resources()) == 1
    async with Client(shop) as client:
        assert [t.name for t in (await client.list_tools()).tools] == ["lookup"]
        flat = {r.uri: r for r in (await client.list_resources()).resources}
        assert uri in flat
    async with Client(shop, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        assert not (await client.list_tools()).tools
        assert [p.name for p in (await client.list_prompts()).prompts] == ["greeting"]
        greeting_result = await client.get_prompt("greeting")
        assert greeting_result.messages[0].content.text == "Welcome"
        assert (await client.read_resource(uri)).contents[0].text == "30 days"
        assert {
            r.uri for r in (await client.list_resources()).resources
        } == flat.keys() - {uri}
        for entry in (await api.list_skills()).skills:
            result = await api.get_skill(entry.uri)
            assert result.resources == [flat[uri]]
            assert [r.uri for r in result.skill.resources] == [entry.uri]
            assert (await api.read_file(result.skill)).text
            assert [t.name for t in result.tools] == ["lookup"]
        order = await client.call_tool("lookup", {"order_id": "123"})
        assert order.content[0].text == "123"
        assert {
            r.uri for r in (await client.list_resources()).resources
        } == flat.keys() - {uri}


def test_resource_conflicts():
    resource = Resource(uri="shop://policy", name="policy")
    a = Skill("a", "First", resources=[resource])
    b = Skill("b", "Second")
    ext = Skills(a, b)
    assert len(ext.resources()) == 2  # SKILL.md files
    with pytest.raises(ValueError, match="Conflicting"):
        ext.resource(resource.uri, skills=[b])(read_policy)
    with pytest.raises(ValueError, match="Repeated"):
        ext.resource(resource.uri, skills=[b, a])(read_policy)
    with pytest.raises(ValueError, match="Conflicting"):
        b.resource("skill://a/SKILL.md")(read_policy)
    with pytest.raises(ValueError, match="Mismatch"):
        b.resource("shop://{id}")(read_policy)
    assert len(ext.resources()) == 2


def read_policy():
    return "policy"


@pytest.mark.anyio
async def test_skill_used_by_two_extensions():
    s = Skill("shared", "Shared")
    first, second = Skills(s), Skills(s)
    shops = [MCPServer("shop", extensions=[ext]) for ext in (first, second)]

    @s.tool()
    def lookup() -> str:
        return "ok"

    @first.tool(skills=[s])
    def local() -> str:
        return "first"

    for shop, expected in zip(shops, [{"lookup", "local"}, {"lookup"}], strict=True):
        async with Client(shop) as client:
            assert {t.name for t in (await client.list_tools()).tools} == expected


@pytest.mark.anyio
@pytest.mark.parametrize(
    "stage",
    ["constructor", "before_extension", "before_server", "after_server", "external"],
)
async def test_shared_template(stage):
    uri = "shop://orders/{order_id}/delivery"

    def delivery(order_id: str) -> str:
        return f"Order {order_id}"

    resources = []
    if stage == "constructor":
        resources = [
            ServerTemplate.from_function(delivery, uri, name="status", title="Delivery")
        ]
    elif stage == "external":
        resources = [
            ResourceTemplate(
                uri_template=uri,
                name="delivery",
                description="",
                mime_type="text/plain",
            )
        ]
    a = Skill("a", "First", resources=resources)
    b = Skill("b", "Second", resources=resources)
    if stage == "before_extension":
        a.resource(uri)(delivery)
        b.resource(uri)(delivery)
    ext = Skills(a, b, Skill("guide", "Instructions only"))
    if stage == "before_server":
        ext.resource(uri, skills=[a, b])(delivery)
    shop = MCPServer("Bookshop", extensions=[ext])
    if stage == "after_server":
        a.resource(uri)(delivery)
        ext.resource(uri, skills=[b])(delivery)
    if stage == "external":
        assert not await shop.list_resource_templates()
        shop.resource(uri)(delivery)

    @shop.resource("shop://books/{isbn}")
    def book(isbn: str) -> str:
        return isbn

    async with Client(shop) as client:
        templates = (await client.list_resource_templates()).resource_templates
        assert len(templates) == 2
        flat = {t.uri_template: t for t in templates}
        assert set(flat) == {uri, "shop://books/{isbn}"}
        if stage == "constructor":
            assert flat[uri].title == "Delivery"
    async with Client(shop, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        public = [flat["shop://books/{isbn}"]]
        assert (await client.list_resource_templates()).resource_templates == public
        for entry in (await api.list_skills()).skills:
            result = await api.get_skill(entry.uri)
            assert result.resources is None
            assert result.skill.resources == entry.resources
            if entry.name == "guide":
                assert result.resource_templates is None
                continue
            assert result.resource_templates == [flat[uri]]
            wire = result.model_dump(by_alias=True)
            assert wire["resourceTemplates"][0]["uriTemplate"] == uri
            expanded = UriTemplate.parse(
                result.resource_templates[0].uri_template
            ).expand({"order_id": "123"})
            assert (await client.read_resource(expanded)).contents[
                0
            ].text == "Order 123"
        assert (await client.list_resource_templates()).resource_templates == public


@pytest.mark.anyio
async def test_template_conflicts_and_invalid_parameters():
    a, b = Skill("a", "First"), Skill("b", "Second")
    ext = Skills(a, b)
    shop = MCPServer("shop", extensions=[ext])
    uri = "shop://books/{isbn}"

    @a.resource(uri)
    def book(isbn: str) -> str:
        return isbn

    with pytest.raises(ValueError, match="Duplicate"):

        @b.resource(uri)
        def other(isbn: str) -> str:
            return "other"

    with pytest.raises(ValueError, match="Repeated"):
        ext.resource(uri, skills=[b, a])(book)
    with pytest.raises(ValueError, match="Mismatch"):
        a.resource("shop://orders/{order_id}")(book)
    with pytest.raises(ValueError, match="default"):
        a.resource("shop://books{?isbn}")(book)
    b.resource(uri)(book)
    assert len(await shop.list_resource_templates()) == 1


@pytest.mark.anyio
async def test_file_digest_covers_only_the_file():
    refunds = Skill("refunds", "Process refunds", "Check the order.")
    shop = MCPServer("shop", extensions=[Skills(refunds)])
    async with Client(shop, extensions=[SkillsV2ClientExtension()]) as client:
        api = client.extension(SkillsV2ClientExtension)
        before = await api.get_skill("skill://refunds/SKILL.md")

        @refunds.tool()
        def issue_refund() -> str:
            return "requested"

        after = await api.get_skill(before.skill.uri)
        assert before.tools is None
        assert [t.name for t in after.tools] == ["issue_refund"]
        assert before.skill.resources == after.skill.resources
        verified = await api.read_file(after.skill)
        assert verified.text.rstrip().endswith("Check the order.")


@pytest.mark.parametrize("kind", ["tool", "resource"])
def test_conflict_when_attaching_skill(kind):
    from mcp.server.mcpserver.tools import Tool as FunctionTool

    def lookup(value: str) -> str:
        return value

    def public() -> str:
        return "public"

    uri = "shop://policy"
    if kind == "tool":
        skill = Skill("orders", "Orders", tools=[lookup])
        options = {"tools": [FunctionTool.from_function(public, name="lookup")]}
    else:
        skill = Skill(
            "orders", "Orders", resources=[TextResource(uri=uri, text="private")]
        )
        options = {"resources": [TextResource(uri=uri, text="public")]}
    with pytest.raises(ValueError, match="Conflicting"):
        MCPServer("shop", extensions=[Skills(skill)], **options)


@pytest.mark.anyio
async def test_public_handlers_survive_conflicting_skill_declarations():
    skill = Skill("orders", "Orders")
    ext = Skills(skill)
    shop = MCPServer("shop", extensions=[ext])

    other = MCPServer("other", extensions=[ext])

    @shop.tool(name="lookup")
    def public() -> str:
        return "public"

    @shop.resource("shop://policy")
    def policy() -> str:
        return "public"

    def lookup(value: str) -> str:
        return value

    with pytest.raises(ValueError, match="Conflicting"):
        skill.tool()(lookup)
    with pytest.raises(ValueError, match="Conflicting"):
        ext.resource("shop://policy", skills=[skill])(read_policy)

    assert not await other.list_tools()
    assert "shop://policy" not in [r.uri for r in await other.list_resources()]

    async with Client(shop, extensions=[SkillsV2ClientExtension()]) as client:
        result = await client.extension(SkillsV2ClientExtension).get_skill(
            "skill://orders/SKILL.md"
        )
        assert result.tools is None and result.resources is None
        assert [t.name for t in (await client.list_tools()).tools] == ["lookup"]
        assert "shop://policy" in [
            r.uri for r in (await client.list_resources()).resources
        ]
        assert (await client.call_tool("lookup", {})).content[0].text == "public"
        assert (await client.read_resource("shop://policy")).contents[
            0
        ].text == "public"


@pytest.mark.anyio
async def test_skill_output_schema_matches_list_for_each_protocol():
    from pydantic import RootModel

    class Numbers(RootModel[list[int]]):
        pass

    def numbers() -> Numbers:
        return Numbers([1, 2])

    shop = MCPServer(
        "shop", extensions=[Skills(Skill("stats", "Statistics", tools=[numbers]))]
    )
    for mode in ("legacy", "auto"):
        async with Client(shop, mode=mode) as flat:
            [listed] = (await flat.list_tools()).tools
        async with Client(
            shop, mode=mode, extensions=[SkillsV2ClientExtension()]
        ) as client:
            api = client.extension(SkillsV2ClientExtension)
            [tool] = (await api.get_skill("skill://stats/SKILL.md")).tools
            assert tool.output_schema == listed.output_schema
            assert tool.output_schema["type"] == (
                "object" if mode == "legacy" else "array"
            )
            result = await client.call_tool("numbers", {})
            assert not result.is_error
            validate_output(tool, result)


@pytest.mark.anyio
async def test_prebuilt_template_preserves_explicit_context():
    def delivery(order_id: str, ctx) -> str:
        return f"{ctx.mcp_server.name}: {order_id}"

    template = ServerTemplate.from_function(
        delivery, "shop://orders/{order_id}", context_kwarg="ctx"
    )
    skill = Skill("orders", "Orders", resources=[template])
    shop = MCPServer("Bookshop", extensions=[Skills(skill)])
    async with Client(shop, extensions=[SkillsV2ClientExtension()]) as client:
        result = await client.read_resource("shop://orders/123")
        assert result.contents[0].text == "Bookshop: 123"
