"""Experimental Skills revision 2, on the public MCP 2.4 extension API."""

from collections.abc import Callable, Sequence
from typing import Any, TypeVar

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

_Fn = TypeVar("_Fn", bound=Callable[..., Any])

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
        self._bound = False

    def tool(self) -> Callable[[_Fn], _Fn]:
        """Add a function before Skills copies this skill's tool list."""

        def register(fn: _Fn) -> _Fn:
            if self._bound:
                raise RuntimeError(
                    "Use @skill.tool() before creating Skills. "
                    "After that, use @extension.tool(skills=[skill]) before creating MCPServer."
                )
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
        self.by_uri: dict[str, dict[str, Tool]] = {}
        self.definitions: dict[str, Tool] = {}
        self._uris: dict[Skill, str] = {}
        self._registered = False
        for source in sources:
            if isinstance(source, Skill):
                (uri,) = SkillCatalog(source.definition).skills
                self._uris[source] = uri
                self.by_uri[uri] = {}
                for item in source.tools:
                    self._register(item, [uri])

        # Leave the skills editable if any registration failed.
        for skill in self._uris:
            skill._bound = True

    def tool(self, *, skills: Sequence[Skill]) -> Callable[[_Fn], _Fn]:
        """Bind one function to one or more skills before constructing MCPServer."""
        if not skills:
            raise ValueError("Specify at least one skill or use @server.tool()")
        if any(skill not in self._uris for skill in skills):
            raise ValueError("Use the Skill instances passed to this extension")
        uris = [self._uris[skill] for skill in skills]
        if len(set(uris)) != len(uris):
            raise ValueError("Repeated skill in tool registration")

        def register(fn: _Fn) -> _Fn:
            if self._registered:
                raise RuntimeError(
                    "Register skill tools before constructing the server"
                )
            self._register(fn, uris)
            return fn

        return register

    def _register(self, item: Tool | Callable[..., Any], uris: Sequence[str]) -> None:
        if isinstance(item, Tool):
            tool = item
        elif callable(item):
            info = FunctionTool.from_function(item)
            existing = self.bindings.get(info.name)
            if existing is not None and existing.fn is not item:
                raise ValueError(f"Duplicate tool {info.name}")
            tool = Tool(
                name=info.name,
                description=info.description,
                input_schema=info.parameters,
                output_schema=info.output_schema,
            )
        else:
            raise TypeError("Skill tools must be callables or MCP Tool definitions")

        # Validate every target before changing the catalog or installing a handler.
        for uri in uris:
            if tool.name in self.by_uri[uri]:
                raise ValueError(f"Repeated tool in {uri}")
        if self.definitions.get(tool.name, tool) != tool:
            raise ValueError(f"Conflicting definitions for {tool.name}")
        if not isinstance(item, Tool) and tool.name not in self.bindings:
            self.bindings[tool.name] = ToolBinding(item)
        self.definitions[tool.name] = tool
        for uri in uris:
            self.by_uri[uri][tool.name] = tool

    def tools(self):
        return list(self.bindings.values())

    def settings(self):
        return {**super().settings(), "revision": REVISION}

    def middleware_layers(self):
        # MCPServer has already copied our bindings when it installs middleware.
        # on_extensions_registered runs later, when the server starts.
        self._registered = True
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
                    for t in tools.values()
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
