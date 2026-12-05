# 12 GPU 与模型资源规划

对应 V1.3 原稿第 9 章「GPU 与模型资源规划」。

## 12.1 目标环境基线

- NVIDIA RTX 4090 24GB
- RAM 32GB
- 本地模型优先，复杂任务可使用云端模型

## 12.2 模型调用链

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
- 长文档解析放入后台 Worker。
- 模型调用配置超时、重试和并发限制。
- 高负载任务通过 Redis 队列调度。
- 复杂任务按策略使用云端模型。
- Compose 中的 GPU 配置需以宿主机 NVIDIA Container Toolkit 实际可用为前提。

## 12.4 任务调度建议

| 任务类型 | 执行方式 | 说明 |
|---|---|---|
| 长文档解析（Docling） | 后台 Worker | 解析结果存入 MinIO 与记忆引擎 |
| Embedding、Reranker | 控制并发的后台任务 | 与模型推理共享 GPU，需限制并发 |
| 对话与简单推理 | Ollama 本地模型 | 常驻单个模型 |
| 复杂推理与拆解 | 云端模型（按需） | 由 LiteLLM 路由 |

以上调度方式为整理时补充的落地建议，原稿未规定具体并发数和超时阈值，需结合 RTX 4090 24GB 与 32GB RAM 实测确定。
