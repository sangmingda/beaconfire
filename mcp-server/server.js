#!/usr/bin/env node
// server.js — Beaconfire MCP Server。stdio 传输，JSON-RPC 2.0；日志只写 stderr，stdout 只输出协议消息。
import { createRequire } from 'node:module'
import { TOOL_DEFINITIONS, callTool, InvalidParamsError } from './tools.js'

const require = createRequire(import.meta.url)
const pkg = require('./package.json')
const SERVER_NAME = 'beaconfire-mcp-server'
const PROTOCOL_VERSION = '2024-11-05'
const HEADER_PREFIX = 'content-length:'

class MethodNotFoundError extends Error {
  constructor(method) {
    super(`未知方法：${method}`)
    this.name = 'MethodNotFoundError'
  }
}

function log(...parts) {
  console.error('[mcp-server]', ...parts)
}

function send(message) {
  process.stdout.write(`${JSON.stringify(message)}\n`)
}

function errorResponse(id, code, message) {
  return { jsonrpc: '2.0', id: id ?? null, error: { code, message } }
}

function parseToolCall(params) {
  if (!params || typeof params !== 'object' || Array.isArray(params)) {
    throw new InvalidParamsError('tools/call 的 params 必须是对象')
  }
  if (typeof params.name !== 'string' || params.name.trim() === '') {
    throw new InvalidParamsError('tools/call 缺少工具名 name')
  }
  const args = params.arguments
  if (args !== undefined && (args === null || typeof args !== 'object' || Array.isArray(args))) {
    throw new InvalidParamsError('tools/call 的 arguments 必须是对象')
  }
  return { name: params.name.trim(), args: args ?? {} }
}

async function invoke(method, params) {
  switch (method) {
    case 'initialize':
      return {
        protocolVersion: PROTOCOL_VERSION,
        capabilities: { tools: {} },
        serverInfo: { name: SERVER_NAME, version: pkg.version },
      }
    case 'notifications/initialized':
      return {}
    case 'ping':
      return {}
    case 'tools/list':
      return { tools: TOOL_DEFINITIONS }
    case 'tools/call': {
      const { name, args } = parseToolCall(params)
      return callTool(name, args)
    }
    default:
      throw new MethodNotFoundError(method)
  }
}

async function dispatch(message) {
  if (!message || typeof message !== 'object' || Array.isArray(message)) {
    return errorResponse(null, -32600, '无效请求：消息必须是 JSON-RPC 2.0 对象')
  }
  const hasId = Object.prototype.hasOwnProperty.call(message, 'id')
  if (message.jsonrpc !== '2.0') {
    return hasId ? errorResponse(message.id, -32600, '无效请求：jsonrpc 必须为 "2.0"') : undefined
  }
  if (typeof message.method !== 'string') {
    return hasId ? errorResponse(message.id, -32600, '无效请求：method 必须是字符串') : undefined
  }
  try {
    const result = await invoke(message.method, message.params)
    return hasId ? { jsonrpc: '2.0', id: message.id, result } : undefined
  } catch (error) {
    if (error instanceof InvalidParamsError) {
      return hasId ? errorResponse(message.id, -32602, error.message) : undefined
    }
    if (error instanceof MethodNotFoundError) {
      return hasId ? errorResponse(message.id, -32601, error.message) : undefined
    }
    log('处理请求失败：', error?.stack ?? error)
    return hasId ? errorResponse(message.id, -32603, '服务内部错误') : undefined
  }
}

class FrameReader {
  constructor(onMessage, onError) {
    this.buffer = Buffer.alloc(0)
    this.bodyLength = null
    this.onMessage = onMessage
    this.onError = onError
  }

  push(chunk) {
    this.buffer = this.buffer.length === 0 ? chunk : Buffer.concat([this.buffer, chunk])
    this.drain()
  }

  looksLikeHeader() {
    if (this.buffer.length === 0) return false
    const head = this.buffer.subarray(0, HEADER_PREFIX.length).toString('latin1').toLowerCase()
    return HEADER_PREFIX.startsWith(head)
  }

  findHeaderEnd() {
    const crlf = this.buffer.indexOf('\r\n\r\n')
    const lf = this.buffer.indexOf('\n\n')
    if (crlf === -1 && lf === -1) return null
    if (crlf !== -1 && (lf === -1 || crlf < lf)) return { index: crlf, separatorLength: 4 }
    return { index: lf, separatorLength: 2 }
  }

  drain() {
    for (;;) {
      if (this.bodyLength !== null) {
        if (this.buffer.length < this.bodyLength) return
        const body = this.buffer.subarray(0, this.bodyLength)
        this.buffer = this.buffer.subarray(this.bodyLength)
        this.bodyLength = null
        this.onMessage(body.toString('utf8'))
        continue
      }
      if (this.looksLikeHeader()) {
        const end = this.findHeaderEnd()
        if (!end) return
        const headerText = this.buffer.subarray(0, end.index).toString('latin1')
        this.buffer = this.buffer.subarray(end.index + end.separatorLength)
        const match = /content-length:\s*(\d+)/i.exec(headerText)
        if (!match) {
          this.onError('Content-Length 头缺失或非法')
          continue
        }
        this.bodyLength = Number(match[1])
        continue
      }
      const newline = this.buffer.indexOf(0x0a)
      if (newline === -1) return
      const line = this.buffer.subarray(0, newline).toString('utf8').trim()
      this.buffer = this.buffer.subarray(newline + 1)
      if (line !== '') this.onMessage(line)
    }
  }
}

let chain = Promise.resolve()

async function handleRaw(raw) {
  let parsed
  try {
    parsed = JSON.parse(raw)
  } catch {
    send(errorResponse(null, -32700, '解析错误：消息不是合法 JSON'))
    return
  }
  if (Array.isArray(parsed)) {
    if (parsed.length === 0) {
      send(errorResponse(null, -32600, '无效请求：批量请求不能为空'))
      return
    }
    const responses = (await Promise.all(parsed.map(dispatch))).filter(Boolean)
    if (responses.length > 0) send(responses)
    return
  }
  const response = await dispatch(parsed)
  if (response) send(response)
}

function onMessage(raw) {
  chain = chain
    .then(() => handleRaw(raw))
    .catch((error) => log('未捕获异常：', error?.stack ?? error))
}

const reader = new FrameReader(onMessage, (reason) => send(errorResponse(null, -32700, reason)))

process.stdin.on('data', (chunk) => reader.push(chunk))
process.stdin.on('error', (error) => log('stdin 读取失败：', error?.message ?? error))
process.stdin.on('end', () => log('stdin 已关闭'))
process.stdout.on('error', (error) => {
  log('stdout 写入失败：', error?.message ?? error)
  process.exit(0)
})
process.on('unhandledRejection', (error) => log('未处理的异步异常：', error?.stack ?? error))

log(`已启动 ${SERVER_NAME} v${pkg.version}（stdio，协议 ${PROTOCOL_VERSION}），后端 ${process.env.BEACONFIRE_API_BASE || 'http://127.0.0.1:8000/api/v1'}`)
