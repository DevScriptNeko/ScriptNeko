"""One explicit MCP catalog routing reads and guarded workspace commands."""
from copy import deepcopy

from .mcp_workspace import MCPWorkspaceError


class McpTools:
    def __init__(self, reads, *command_catalogs):
        self.catalogs = (reads, *command_catalogs)
        names = [spec['name'] for spec in self.tools]
        if len(set(names)) != len(names):
            raise ValueError('MCP tool names must be unique')
        self.routes = {spec['name']: catalog for catalog in self.catalogs for spec in catalog.tools}

    @property
    def tools(self):
        return tuple(deepcopy(spec) for catalog in self.catalogs for spec in catalog.tools)

    def invoke(self, name, arguments, principal, *, deadline=None):
        catalog = self.routes.get(name)
        if catalog is None:
            raise MCPWorkspaceError('invalid')
        if catalog is self.catalogs[0]:
            return catalog.invoke(name, arguments, principal)
        return catalog.invoke(name, arguments, principal, deadline=deadline)
