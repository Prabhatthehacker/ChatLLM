# Chat LLM

Chat LLM is a Windows desktop assistant with Chat and Dev modes, built-in public-web research, editable PowerPoint creation, configurable MCP servers, and Drawable image generation. It uses a pretrained general-purpose model through an OpenAI-compatible API, then combines that model with tools to search public webpages, work with local project files, and create slide decks. It is a conversational assistant, not a next-word autocomplete interface. Like other generative language models, the underlying model produces text token by token; that is how the model works, not the product's task or interaction style. Chat LLM does not pre-train a foundation model.

## Included capabilities

- **Chat:** general assistant with tools for public web search, extracting readable text from public webpages, and making editable PowerPoint decks from a structured outline.
- **Dev:** workspace file listing, reading, writing, and terminal commands. File writes and terminal commands require an approval dialog. File paths are restricted to the selected workspace.
- **MCP extensions:** configurable MCP stdio servers. The user must enable each server and approve every launch and tool call. Server credentials can be read from environment variables rather than saved in settings.
- **Draw:** the supplied Drawable program is retained under `drawable/` and opens from the Chat LLM desktop window.
- **Windows build:** the GitHub Actions workflow builds `ChatLLM.exe` and uploads it to the workflow run's **Artifacts** area. It does not publish a Release.

Website and mobile-app creation or deployment are intentionally excluded. The assistant's instructions tell the model not to perform those tasks. It can still discuss general topics or research information about them. There is no browser automation or built-in cloud publishing service in this version.

## Configure the model

On first use, the app asks for your model-provider API key and saves it in the current Windows user's Credential Manager. You can also update it in **Settings**. The key is not stored in the source tree or `settings.json`. The API base URL, model name, MCP server definitions, and workspace folder are saved under `~/.chat-llm/settings.json`. Setting `OPENAI_API_KEY` in the process environment overrides the saved key.

Do not add a personal model API key as a GitHub Actions secret for this desktop build. Build secrets exist only on the GitHub runner; putting one into the executable would let anyone who receives that executable recover and use the key. The executable needs each user to provide their own key, then keeps it in that user's Windows credential vault.

The default model is `gpt-6.2-astra`, which supports Chat Completions and function calling according to the [model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-astra). Select any model supported by the API provider you configure. API usage may incur charges from that provider. Prompts and any file content included in a request are sent to that provider.

## Run from source

Use Python 3.10 or newer with Tkinter installed:

```powershell
python -m pip install -r requirements.txt
python chat_llm.py
```

For Drawable, install a compatible PyTorch wheel separately. Its first image generation may download model weights and needs internet access and several gigabytes of disk space. The included Drawable source and its license are in `drawable/`.

## Create a presentation

Ask Chat LLM to create a presentation and provide the topic, audience, slide count, and style. The agent creates an editable `.pptx` in the selected workspace after you approve the file creation. The current generator lays out a title slide and content slides with headings and bullet text. It does not yet create custom illustrations, citations, charts, or complex layouts automatically.

## Configure an MCP server

Open **Settings** and enter a JSON object in the MCP servers box. Servers stay inactive unless `enabled` is `true`. Each server launch prompts for confirmation. Each tool call also prompts before execution.

Example filesystem server:

```json
{
  "filesystem": {
    "command": "npx",
    "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:\\Users\\you\\Projects"],
    "enabled": false
  }
}
```

Example GitHub MCP server, with its token supplied through the environment instead of settings:

```json
{
  "github": {
    "command": "npx",
    "args": ["-y", "@modelcontextprotocol/server-github"],
    "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": "${GITHUB_PERSONAL_ACCESS_TOKEN}"},
    "enabled": false
  }
}
```

Set `GITHUB_PERSONAL_ACCESS_TOKEN` in the environment before launching Chat LLM. Give the token only the repository permissions needed for your task. Review every MCP server and each proposed tool call. MCP servers run as local processes under your Windows user account, so their own actions are subject to their software and permissions.

## Build the Windows executable on GitHub

1. Push the project to a GitHub repository.
2. Open **Actions → Build Chat LLM (Windows)** and run the workflow, or push to `main`.
3. Download `Chat-LLM-Windows-Installer` from the workflow run's **Artifacts** area. The standalone `Chat-LLM-Windows` executable is also available there.

Run `ChatLLM-Setup.exe` and approve the Windows administrator prompt. The installer places Chat LLM in `C:\Program Files\Chat LLM`, adds a Start Menu shortcut, and offers an optional desktop shortcut. Windows **Installed apps** can uninstall it later. The installer contains a single-file app with Python, packages, and app code bundled; users do not need to install Python separately. The first run still needs internet access and the user's own model API key. Drawable may separately download image-model weights on first use.

## APK question

An APK can technically be built when Android source code, the Android SDK, Gradle, and required signing configuration are available. Chat LLM is a Python/Tkinter Windows desktop program, not an Android project, and this repository does not produce APKs.

## Limits

The desktop app is an early-stage source project, not a complete copy of Claude Code or Manus. Chat and Dev need a compatible model API. Web research uses public DuckDuckGo results with a Bing fallback and public webpage text extraction; it is not a full browser. File writes and shell commands are confirmed, but the terminal is not sandboxed. No Releases, websites, mobile apps, or cloud deployments are created by this workflow.
