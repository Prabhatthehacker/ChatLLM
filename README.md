# Chat LLM

Chat LLM is a Windows desktop assistant built with Electron, TypeScript, React, and Vite. It has a familiar chat-first interface, a persistent conversation sidebar, separate Chat and Dev modes, optional public-web search with source links, and workspace-aware coding tools that ask before file writes or shell commands. It uses a model provider and API key supplied by each user. Chat LLM does not train a foundation model.

Website and mobile-app creation, deployment, and browser automation are out of scope. This is a desktop client, not a hosted service or a complete copy of Claude Code or Manus.

## Requirements and run from source

Install Node.js 22 (npm is included). No Python runtime or Python packages are used by this desktop app.

```sh
npm ci
npm run dev
```

The Vite command serves the renderer; run the Electron shell during local development with `npm run start` after building. To build and check all TypeScript sources:

```sh
npm run typecheck
npm run build
```

For a portable x64 Windows executable (not an installer):

```powershell
npm ci
npm run dist:win
```

The executable is written to `release/ChatLLM.exe`. GitHub Actions runs the same build on `workflow_dispatch` and pushes to `main`, then uploads `ChatLLM.exe` as the `Chat-LLM-Windows` workflow artifact. It does not create an installer, MSI, setup wizard, or GitHub Release. Builds are intended for Windows; packaging was not verified on this non-Windows development host.

## Configure a model

Open **Settings** and enter an OpenAI-compatible API base URL, model identifier, and your own API key. Defaults are `https://api.openai.com/v1` and `gpt-4o-mini`; choose a model supported by your provider. API usage may incur provider charges. Prompts are sent to that provider.

The API key is stored separately from settings and encrypted with Electron `safeStorage`, which uses the operating system's credential protection (Windows DPAPI on Windows). It is decrypted in Electron's main process only; the renderer never receives it. If OS secure storage is unavailable, the app refuses to save the key. A blank key field preserves the existing key; remove it using OS credential storage management or replace it with another key. Do not put personal API keys in GitHub Actions: a packaged app must not contain build-time secrets.

Settings and conversation history live under Electron's per-user application-data directory. History is local plaintext JSON and is not encrypted. Use your provider's privacy and retention settings appropriate to your data.

## Using the app

- **Chat:** send messages to the configured model. Enter sends; Shift+Enter inserts a line break.
- **Web search:** enable the Web search control before sending. The app looks up public DuckDuckGo HTML results and supplies the model with result links; the answer shows available sources. Search extraction depends on the provider's public HTML and may return no results or become unavailable. This is not a full browser or general-purpose web-fetch tool.
- **Dev:** ask for coding help directly in the conversation. The assistant can list/read files in the selected workspace and propose/apply focused changes through workspace tools. Workspace file writes and shell commands require a native confirmation dialog. File creation defaults to the selected workspace. Only when you explicitly ask for a downloadable file or export to your computer may the assistant use the download tool; a native Save dialog opens (defaulting to Downloads), and canceling creates no file. If your destination intent is unclear, the assistant must ask before acting. Successful workspace writes and downloads are returned as artifact metadata. Artifact previews validate workspace containment or require a download created by the current process; previews are limited to text/code (up to 500 KB) and common raster images (up to 5 MB). SVG is treated as text, never rendered as an image. Commands run in the selected folder with the current user's operating-system permissions; they are not sandboxed, so review each command before approving it. The Project files panel is for choosing a workspace and read-only file preview, not for editing the assistant.
- **History:** Chat and Dev conversations are persisted locally and can be searched in the sidebar.

## Current scope and limitations

The app implements API-backed text chat, local settings and conversation persistence, DuckDuckGo source lookup, and workspace list/read/write/command actions with confirmation on writes and command execution, explicit save-dialog downloads, artifact tracking, and constrained artifact previews. Workspace paths are checked against the selected folder; use only trusted workspaces and commands. Commands have a two-minute timeout and captured output is limited.

The earlier Python source modules for Drawable image generation, MCP server support, and PowerPoint slide authoring remain in the repository as historical/reference material, but are **not wired into or bundled with the Electron app**. This desktop implementation does not claim those features. It also does not currently include streaming responses, file uploads, provider-specific advanced options, or encrypted conversation history. No Python/Tkinter source or dependency is part of the Electron runtime or Windows build workflow.

## Repository notes

- `electron/`: privileged main process and narrow context-isolated preload bridge.
- `src/`: React renderer and styles; it has no direct Node.js or credential access.
- `branding/`: original Chat LLM icon and wordmark assets.
- `plugins/`: earlier MCP extension notes; no MCP runtime is included in this Electron implementation.
