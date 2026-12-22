"""A prototype for extending MCP Skills (SEP-2640) with tool and resource discovery."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from inspect import signature
from typing import Any, TypeVar
from weakref import WeakSet

from mcp import Client, Method
from mcp.extensions.skills.catalog import SkillCatalog, SkillSource
from mcp.extensions.skills.client import SkillsClient, SkillsClientExtension
from mcp.extensions.skills.server import SkillDefinition
from mcp.extensions.skills.server import Skills as BaseSkills
from mcp.extensions.skills.types import GetSkillRequestParams
from mcp.extensions.skills.types import GetSkillResult as BaseResult
from mcp.server import MCPServer as BaseServer
from mcp.server.extension import ResourceBinding, ToolBinding
from mcp.server.mcpserver.resources import FunctionResource
from mcp.server.mcpserver.resources import Resource as ServerResource
from mcp.server.mcpserver.resources import ResourceTemplate as ServerTemplate
from mcp.server.mcpserver.server import _needs_result_wrapper, _wrap_output_schema
from mcp.server.mcpserver.tools import Tool as FunctionTool
from mcp.shared.exceptions import MCPError
from mcp.shared.uri_template import UriTemplate
from mcp_types import Resource, ResourceTemplate, Tool

_Fn = TypeVar("_Fn", bound=Callable[..., Any])

ID = BaseSkills.identifier
REVISION = "2"


def supports_v2(capabilities):
    extensions = capabilities.extensions if capabilities else None
    return (extensions or {}).get(ID, {}).get("revision") == REVISION


class GetSkillResult(BaseResult):
    """Result of `skills/get`."""

    tools: list[Tool] | None = None
    resources: list[Resource] | None = None
    resource_templates: list[ResourceTemplate] | None = None


GET = Method("skills/get", GetSkillRequestParams, GetSkillResult)


@dataclass(frozen=True)
class _Member:
    definition: Tool | Resource | ResourceTemplate
    binding: ToolBinding | ResourceBinding | ServerTemplate | None = None
    handler: object | None = None

    @property
    def key(self) -> tuple[str, str]:
        if isinstance(self.definition, Tool):
            return "tools", self.definition.name
        if isinstance(self.definition, ResourceTemplate):
            return "resourceTemplates", self.definition.uri_template
        return "resources", self.definition.uri


def _tool(item: Tool | Callable[..., Any]) -> _Member:
    if isinstance(item, Tool):
        return _Member(item)
    if not callable(item):
        raise TypeError("Skill tools must be callables or MCP Tool definitions")
    info = FunctionTool.from_function(item)
    definition = Tool(
        name=info.name,
        description=info.description,
        input_schema=info.parameters,
        output_schema=info.output_schema,
    )
    return _Member(definition, ToolBinding(item), item)


_Resource = Resource | ServerResource | ResourceTemplate | ServerTemplate


def _resource(item: _Resource, handler: object | None = None) -> _Member:
    if isinstance(item, (Resource, ResourceTemplate)):
        return _Member(item)
    if isinstance(item, ServerTemplate):
        template = ResourceTemplate(
            uri_template=item.uri_template,
            name=item.name,
            title=item.title,
            description=item.description,
            mime_type=item.mime_type,
            icons=item.icons,
            annotations=item.annotations,
            _meta=item.meta,
        )
        return _Member(template, item, handler if handler is not None else item)
    if not isinstance(item, ServerResource):
        raise TypeError(
            "Skill resources must be SDK resources or MCP Resource definitions"
        )
    definition = Resource(
        uri=item.uri,
        name=item.name or "",
        title=item.title,
        description=item.description,
        mime_type=item.mime_type,
        icons=item.icons,
        annotations=item.annotations,
        _meta=item.meta,
    )
    return _Member(
        definition, ResourceBinding(item), handler if handler is not None else item
    )


def _reader(uri: str, fn: Callable[..., Any]) -> _Member:
    parsed = UriTemplate.parse(uri)
    if parsed.variable_names:
        template = ServerTemplate.from_function(fn, uri)
        if set(template.parameters["properties"]) != set(parsed.variable_names):
            raise ValueError("Mismatch between URI parameters and function parameters")
        return _resource(template, fn)
    if signature(fn).parameters:
        raise ValueError(
            "Use a concrete resource URI and a function with no parameters"
        )
    return _resource(FunctionResource.from_function(fn, uri), fn)


class Skill:
    """A skill written in Python, to pass to `Skills`.

    Args:
        name: Up to 64 lowercase letters, digits and hyphens.
        description: What the skill does and when to use it.
        instructions: The Markdown body of `SKILL.md`. Indentation common to every line is removed.
        tools: Functions or MCP tool definitions.
        resources: SDK resources, templates or their MCP definitions.
    """

    def __init__(
        self,
        name: str,
        description: str,
        instructions: str = "",
        *,
        tools: Sequence[Tool | Callable[..., Any]] = (),
        resources: Sequence[_Resource] = (),
    ):
        self.definition = SkillDefinition(
            name=name, description=description, instructions=instructions
        )
        self._members = [_tool(item) for item in tools]
        self._members.extend(_resource(item) for item in resources)
        self._extensions: WeakSet[Skills] = WeakSet()

    def _add(self, member: _Member) -> None:
        extensions = list(self._extensions)
        for extension in extensions:
            extension._validate(member, [self])
        for extension in extensions:
            extension._add(member, [self])
        self._members.append(member)

    def tool(self) -> Callable[[_Fn], _Fn]:
        """Decorator to register a tool."""

        def register(fn: _Fn) -> _Fn:
            self._add(_tool(fn))
            return fn

        return register

    def resource(self, uri: str) -> Callable[[_Fn], _Fn]:
        """Decorator to register a resource."""

        def register(fn: _Fn) -> _Fn:
            self._add(_reader(uri, fn))
            return fn

        return register


_LIST_FIELDS = {
    "tools/list": ("tools", "name"),
    "resources/list": ("resources", "uri"),
    "resources/templates/list": ("resourceTemplates", "uriTemplate"),
}


class Skills(BaseSkills):
    """The Skills extension: serve `skills/list`, `skills/get`, and directory reads.

    Pass the directories, `SkillDefinition` or `Skill` objects to serve.
    """

    def __init__(self, *sources: Skill | SkillSource):
        catalog = SkillCatalog(
            *(s.definition if isinstance(s, Skill) else s for s in sources)
        )
        super().__init__(catalog)
        self._files = set(catalog.resources)
        self._servers: WeakSet[MCPServer] = WeakSet()
        self._members: dict[tuple[str, str], _Member] = {}
        self._uris: dict[Skill, str] = {}
        self._by_uri: dict[str, dict[tuple[str, str], _Member]] = {}
        for source in sources:
            if isinstance(source, Skill):
                (uri,) = SkillCatalog(source.definition).skills
                self._uris[source] = uri
                self._by_uri[uri] = {}
                for member in source._members:
                    self._register(member, [source])
        for skill in self._uris:
            skill._extensions.add(self)

    def _targets(self, skills: Sequence[Skill]) -> tuple[Skill, ...]:
        if not skills:
            raise ValueError("Specify at least one skill")
        if any(skill not in self._uris for skill in skills):
            raise ValueError("Use the Skill instances passed to this extension")
        if len(set(skills)) != len(skills):
            raise ValueError("Repeated skill in registration")
        return tuple(skills)

    def tool(self, *, skills: Sequence[Skill]) -> Callable[[_Fn], _Fn]:
        """Decorator to register a tool."""
        targets = self._targets(skills)

        def register(fn: _Fn) -> _Fn:
            self._register(_tool(fn), targets)
            return fn

        return register

    def resource(self, uri: str, *, skills: Sequence[Skill]) -> Callable[[_Fn], _Fn]:
        """Decorator to register a resource."""
        targets = self._targets(skills)

        def register(fn: _Fn) -> _Fn:
            self._register(_reader(uri, fn), targets)
            return fn

        return register

    def _validate(self, member: _Member, skills: Sequence[Skill]) -> None:
        kind, key = member.key
        if kind == "resources" and key in self._files:
            raise ValueError(f"Conflicting skill file {key}")
        for skill in skills:
            if member.key in self._by_uri[self._uris[skill]]:
                raise ValueError(f"Repeated {kind} entry {key}")
        previous = self._members.get(member.key)
        if previous is None or previous.binding is None:
            for server in self._servers:
                server._check_registration(member)
        if previous is None:
            return
        if (
            previous.handler is not None
            and member.handler is not None
            and previous.handler is not member.handler
        ):
            raise ValueError(f"Duplicate handler for {key}")
        if previous.definition != member.definition:
            raise ValueError(f"Conflicting definitions for {key}")

    def _register(self, member: _Member, skills: Sequence[Skill]) -> None:
        self._validate(member, skills)
        self._add(member, skills)

    def _add(self, member: _Member, skills: Sequence[Skill]) -> None:
        previous = self._members.get(member.key)
        if previous is None or previous.binding is None:
            for server in self._servers:
                if isinstance(member.binding, ToolBinding):
                    server.add_tool(member.binding.fn)
                elif isinstance(member.binding, ResourceBinding):
                    server.add_resource(member.binding.resource)
                elif isinstance(member.binding, ServerTemplate):
                    server._register_template(member.binding, member.handler)
            self._members[member.key] = member
        for skill in skills:
            self._by_uri[self._uris[skill]][member.key] = member

    def tools(self):
        return [
            m.binding
            for m in self._members.values()
            if isinstance(m.binding, ToolBinding)
        ]

    def resources(self):
        bindings = list(super().resources())
        bindings.extend(
            m.binding
            for m in self._members.values()
            if isinstance(m.binding, ResourceBinding)
        )
        return bindings

    def settings(self):
        return {**super().settings(), "revision": REVISION}

    def middleware_layers(self):
        return [self.disclose]

    async def disclose(self, ctx, call_next):
        enabled = supports_v2(ctx.session.client_capabilities)
        if ctx.method.startswith("skills/") and not enabled:
            raise MCPError(code=-32601, message="Skills revision 2 required")
        result = await call_next(ctx)
        if enabled and ctx.method in _LIST_FIELDS:
            kind, key = _LIST_FIELDS[ctx.method]
            result[kind] = [
                item for item in result[kind] if (kind, item[key]) not in self._members
            ]
        if ctx.method == "skills/get":
            members = self._by_uri.get(result["skill"]["uri"], {})
            for (kind, _), member in members.items():
                definition = member.definition.model_dump(
                    mode="json", by_alias=True, exclude_none=True
                )
                schema = definition.get("outputSchema")
                if kind == "tools" and _needs_result_wrapper(
                    schema, ctx.protocol_version
                ):
                    definition["outputSchema"] = _wrap_output_schema(schema)
                result.setdefault(kind, []).append(definition)
        return result


class MCPServer(BaseServer):
    def __init__(self, *args, extensions=None, **kwargs):
        extensions = tuple(extensions or ())
        super().__init__(*args, extensions=extensions, **kwargs)
        for extension in extensions:
            if isinstance(extension, Skills):
                for member in extension._members.values():
                    self._check_registration(member)
                    if isinstance(member.binding, ServerTemplate):
                        self._register_template(member.binding, member.handler)
                extension._servers.add(self)

    def _check_registration(self, member: _Member) -> None:
        _, key = member.key
        if isinstance(member.binding, ToolBinding):
            tool = self._tool_manager.get_tool(key)
            if tool is not None and tool.fn is not member.binding.fn:
                raise ValueError(f"Conflicting tool handler for {key}")
        elif isinstance(member.binding, ResourceBinding):
            for resource in self._resource_manager.list_resources():
                if resource.uri == key and resource is not member.binding.resource:
                    raise ValueError(f"Conflicting resource handler for {key}")
        elif isinstance(member.binding, ServerTemplate) and any(
            t.uri_template == key for t in self._resource_manager.list_templates()
        ):
            raise ValueError(f"Conflicting resource template for {key}")

    def _register_template(self, template: ServerTemplate, handler: object) -> None:
        if callable(handler):
            self.resource(template.uri_template)(handler)
        else:
            # MCP 2.4.0's resource decorator can't forward an explicit context_kwarg.
            self._resource_manager._templates[template.uri_template] = template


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
    if result.is_error or tool.output_schema is None:
        return
    from jsonschema import Draft202012Validator
    from referencing import Registry

    validator = Draft202012Validator(tool.output_schema, registry=Registry())
    if not validator.is_valid(result.structured_content):
        raise ValueError(f"Invalid structured output from {tool.name}")
