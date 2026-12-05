# 10 API 规范

对应 V1.3 原稿第 7 章「API 规范」。

## 10.1 统一前缀

```text
/api/v1
```

## 10.2 统一响应结构

```json
{
  "code": 0,
  "message": "success",
  "data": {},
  "request_id": "request-id"
}
```

## 10.3 统一错误结构

```json
{
  "code": 40001,
  "message": "Invalid request",
  "detail": {},
  "request_id": "request-id"
}
```

## 10.4 主要 API 分组

```text
/api/v1/auth
/api/v1/users
/api/v1/workspaces
/api/v1/projects
/api/v1/dashboard
/api/v1/tasks
/api/v1/risks
/api/v1/alerts
/api/v1/memories
/api/v1/meetings
/api/v1/agents
/api/v1/integrations
/api/v1/webhooks
```

## 10.5 统一约定

API 应统一分页、过滤、排序、错误码、请求追踪 ID 和权限校验约定。
