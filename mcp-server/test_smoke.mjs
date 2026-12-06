#!/usr/bin/env node
// test_smoke.mjs — 零依赖自检：假后端 + 真实 server.js stdio 全链路。
import { createServer } from 'node:http'
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { writeFileSync, readFileSync, rmSync } from 'node:fs'
import { randomUUID } from 'node:crypto'

const here = dirname(fileURLToPath(import.meta.url))
const serverPath = join(here, 'server.js')
const WORKSPACE_ID = 'ws-smoke'
const results = []
const seenRequests = []
const stderrLines = []
const assert = (condition, message) => { if (!condition) throw new Error(message) }

async function check(name, fn) {
  try {
    await fn()
    results.push({ name, ok: true })
    console.log(`✓ ${name}`)
  } catch (error) {
    results.push({ name, ok: false })
    console.log(`✗ ${name}\n    ${error?.message ?? error}`)
  }
}

const fakeBackend = createServer((req, res) => {
  const chunks = []
  req.on('data', (chunk) => chunks.push(chunk))
  req.on('end', () => {
    const rawBody = Buffer.concat(chunks).toString('utf8')
    seenRequests.push({ method: req.method, url: req.url, headers: req.headers, body: rawBody })
    const reply = (status, payload) => { res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(payload)) }
    if (req.method !== 'POST' || req.url !== '/api/v1/memories/search') return reply(404, { code: 10004, message: '资源不存在', request_id: 'smoke' })
    let body = {}
    try { body = JSON.parse(rawBody) } catch { body = {} }
    if (String(body.query ?? '').includes('触发错误')) return reply(422, { code: 70004, message: '检索参数非法', detail: { field: 'query' }, request_id: 'smoke' })
    const memory = { id: 'mem-smoke-1', content: '通知类需求优先走企业微信', memory_type: 'project', sources: [{ type: 'user_input', id: 'seed', label: '需求评审' }], created_at: '2026-12-06T10:00:00+08:00' }
    reply(200, { code: 0, message: 'success', request_id: 'smoke', data: { items: [{ memory, score: 0.87, matched_by: 'keyword' }], total: 1, degraded: false } })
  })
})

await new Promise((resolve, reject) => { fakeBackend.once('error', reject); fakeBackend.listen(0, '127.0.0.1', resolve) })
const env = { ...process.env, BEACONFIRE_API_BASE: `http://127.0.0.1:${fakeBackend.address().port}/api/v1`, BEACONFIRE_WORKSPACE_ID: WORKSPACE_ID }
const wire = (payload) => `${JSON.stringify({ jsonrpc: '2.0', ...payload })}\n`
const messages = [
  { id: 1, line: wire({ id: 1, method: 'initialize', params: { protocolVersion: '2024-11-05', capabilities: {}, clientInfo: { name: 'mcp-smoke', version: '0.0.0' } } }) },
  { id: null, line: wire({ method: 'notifications/initialized' }) },
  { id: 2, line: wire({ id: 2, method: 'tools/list', params: {} }) },
  { id: 3, line: wire({ id: 3, method: 'tools/call', params: { name: 'search_memory', arguments: { query: '通知', limit: 3 } } }) },
  { id: 4, line: wire({ id: 4, method: 'tools/call', params: { name: 'search_memory', arguments: { query: '触发错误', limit: 1 } } }) },
  { id: 5, line: wire({ id: 5, method: 'tools/call', params: { name: 'search_memory', arguments: { query: '', limit: 99 } } }) },
  { id: 6, line: wire({ id: 6, method: 'unknown/method', params: {} }) },
]

async function runOverPipes() {
  const child = spawn(process.execPath, [serverPath], { env, stdio: ['pipe', 'pipe', 'pipe'] })
  child.stdin.on('error', () => {})
  createInterface({ input: child.stderr }).on('line', (line) => stderrLines.push(line))
  const pending = new Map()
  createInterface({ input: child.stdout }).on('line', (line) => {
    let message
    try { message = JSON.parse(line) } catch { return }
    const waiter = pending.get(message?.id)
    if (!waiter) return
    pending.delete(message.id)
    waiter(message)
  })
  const responses = new Map()
  try {
    for (const { id, line } of messages) {
      if (id === null) { child.stdin.write(line); continue }
      responses.set(id, await new Promise((resolve, reject) => {
        const timer = setTimeout(() => { pending.delete(id); reject(new Error(`等待 id=${id} 响应超时（5000ms）`)) }, 5000)
        pending.set(id, (message) => { clearTimeout(timer); resolve(message) })
        child.stdin.write(line)
      }))
    }
    return responses
  } finally {
    child.stdin.end()
    await new Promise((resolve) => {
      const timer = setTimeout(() => { child.kill(); resolve() }, 1000)
      child.once('exit', () => { clearTimeout(timer); resolve() })
    })
  }
}

