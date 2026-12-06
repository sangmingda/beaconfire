// tools.js — Beaconfire MCP 工具定义与执行器。零第三方依赖，所有数据经后端 HTTP 接口读写。
const DEFAULT_API_BASE = 'http://127.0.0.1:8000/api/v1'
const REQUEST_TIMEOUT_MS = 10_000
const MEMORY_TYPES = ['user', 'project', 'decision', 'experience', 'technical', 'task']
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export class InvalidParamsError extends Error {}

export class ToolError extends Error {
  constructor(message, detail, code) {
    super(message)
    this.detail = detail
    this.code = code
  }
}

export const TOOL_DEFINITIONS = [
  {
    name: 'search_memory',
    description: '检索当前 Workspace 的长期记忆，返回内容、类型、来源与相似度。回答项目历史决策、约定或经验问题前先调用。',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', minLength: 1, maxLength: 500, description: '检索词或自然语言问题，1—500 字' },
        limit: { type: 'integer', minimum: 1, maximum: 20, default: 5, description: '返回条数，默认 5' },
      },
      required: ['query'],
      additionalProperties: false,
    },
  },
  {
    name: 'save_memory',
    description: '把一条值得长期保留的事实、决策或经验写入当前 Workspace。仅当用户明确要求记录或结论已确认时调用，不要保存临时状态。',
    inputSchema: {
      type: 'object',
      properties: {
        content: { type: 'string', minLength: 1, maxLength: 4000, description: '记忆正文，1—4000 字，需自包含可独立理解' },
        memory_type: { type: 'string', enum: MEMORY_TYPES, description: 'user 偏好 / project 项目事实 / decision 决策 / experience 经验 / technical 技术 / task 任务' },
      },
      required: ['content', 'memory_type'],
      additionalProperties: false,
    },
  },
  {
    name: 'get_project_context',
    description: '读取项目上下文：传 project_id 返回项目详情，不传返回当前 Workspace 的前 20 个项目。',
    inputSchema: {
      type: 'object',
      properties: {
        project_id: { type: 'string', format: 'uuid', description: '项目 UUID；省略时返回项目列表' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'list_open_risks',
    description: '列出当前 Workspace 未关闭的风险，返回分数、等级与关联对象。回答「现在有什么风险」前调用。',
    inputSchema: {
      type: 'object',
      properties: {
        limit: { type: 'integer', minimum: 1, maximum: 50, default: 10, description: '返回条数，默认 10' },
      },
      additionalProperties: false,
    },
  },
]

let workspaceWarningLogged = false

const apiBase = () => (process.env.BEACONFIRE_API_BASE || DEFAULT_API_BASE).replace(/\/+$/, '')

function workspaceHeaders() {
  const workspaceId = (process.env.BEACONFIRE_WORKSPACE_ID || '').trim()
  if (workspaceId) return { 'X-Workspace-Id': workspaceId }
  if (!workspaceWarningLogged) {
    workspaceWarningLogged = true
    console.error('[mcp-server] 未设置 BEACONFIRE_WORKSPACE_ID，Workspace 将由后端依据身份推导')
  }
  return {}
}

async function request(method, path, body) {
  const url = `${apiBase()}${path}`
  const headers = { accept: 'application/json', ...workspaceHeaders() }
  if (body !== undefined) headers['content-type'] = 'application/json'
  let response
  try {
    response = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS) })
  } catch (error) {
    if (error?.name === 'TimeoutError') throw new ToolError(`后端请求超时（${REQUEST_TIMEOUT_MS / 1000} 秒）`, `${method} ${url}`)
    throw new ToolError('无法连接后端服务', `${method} ${url}：${error?.message ?? error}`)
  }
  const raw = await response.text()
  let envelope
  try {
    envelope = raw.length > 0 ? JSON.parse(raw) : null
  } catch {
    throw new ToolError('后端返回了非 JSON 响应', `${method} ${url} → HTTP ${response.status}`)
  }
  if (!envelope || typeof envelope !== 'object' || Array.isArray(envelope)) {
    throw new ToolError('后端响应不是统一包络 {code,message,data}', `${method} ${url} → HTTP ${response.status}`)
  }
  if (envelope.code !== 0) {
    throw new ToolError(envelope.message || '后端返回业务错误', `${method} ${url} → HTTP ${response.status}`, envelope.code)
  }
  if (!response.ok) {
    throw new ToolError(`后端返回 HTTP ${response.status}，但包络 code 为 0`, `${method} ${url}`)
  }
  return envelope.data
}

