# 12 GPU 与模型资源规划

## 12.1 运行环境

- GPU：NVIDIA RTX 4090 24GB
- RAM：32GB
- 模型策略：本地模型优先，云端模型作为补充

## 12.2 模型服务

Ollama 负责本地模型运行。

LiteLLM 负责统一模型调用接口：

```text
FastAPI / LangGraph
       |
       v
    LiteLLM
       |
       +---- Ollama Local Model
       |
       +---- Cloud LLM
```

## 12.3 资源约束

- 不默认同时常驻多个大型模型。
- Docling、Embedding、Reranker 和模型推理需要控制并发。
- 长文档解析使用后台 Worker。
- 模型服务设置超时和资源限制。
- 高负载任务进入 Redis 队列。
- 复杂任务按需使用云端模型。

## 12.4 任务调度建议

| 任务类型 | 执行方式 | 说明 |
|---|---|---|
| 长文档解析（Docling） | 后台 Worker | 解析结果存入 MinIO 与记忆引擎 |
| Embedding、Reranker | 控制并发的后台任务 | 与模型推理共享 GPU，需限制并发 |
| 对话与简单推理 | Ollama 本地模型 | 常驻单个模型 |
| 复杂推理与拆解 | 云端模型（按需） | 由 LiteLLM 路由 |

以上调度方式为落地建议，具体并发数和超时阈值需结合 RTX 4090 24GB 与 32GB RAM 实测确定。