async function runOverFiles() {
  const tag = randomUUID()
  const paths = ['in', 'out', 'err'].map((ext) => join(here, `_smoke_${tag}.${ext}`))
  const [reqPath, outPath, errPath] = paths
  writeFileSync(reqPath, messages.map((message) => message.line).join(''))
  const isWindows = process.platform === 'win32'
  const q = isWindows ? '"' : "'"
  const command = `${q}${process.execPath}${q} ${q}${serverPath}${q} < ${q}${reqPath}${q} > ${q}${outPath}${q} 2> ${q}${errPath}${q}`
  try {
    await new Promise((resolve, reject) => {
      const child = isWindows
        ? spawn(process.env.ComSpec || 'cmd.exe', ['/d', '/s', '/c', `"${command}"`], { env, stdio: 'ignore', windowsVerbatimArguments: true })
        : spawn('/bin/sh', ['-c', command], { env, stdio: 'ignore' })
      child.on('error', reject)
      child.on('exit', resolve)
    })
    const responses = new Map()
    for (const line of readFileSync(outPath, 'utf8').split(/\r?\n/)) {
      try { const message = JSON.parse(line); if (message?.id !== undefined && message.id !== null) responses.set(message.id, message) } catch { continue }
    }
    for (const line of readFileSync(errPath, 'utf8').split(/\r?\n/)) if (line.trim() !== '') stderrLines.push(line)
    return responses
  } finally {
    for (const path of paths) rmSync(path, { force: true })
  }
}

async function runChecks(responses) {
  const init = responses.get(1)
  await check('initialize 返回协议版本、工具能力与服务标识', () => {
    assert(init.result?.protocolVersion === '2024-11-05', `protocolVersion 实际为 ${init.result?.protocolVersion}`)
    assert(init.result?.capabilities?.tools && typeof init.result.capabilities.tools === 'object', '缺少 capabilities.tools')
    assert(init.result?.serverInfo?.name === 'beaconfire-mcp-server', `serverInfo.name 实际为 ${init.result?.serverInfo?.name}`)
  })
  await check('tools/list 返回四个工具', () => {
    const names = (responses.get(2).result?.tools ?? []).map((tool) => tool.name).sort()
    const expected = ['get_project_context', 'list_open_risks', 'save_memory', 'search_memory']
    assert(JSON.stringify(names) === JSON.stringify(expected), `工具列表为 [${names.join(', ')}]`)
  })
  await check('search_memory 返回记忆条目并转发 Workspace 头', () => {
    const search = responses.get(3)
    assert(search.result?.isError !== true, `isError 为 true：${search.result?.content?.[0]?.text}`)
    assert((search.result?.content?.[0]?.text ?? '').includes('通知类需求优先走企业微信'), '结果文本缺少记忆内容')
    const backendCall = seenRequests.find((item) => item.url === '/api/v1/memories/search')
    assert(backendCall, '假后端未收到 /memories/search 请求')
    assert(backendCall.headers['x-workspace-id'] === WORKSPACE_ID, `X-Workspace-Id 实际为 ${backendCall.headers['x-workspace-id']}`)
    assert(JSON.parse(backendCall.body).top_k === 3, 'limit 未映射为 top_k=3')
  })
  await check('后端业务错误转为 isError 且文本含错误码', () => {
    const businessError = responses.get(4)
    assert(businessError.result?.isError === true, 'isError 不为 true')
    assert((businessError.result?.content?.[0]?.text ?? '').includes('70004'), '错误文本未包含业务错误码')
  })
  await check('tools/call 参数非法返回 -32602', () => {
    assert(responses.get(5).error?.code === -32602, `实际 error.code=${responses.get(5).error?.code}`)
  })
  await check('未知方法返回 -32601', () => {
    assert(responses.get(6).error?.code === -32601, `实际 error.code=${responses.get(6).error?.code}`)
  })
}

try {
  let responses
  try {
    responses = await runOverPipes()
  } catch (error) {
    if (error?.code !== 'EPERM') throw error
    console.error('[smoke] 当前环境禁止创建命名管道（spawn EPERM），改用文件重定向传输')
    responses = await runOverFiles()
  }
  await runChecks(responses)
} catch (error) {
  results.push({ name: '自检流程', ok: false })
  console.log(`✗ 自检流程异常：${error?.message ?? error}`)
} finally {
  await new Promise((resolve) => fakeBackend.close(resolve))
}

const failed = results.filter((result) => !result.ok).length
console.log(failed === 0 ? `MCP smoke: ${results.length}/${results.length} passed` : `MCP smoke: ${results.length - failed}/${results.length} passed（失败 ${failed} 条）`)
if (failed > 0) {
  if (stderrLines.length > 0) console.error(`--- MCP 服务 stderr ---\n${stderrLines.join('\n')}`)
  process.exit(1)
}
process.exit(0)
