# Extending Chat LLM with MCP

Chat LLM loads configured Model Context Protocol servers from its Settings dialog. Add a server as JSON, and set `enabled` to `true` only after reviewing its command and permissions. Chat LLM asks before starting an enabled server and before each tool call. The process runs locally with the current Windows user's access.

Keep credentials out of this file. An MCP server's `env` values may use `${ENVIRONMENT_VARIABLE}` references; define the variable in the environment before launching Chat LLM. The app does not install servers for you. Review server source and package provenance before enabling one.

The `plugins/` directory itself is not a Python plugin loader. Extensions use the MCP protocol instead of running arbitrary Python files from this folder.
