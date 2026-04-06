# DigitalOcean Droplets MCP Setup

This config uses DigitalOcean's hosted remote MCP endpoint for Droplets.

## 1) Create a DigitalOcean API token

- In DigitalOcean, go to `API` and create a personal access token.
- Give it only the scopes you need for droplet operations.

## 2) Copy MCP config

Copy `mcp.digitalocean.example.json` into your MCP client's config location (often `mcp.json`) and replace the placeholder token.

```json
{
  "mcpServers": {
    "droplets": {
      "url": "https://droplets.mcp.digitalocean.com/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_DIGITALOCEAN_API_TOKEN"
      }
    }
  }
}
```

## 3) Add to your client

- Claude Code / Claude Desktop: add as a **Remote MCP custom connector**.
- Cursor / VS Code / Windsurf: add this server in their MCP settings.

## 4) Validate quickly

Try a read-only prompt first:

- `list my droplets`
- `get droplet details for <id>`

Then test a safe action:

- `reboot droplet <id>`

## Endpoint

- Droplets MCP URL: `https://droplets.mcp.digitalocean.com/mcp`

## Notes

- Keep token out of git.
- If supported by your client, use env var substitution instead of hardcoding token.