function readString(args, key, min, max) {
  const value = args[key]
  if (typeof value !== 'string') throw new InvalidParamsError(`参数 ${key} 必须是字符串`)
  const trimmed = value.trim()
  const length = [...trimmed].length
  if (length < min || length > max) throw new InvalidParamsError(`参数 ${key} 长度必须在 ${min}—${max} 字之间，当前 ${length} 字`)
  return trimmed
}

function readInteger(args, key, fallback, min, max) {
  const value = args[key]
  if (value === undefined) return fallback
  if (!Number.isInteger(value) || value < min || value > max) throw new InvalidParamsError(`参数 ${key} 必须是 ${min}—${max} 的整数`)
  return value
}

function rejectUnknown(args, allowed) {
  for (const key of Object.keys(args)) {
    if (!allowed.includes(key)) throw new InvalidParamsError(`存在未定义参数：${key}`)
  }
}

const ok = (payload) => ({ content: [{ type: 'text', text: JSON.stringify(payload, null, 2) }], isError: false })

function failure(error) {
  const lines = [`后端调用失败：${error.message}`]
  if (error.code !== undefined) lines.push(`业务错误码：${error.code}`)
  if (error.detail) lines.push(`请求：${error.detail}`)
  return { content: [{ type: 'text', text: lines.join('\n') }], isError: true }
}

async function searchMemory(args) {
  rejectUnknown(args, ['query', 'limit'])
  const query = readString(args, 'query', 1, 500)
  const limit = readInteger(args, 'limit', 5, 1, 20)
  const data = await request('POST', '/memories/search', { query, top_k: limit })
  if (!Array.isArray(data?.items)) throw new ToolError('后端检索响应缺少 items 数组', 'POST /memories/search')
  const items = data.items.map((hit) => {
    const memory = hit?.memory ?? hit ?? {}
    return { id: memory.id, content: memory.content, memory_type: memory.memory_type, score: hit?.score, matched_by: hit?.matched_by, sources: memory.sources ?? [], created_at: memory.created_at }
  })
  const degraded = data.degraded === true
  return ok({ query, total: Number.isInteger(data.total) ? data.total : items.length, degraded, items, ...(degraded ? { notice: '后端标记 degraded=true，检索结果可能不完整' } : {}) })
}

async function saveMemory(args) {
  rejectUnknown(args, ['content', 'memory_type'])
  const content = readString(args, 'content', 1, 4000)
  const memoryType = args.memory_type
  if (!MEMORY_TYPES.includes(memoryType)) throw new InvalidParamsError(`参数 memory_type 必须为 ${MEMORY_TYPES.join(' / ')} 之一`)
  const data = await request('POST', '/memories', { content, memory_type: memoryType, source: { type: 'user_input', id: 'mcp-server', label: 'MCP save_memory' } })
  if (!data?.id) throw new ToolError('后端未返回记忆 id，无法确认写入结果', 'POST /memories')
  return ok({ saved: true, memory: data })
}

async function getProjectContext(args) {
  rejectUnknown(args, ['project_id'])
  if (args.project_id !== undefined) {
    const projectId = readString(args, 'project_id', 1, 64)
    if (!UUID_PATTERN.test(projectId)) throw new InvalidParamsError('参数 project_id 必须是 UUID')
    const project = await request('GET', `/projects/${projectId}`)
    if (!project?.id) throw new ToolError('后端未返回项目对象', `GET /projects/${projectId}`)
    return ok({ project })
  }
  const page = await request('GET', '/projects?page=1&page_size=20')
  if (!Array.isArray(page?.items)) throw new ToolError('后端项目列表缺少 items 数组', 'GET /projects')
  return ok({ total: page.total, page: page.page, page_size: page.page_size, projects: page.items })
}

async function listOpenRisks(args) {
  rejectUnknown(args, ['limit'])
  const limit = readInteger(args, 'limit', 10, 1, 50)
  const page = await request('GET', `/risks?only_open=true&page=1&page_size=${limit}`)
  if (!Array.isArray(page?.items)) throw new ToolError('后端风险列表缺少 items 数组', 'GET /risks')
  return ok({ total: page.total, only_open: true, limit, risks: page.items })
}

const HANDLERS = { search_memory: searchMemory, save_memory: saveMemory, get_project_context: getProjectContext, list_open_risks: listOpenRisks }

export async function callTool(name, args) {
  if (!Object.prototype.hasOwnProperty.call(HANDLERS, name)) throw new InvalidParamsError(`未知工具：${name}`)
  try {
    return await HANDLERS[name](args ?? {})
  } catch (error) {
    if (error instanceof InvalidParamsError) throw error
    if (error instanceof ToolError) return failure(error)
    return failure(new ToolError('工具执行出现未预期异常', error?.message ?? String(error)))
  }
}
