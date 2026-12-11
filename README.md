# n8n-lint-mcp: check n8n workflows from your AI assistant

**n8n-lint-mcp is an MCP server that lets Claude, Cursor and other AI assistants check an exported n8n workflow for broken connections, unauthenticated webhooks and hard-coded secrets.**

```bash
pip install git+https://github.com/NHTanvir/n8n-lint-mcp
claude mcp add n8n-lint -- n8n-lint-mcp
```

Then ask: *"Check ./workflow.json for problems before I publish it."*

No dependencies, no API key, Python 3.10 or later. Works with Claude Code, Claude Desktop, Cursor and any other MCP client that runs stdio servers.

## Tools

| Tool | What it does |
|---|---|
| `describe_workflow` | Describe a workflow: its nodes, triggers and connections. |
| `lint_workflow` | Find mistakes: loose nodes, broken links, open webhooks and exposed secrets. |
| `list_credentials` | List the saved credentials that a workflow uses. |

## Other MCP clients

```json
{ "mcpServers": { "n8n-lint": { "command": "n8n-lint-mcp" } } }
```

## FAQ

### Does it change anything?

No. It reads the exported JSON file and never connects to n8n. Secrets it finds are reported by location, never by value.

### What are its limits?

Secrets are spotted by parameter name, so review each finding. This project is not affiliated with n8n.

## Develop

```bash
python -m unittest discover -s tests
```

MIT licensed. Early release (0.1.0): bug reports are welcome.

