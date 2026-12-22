"""Experimental Skills revision 2, on the public MCP 2.4 extension API."""

from collections.abc import Callable, Sequence
from typing import Any

from mcp import Client, Method
from mcp.extensions.skills.catalog import SkillCatalog, SkillSource
from mcp.extensions.skills.client import SkillsClient, SkillsClientExtension
from mcp.extensions.skills.server import SkillDefinition
from mcp.extensions.skills.server import Skills as BaseSkills
from mcp.extensions.skills.types import GetSkillRequestParams
from mcp.extensions.skills.types import GetSkillResult as BaseResult
from mcp.server.extension import ToolBinding
from mcp.server.mcpserver.tools import Tool as FunctionTool
from mcp.shared.exceptions import MCPError
from mcp_types import Tool

ID = BaseSkills.identifier
REVISION = "2"


def supports_v2(capabilities):
    extensions = capabilities.extensions if capabilities else None
    return (extensions or {}).get(ID, {}).get("revision") == REVISION


class GetSkillResult(BaseResult):
    tools: list[Tool] | None = None


GET = Method("skills/get", GetSkillRequestParams, GetSkillResult)


class Skill:
    """Declare functions or existing MCP tool definitions before constructing Skills."""

    def __init__(
        self,
        name: str,
        description: str,
        instructions: str = "",
        *,
        tools: Sequence[Tool | Callable[..., Any]] = (),
    ):
        self.definition = SkillDefinition(
            name=name, description=description, instructions=instructions
        )
        self.tools = list(tools)

    def tool(self):
        def register(fn):
            self.tools.append(fn)
            return fn

        return register


class Skills(BaseSkills):
    """Infer tool membership from each skill and register shared functions once."""

    def __init__(self, *sources: Skill | SkillSource):
        catalog = SkillCatalog(
            *(s.definition if isinstance(s, Skill) else s for s in sources)
        )
        super().__init__(catalog)
        self.bindings: dict[str, ToolBinding] = {}
        self.by_uri: dict[str, list[Tool]] = {}
        self.definitions: dict[str, Tool] = {}
        for source in sources:
            if not isinstance(source, Skill):
                continue
            (uri,) = SkillCatalog(source.definition).skills
            members: dict[str, Tool] = {}
            for item in source.tools:
                tool = item if isinstance(item, Tool) else self._bind(item)
                if tool.name in members:
                    raise ValueError(f"Repeated tool in {uri}")
                if self.definitions.setdefault(tool.name, tool) != tool:
                    raise ValueError(f"Conflicting definitions for {tool.name}")
                members[tool.name] = tool
            self.by_uri[uri] = list(members.values())

    def _bind(self, fn: Callable[..., Any]) -> Tool:
        if not callable(fn):
            raise TypeError("Skill tools must be callables or MCP Tool definitions")
        info = FunctionTool.from_function(fn)
        existing = self.bindings.get(info.name)
        if existing is not None:
            if existing.fn is not fn:
                raise ValueError(f"Duplicate tool {info.name}")
            return self.definitions[info.name]
        self.bindings[info.name] = ToolBinding(fn)
        return Tool(
            name=info.name,
            description=info.description,
            input_schema=info.parameters,
            output_schema=info.output_schema,
        )

    def tools(self):
        return list(self.bindings.values())

    def settings(self):
        return {**super().settings(), "revision": REVISION}

    def middleware_layers(self):
        return [self.disclose]

    async def disclose(self, ctx, call_next):
        enabled = supports_v2(ctx.session.client_capabilities)
        if ctx.method.startswith("skills/") and not enabled:
            raise MCPError(code=-32601, message="Skills revision 2 required")
        result = await call_next(ctx)
        if enabled and ctx.method == "tools/list":
            result["tools"] = [
                t for t in result["tools"] if t["name"] not in self.definitions
            ]
        if ctx.method == "skills/get":
            tools = self.by_uri.get(result["skill"]["uri"])
            if tools:
                result["tools"] = [
                    t.model_dump(mode="json", by_alias=True, exclude_none=True)
                    for t in tools
                ]
        return result


class SkillsV2Client(SkillsClient):
    def __init__(self, client: Client):
        super().__init__(client)
        self.client = client

    def require_v2(self):
        if not supports_v2(self.client.server_capabilities):
            raise ValueError("Skills revision 2 required")

    async def list_skills(self, *, cursor=None, meta=None):
        self.require_v2()
        return await super().list_skills(cursor=cursor, meta=meta)

    async def get_skill(self, uri, *, meta=None):
        self.require_v2()
        result = await self.client.request(
            GET, GetSkillRequestParams(uri=uri, _meta=meta)
        )
        if result.skill.uri != uri:
            raise ValueError("Mismatched skill URI")
        return result


class SkillsV2ClientExtension(SkillsClientExtension):
    def settings(self):
        return {"revision": REVISION}

    def bind(self, client):
        return SkillsV2Client(client)


def validate_output(tool, result):
    """Check scoped results using only the schema in the retrieved skill."""
    if result.is_error or tool.output_schema is None:
        return
    from jsonschema import Draft202012Validator
    from referencing import Registry

    validator = Draft202012Validator(tool.output_schema, registry=Registry())
    if not validator.is_valid(result.structured_content):
        raise ValueError(f"Invalid structured output from {tool.name}")
