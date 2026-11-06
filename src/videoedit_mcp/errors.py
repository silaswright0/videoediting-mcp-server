from mcp.server.mcpserver.exceptions import ToolError


class MediaError(ToolError):
    """A media failure the caller can correct.

    Subclasses the MCP tool error so the message reaches the client instead of
    being treated as an unexpected crash.
    """
