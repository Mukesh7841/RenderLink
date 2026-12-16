# RenderLink MCP server — short design (approved 2026-12-17)

**Intent:** Mukesh can tell Claude Code "render this .blend" and Claude drives his running RenderLink app: import, preview, start, watch progress, get the MP4.

**Goals:** tools for status, import_blend, preview frames, start/stop/resume render, speed test, progress/wait, redo frames. Whatever Claude does shows live in the app window.
**Non-goals:** community mode (later, separate project). Claude never allows/removes devices.
**Constraints:** ships inside the auto-updating app; no new pip dependencies; works on Mac (main role).

**Approaches considered**
- A. MCP server bundled in the app, talks to the running engine's local HTTP API. **Picked** (Mukesh: "App ke andar").
- B. No server; Claude uses curl against the API. Rejected: Claude would need app internals every time.

**Decisions (builder's calls)**
- Hand-written stdio JSON-RPC MCP server (`renderlink/mcp_server.py`), no `mcp` SDK, so no new dependencies.
- Started as `python launch.py mcp`; in mcp mode launch.py does not apply staged updates (the engine does that).
- If the engine is not running, the server starts it in the background.
- Settings page shows the `claude mcp add` command with a Copy button.
