# Beaconfire MCP Server
把 Beaconfire 的记忆与项目能力暴露给编码助手；零依赖，Node.js ≥ 18.17。

## 工具
- `search_memory`：检索长期记忆 → `POST /api/v1/memories/search`
- `save_memory`：写入一条记忆 → `POST /api/v1/memories`
- `get_project_context`：项目详情或列表 → `GET /api/v1/projects[/{id}]`
- `list_open_risks`：未关闭风险 → `GET /api/v1/risks?only_open=true`

## 环境变量
- `BEACONFIRE_API_BASE`：后端地址，默认 `http://127.0.0.1:8000/api/v1`
- `BEACONFIRE_WORKSPACE_ID`：作为 `X-Workspace-Id` 转发；缺省由后端按身份推导

## Claude Code
项目根目录 `.mcp.json`：
```json
{
  "mcpServers": {
    "beaconfire": {
      "type": "stdio",
      "command": "node",
      "args": ["D:/dsh/mcp-server/server.js"],
      "env": { "BEACONFIRE_WORKSPACE_ID": "<workspace-id>" }
    }
  }
}
```

## Codex
`~/.codex/config.toml`：
```toml
[mcp_servers.beaconfire]
command = "node"
args = ["D:/dsh/mcp-server/server.js"]
env = { BEACONFIRE_WORKSPACE_ID = "<workspace-id>" }
```

## 自检
`cd mcp-server && node test_smoke.mjs`，期望输出 `MCP smoke: 6/6 passed`。
