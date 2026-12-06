"""确定性规则版 LLM 提供者（docs/18 §18.6、docs/25 §25.4）。

`LLM_BACKEND=rule` 时启用：不联网、无随机性、同样输入永远得到同样输出，
用于演示与全部自动化测试；真实实现 `litellm_provider.LiteLLMProvider`
接入后与它同协议互换。
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any

from .protocols import LLMResult, LLMPurpose

_SPLIT = re.compile(r"[。；;\n]+")
_OWNER = re.compile(r"(李明|王芳|陈宇|赵敏|张三|李四)")
_DUE = re.compile(r"(本周[一二三四五六日天]|下周[一二三四五六日天]|\d{1,2}\s*月\s*\d{1,2}\s*日|\d+\s*天后)")
_KEYWORDS = ("告警", "预警", "通知", "接口", "设计", "迁移", "升级", "评审", "文档", "测试", "静默", "聚合")


def _stable_int(text: str, mod: int) -> int:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % mod


class RuleBasedProvider:
    """按目的分派的规则引擎，返回结构与真实模型一致的 JSON。"""

    name = "rule"
    model = "rule-based/v1"

    async def complete(
        self,
        *,
        purpose: LLMPurpose,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        timeout_s: float = 30.0,
        temperature: float = 0.2,
    ) -> LLMResult:
        started = time.perf_counter()
        prompt = "\n".join(m.get("content", "") for m in messages)
        handler = {
            "task_breakdown": self._task_breakdown,
            "meeting_minutes": self._meeting_minutes,
            "memory_extract": self._memory_extract,
            "dashboard_query": self._dashboard_query,
            "risk_narrative": self._risk_narrative,
        }[purpose]
        data = handler(prompt)
        text = json.dumps(data, ensure_ascii=False)
        latency = int((time.perf_counter() - started) * 1000)
        return LLMResult(
            text=text,
            data=data,
            model=self.model,
            tokens_in=len(prompt),
            tokens_out=len(text),
            latency_ms=latency,
            degraded=False,
        )

    # ---- 各目的实现 ----
    def _task_breakdown(self, prompt: str) -> dict[str, Any]:
        source = prompt.split("任务描述：")[-1] if "任务描述：" in prompt else prompt
        source = source.strip().splitlines()[0] if source.strip() else "未命名任务"
        clauses = [c.strip() for c in _SPLIT.split(source) if c.strip()] or [source]
        subtasks: list[dict[str, Any]] = []
        for index, clause in enumerate(clauses[:4], start=1):
            owner_match = _OWNER.search(clause)
            due_match = _DUE.search(clause)
            estimate = 1.0 + (index % 3) * 0.5
            subtasks.append(
                {
                    "title": clause if len(clause) <= 40 else clause[:38] + "…",
                    "description": f"由「{source[:30]}」拆解出的第 {index} 步，需产出可验收结果。",
                    "assignee_hint": owner_match.group(1) if owner_match else None,
                    "due_hint": due_match.group(1) if due_match else None,
                    "estimate_days": estimate,
                    "priority": "high" if index == 1 else ("medium" if index == 2 else "low"),
                    "sub_index": index,
                }
            )
        if not subtasks:
            subtasks.append(
                {
                    "title": source[:40],
                    "description": "整体任务，未识别到可拆分步骤。",
                    "assignee_hint": None,
                    "due_hint": None,
                    "estimate_days": 1.0,
                    "priority": "medium",
                    "sub_index": 1,
                }
            )
        keywords = [k for k in _KEYWORDS if k in source]
        return {
            "subtasks": subtasks,
            "risks": [] if len(subtasks) <= 2 else ["拆解步骤较多，建议确认依赖顺序"],
            "assumptions": [f"识别到的关键词：{'、'.join(keywords)}"] if keywords else [],
            "confidence": 0.72 if len(subtasks) <= 3 else 0.61,
        }

    def _meeting_minutes(self, prompt: str) -> dict[str, Any]:
        text = prompt.split("会议记录：")[-1] if "会议记录：" in prompt else prompt
        lines = [line.strip() for line in text.replace("；", "。").split("。") if line.strip()]
        action_items: list[dict[str, Any]] = []
        decisions: list[dict[str, Any]] = []
        for line in lines:
            owner = _OWNER.search(line)
            due = _DUE.search(line)
            if owner or due or any(k in line for k in ("完成", "负责", "补齐", "增加")):
                action_items.append(
                    {
                        "title": line[:60],
                        "owner_hint": owner.group(1) if owner else None,
                        "due_hint": due.group(1) if due else None,
                    }
                )
            elif any(k in line for k in ("决定", "确认", "统一", "采用")):
                decisions.append({"statement": line[:120]})
        return {
            "summary": lines[0][:120] if lines else "会议记录为空，无法生成纪要。",
            "action_items": action_items[:5],
            "decisions": decisions[:3],
            "confidence": 0.65 if lines else 0.2,
        }

    def _memory_extract(self, prompt: str) -> dict[str, Any]:
        text = prompt.split("待抽取文本：")[-1] if "待抽取文本：" in prompt else prompt
        sentences = [s.strip() for s in _SPLIT.split(text) if len(s.strip()) >= 8]
        memories = []
        for sentence in sentences[:5]:
            memory_type = "decision" if any(k in sentence for k in ("决定", "统一", "采用")) else "experience"
            memories.append(
                {
                    "memory_type": memory_type,
                    "content": sentence[:200],
                    "importance_hint": round(0.5 + 0.1 * (_stable_int(sentence, 4)), 3),
                }
            )
        return {"memories": memories, "confidence": 0.6 if memories else 0.2}

    def _dashboard_query(self, prompt: str) -> dict[str, Any]:
        question = prompt.split("问题：")[-1] if "问题：" in prompt else prompt
        question = question.strip().splitlines()[0] if question.strip() else ""
        if not question:
            return {
                "answer": "未提供问题，无法回答。",
                "insufficient": True,
                "missing": ["question"],
                "citations": [],
            }
        has_data = "项目" in prompt or "任务" in prompt or "风险" in prompt
        if not has_data:
            return {
                "answer": "数据不足：当前 Workspace 没有与该问题关联的项目、任务或风险数据。",
                "insufficient": True,
                "missing": ["project", "task", "risk"],
                "citations": [],
            }
        return {
            "answer": f"基于当前 Workspace 的项目与风险数据，就「{question[:40]}」的回答见下方要点。",
            "insufficient": False,
            "missing": [],
            "citations": [],
            "confidence": 0.7,
        }

    def _risk_narrative(self, prompt: str) -> dict[str, Any]:
        text = prompt.split("风险因子：")[-1] if "风险因子：" in prompt else prompt
        return {
            "text": f"风险说明：{text.strip()[:160]}",
            "suggestions": ["确认责任人排期", "复核依赖关系"],
            "confidence": 0.68,
        }
