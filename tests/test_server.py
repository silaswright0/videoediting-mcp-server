import asyncio

import pytest

from mcp.server.mcpserver.exceptions import ToolError

from videoedit_mcp.server import mcp


def test_core_tools_are_registered():
    tools = asyncio.run(mcp.list_tools())
    names = {tool.name for tool in tools}
    expected = {
        "health",
        "probe_media",
        "analyze_timeline",
        "detect_silence",
        "detect_scenes",
        "analyze_motion",
        "detect_onsets",
        "suggest_thumbnail",
        "make_proxy",
        "render_edl",
        "remove_silence",
        "trim",
        "clip_section",
        "change_speed",
        "concat_media",
        "fade_video",
        "extract_audio",
        "extract_frame",
        "normalize_loudness",
        "burn_captions",
    }
    assert expected <= names


def test_health_reports_ffmpeg():
    result = asyncio.run(mcp.call_tool("health", {}))
    assert result.is_error is False
    payload = result.structured_content
    assert payload["ok"] is True
    assert "ffmpeg" in payload["ffmpeg"].lower()
    assert payload["output_dir"]


def test_missing_file_reaches_the_client():
    with pytest.raises(ToolError, match="File not found"):
        asyncio.run(mcp.call_tool("probe_media", {"path": "Z:/no/such/clip.mp4"}))
