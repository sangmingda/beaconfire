/**
 * 进程内短期复用：同一渲染轮次/短时间窗口内避免重复打后端。
 * 仅用于服务端读取（不落 localStorage，不缓存写操作）。
 */
type Entry = { at: number; value: Promise<unknown> };

const TTL_MS = 30_000;
const store = new Map<string, Entry>();

const SCOPE = (process.env.NEXT_PUBLIC_WORKSPACE_ID ?? 'default').trim() || 'default';

export function cached<T>(key: string, loader: () => Promise<T>, ttlMs = TTL_MS): Promise<T> {
  const fullKey = `${SCOPE}::${key}`;
  const now = Date.now();
  const hit = store.get(fullKey);
  if (hit && now - hit.at < ttlMs) return hit.value as Promise<T>;
  const value = loader().catch((error: unknown) => {
    store.delete(fullKey);
    throw error;
  });
  store.set(fullKey, { at: now, value });
  return value;
}

export function invalidate(prefix?: string): void {
  if (!prefix) {
    store.clear();
    return;
  }
  const fullPrefix = `${SCOPE}::${prefix}`;
  for (const key of store.keys()) {
    if (key.startsWith(fullPrefix)) store.delete(key);
  }
}
