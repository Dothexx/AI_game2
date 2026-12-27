"""极简 LLM 客户端：读取 ``.env``，同时支持 Anthropic Messages 与 OpenAI 兼容协议。

默认服务商由 ``LLM_PROVIDER`` 决定（``deepseek`` / ``anthropic`` / ``openai``），
显式传入 ``model=`` 时按模型名前缀路由——``claude-*`` 仍走 Anthropic，
``deepseek-*`` 走 DeepSeek，``gpt-*`` 等走 OpenAI 兼容端点。这样旧的离线编译脚本
（它们会显式要 ``claude-opus-5-5``）不会被默认服务商的切换打断。

只依赖标准库。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

ENV_PATH = os.environ.get("AI_GAME_ENV", r"D:\AI_game\.env")


def load_env(path: str = ENV_PATH) -> dict:
    env = {}
    if not os.path.exists(path):
        return env
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env[key.strip()] = value.strip()
    return env


class LlmError(RuntimeError):
    pass


# 每个服务商只描述差异：环境变量名、协议风格、默认端点、默认模型
PROVIDERS: dict[str, dict] = {
    "anthropic": dict(base="CLAUDE_BASE_URL", key="CLAUDE_API_KEY", model="CLAUDE_MODEL",
                      deep="CLAUDE_MODEL_DEEP", path="/v1/messages", style="anthropic",
                      default_base="https://somaapi.com", default_model="claude-sonnet-5-5"),
    "deepseek": dict(base="DEEPSEEK_BASE_URL", key="DEEPSEEK_API_KEY", model="DEEPSEEK_MODEL",
                     deep="DEEPSEEK_MODEL_DEEP", path="/chat/completions", style="openai",
                     default_base="https://api.deepseek.com", default_model="deepseek-flash"),
    "openai": dict(base="OPENAI_BASE_URL", key="OPENAI_API_KEY", model="OPENAI_MODEL",
                   deep="OPENAI_MODEL_DEEP", path="/chat/completions", style="openai",
                   default_base="", default_model=""),
    # 火山方舟：与 Seedream 同一个账号 key，豆包/GLM/Kimi/Qwen 都在这条端点上
    "ark": dict(base="ARK_BASE_URL", key="ARK_API_KEY", model="ARK_MODEL",
                deep="ARK_MODEL_DEEP", path="/chat/completions", style="openai",
                default_base="https://ark.cn-beijing.volces.com/api/v3", default_model=""),
    # 千问（DashScope compatible-mode）
    "qwen": dict(base="QWEN_BASE_URL", key="QWEN_API_KEY", model="QWEN_MODEL",
                 deep="QWEN_MODEL_DEEP", path="/chat/completions", style="openai",
                 default_base="https://dashscope.aliyuncs.com/compatible-mode/v1",
                 default_model="qwen-plus"),
}

# 只有 claude 需要按前缀改协议：它只能用 Anthropic Messages 协议，且旧的离线工具
# （opus_plan*、bind_moves 等）会显式传 ``claude-*``。其余模型一律走客户端配置的服务商——
# 同一名字（如 deepseek-*、qwen-*）在直连 API、火山方舟、千问兼容端点上都存在，
# 靠名字猜端点只会猜错。
MODEL_PREFIX = (("claude", "anthropic"),)


def provider_for_model(model: str | None, default: str) -> str:
    name = (model or "").strip().lower()
    for prefix, provider in MODEL_PREFIX:
        if name.startswith(prefix):
            return provider
    return default


class Client:
    def __init__(self, env: dict | None = None, timeout: int = 180, provider: str | None = None):
        self.env = env if env is not None else load_env()
        self.provider = (provider or self.env.get("LLM_PROVIDER") or self._guess_provider()).strip().lower()
        if self.provider not in PROVIDERS:
            raise LlmError(f"未知的 LLM_PROVIDER：{self.provider}")
        plan = self._plan(None)
        # 保留 base/key/model 三个旧属性，方便调用方自检
        self.base, self.key, self.model = plan["base"], plan["key"], plan["model"]
        self.model_deep = (self.env.get(PROVIDERS[self.provider]["deep"]) or self.model).strip()
        # deepseek-flash 是推理模型：不禁用思考时，输出预算会被 reasoning 吃掉，
        # 小 max_tokens 的调用会只返回 reasoning_content、正文为空。默认关闭思考。
        self.thinking = (self.env.get("DEEPSEEK_THINKING") or "disabled").strip().lower()
        self.timeout = timeout
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        if not self.key:
            raise LlmError(f"没有读到 {PROVIDERS[self.provider]['key']}")

    def _guess_provider(self) -> str:
        """没写 LLM_PROVIDER 时按已配置的密钥推断，DeepSeek 优先。"""
        for name in ("deepseek", "anthropic", "openai"):
            if (self.env.get(PROVIDERS[name]["key"]) or "").strip():
                return name
        return "anthropic"

    def _plan(self, model: str | None) -> dict:
        name = provider_for_model(model, self.provider)
        spec = PROVIDERS[name]
        return dict(
            provider=name, style=spec["style"], path=spec["path"],
            base=(self.env.get(spec["base"]) or spec["default_base"]).rstrip("/"),
            key=(self.env.get(spec["key"]) or "").strip(),
            model=(model or self.env.get(spec["model"]) or spec["default_model"]).strip(),
        )

    # ---------- 请求构造 ----------

    def _build(self, plan: dict, system: str, user: str, max_tokens: int,
               thinking: dict | None, temperature: float | None, stream: bool) -> tuple[dict, dict]:
        if plan["style"] == "anthropic":
            body: dict = {"model": plan["model"], "max_tokens": max_tokens, "system": system,
                          "messages": [{"role": "user", "content": user}]}
            if thinking is not None:
                body["thinking"] = thinking
            if temperature is not None:
                body["temperature"] = temperature
            if stream:
                body["stream"] = True
            headers = {"content-type": "application/json", "anthropic-version": "2023-06-01",
                       "x-api-key": plan["key"], "authorization": "Bearer " + plan["key"]}
            return body, headers
        # OpenAI 兼容（DeepSeek / 方舟 / 千问）：system 放进 messages，鉴权只有 Bearer
        body = {"model": plan["model"], "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system or "只输出 JSON。"},
                             {"role": "user", "content": user}]}
        body.update(self._thinking_fields(plan, thinking))
        if temperature is not None:
            body["temperature"] = temperature
        if stream:
            body["stream"] = True
        headers = {"content-type": "application/json", "authorization": "Bearer " + plan["key"]}
        return body, headers

    def _thinking_fields(self, plan: dict, thinking: dict | None) -> dict:
        """按服务商下发「关思考」的字段。各家字段名不同，且严格端点会因未知字段 400。

        实测（同一句推断任务）：关掉思考后输出 token 从 ~1400 降到 ~40，延迟从 27s 降到 1.4s。
        """
        enabled = bool(thinking and thinking.get("type") == "enabled")
        state = "enabled" if enabled else self.thinking
        if plan["provider"] in ("deepseek", "ark"):
            return {"thinking": {"type": state}}
        # 千问只在 qwen* 模型上认这个字段；同一端点上的 glm 会因它 400
        if plan["provider"] == "qwen" and plan["model"].lower().startswith("qwen"):
            return {"enable_thinking": state != "disabled"}
        return {}

    def _url(self, plan: dict) -> str:
        return plan["base"] + plan["path"]

    # ---------- 响应解析 ----------

    @staticmethod
    def _extract(plan: dict, data: dict) -> tuple[str, int, int]:
        usage = data.get("usage", {}) or {}
        if plan["style"] == "anthropic":
            text = "".join(block.get("text", "") for block in data.get("content", [])
                           if block.get("type") == "text")
            return text, usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        choices = data.get("choices") or [{}]
        message = choices[0].get("message") or {}
        text = message.get("content") or ""
        if not text.strip() and message.get("reasoning_content"):
            # 思考型模型偶尔只吐 reasoning，正文为空；当失败处理，让上层走兜底而不是拿到空串
            raise LlmError("模型只返回了 reasoning_content，没有可用的正文")
        return text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)

    def _request(self, plan: dict, payload: dict, headers: dict,
                 retries: int, timeout: int | None) -> dict:
        if not plan["key"]:
            raise LlmError(f"没有读到 {PROVIDERS[plan['provider']]['key']}")
        raw = json.dumps(payload).encode("utf-8")
        last = None
        # retries=0 也至少尝试一次：共享库不能让调用方传 0 就一次都不打
        for attempt in range(max(1, retries)):
            request = urllib.request.Request(self._url(plan), data=raw, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:300]
                last = LlmError(f"HTTP {exc.code}: {detail}")
                if exc.code in (429, 500, 502, 503, 529):
                    time.sleep(2 + attempt * 3)
                    continue
                raise last from exc
            except Exception as exc:  # 网络抖动
                last = LlmError(f"{type(exc).__name__}: {exc}")
                time.sleep(2 + attempt * 3)
        raise last or LlmError("未知错误")

    # ---------- 对外接口 ----------

    def complete(self, system: str, user: str, model: str | None = None,
                 max_tokens: int = 4096, retries: int = 3, timeout: int | None = None,
                 thinking: dict | None = None, temperature: float | None = None) -> str:
        plan = self._plan(model)
        payload, headers = self._build(plan, system, user, max_tokens, thinking, temperature, stream=False)
        data = self._request(plan, payload, headers, retries, timeout)
        text, prompt_tokens, completion_tokens = self._extract(plan, data)
        self.calls += 1
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        return text

    def stream(self, system: str, user: str, model: str | None = None,
               max_tokens: int = 8000, timeout: int | None = None,
               temperature: float | None = None) -> str:
        """流式读取文本增量。部分代理只在 stream 下返回正文，非流式会吞掉。"""
        plan = self._plan(model)
        payload, headers = self._build(plan, system, user, max_tokens, None, temperature, stream=True)
        request = urllib.request.Request(self._url(plan), data=json.dumps(payload).encode("utf-8"),
                                         headers=headers, method="POST")
        chunks: list[str] = []
        with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                event_text = line[5:].strip()
                if event_text == "[DONE]":
                    break
                try:
                    event = json.loads(event_text)
                except json.JSONDecodeError:
                    continue
                if plan["style"] == "anthropic":
                    if event.get("type") == "content_block_delta":
                        delta = event.get("delta", {})
                        if delta.get("type") == "text_delta":
                            chunks.append(delta.get("text", ""))
                    elif event.get("type") == "message_delta":
                        self.completion_tokens += (event.get("usage", {}) or {}).get("output_tokens", 0)
                else:
                    # OpenAI 兼容：reasoning_content 丢弃，只取正文
                    for choice in event.get("choices") or []:
                        content = (choice.get("delta") or {}).get("content")
                        if content:
                            chunks.append(content)
                    usage = event.get("usage") or {}
                    if usage:
                        # DeepSeek 在流末尾带 usage；累加而不是覆盖
                        self.prompt_tokens += usage.get("prompt_tokens", 0)
                        self.completion_tokens += usage.get("completion_tokens", 0)
        self.calls += 1
        return "".join(chunks)

    def json(self, system: str, user: str, model: str | None = None,
             max_tokens: int = 4096) -> dict:
        """把回复当 JSON 解析；模型偶尔裹 ``` 围栏或加前言，这里剥掉。"""
        text = self.complete(system, user, model=model, max_tokens=max_tokens).strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < 0:
            raise LlmError(f"回复不是 JSON：{text[:200]}")
        return json.loads(text[start:end + 1])
