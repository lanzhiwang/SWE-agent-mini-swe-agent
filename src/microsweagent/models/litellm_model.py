"""基于 LiteLLM 的通用模型封装.

LiteLLM 为不同模型服务提供统一的 completion 接口. 本模块在它之上增加了
配置对象、失败重试、费用统计、调用次数统计和全局预算检查, 使上层 Agent
可以用一致的方式调用不同模型.
"""

import logging  # 记录重试前的警告信息.
from dataclasses import dataclass, field  # 定义模型配置和独立的字典默认值.
from typing import Any  # 标注模型参数字典中的任意值.

import litellm  # 统一调用不同模型服务的库.
from tenacity import (
    before_sleep_log,  # 重试前把异常和等待信息写入日志.
    retry,  # 为模型请求添加自动重试装饰器.
    retry_if_not_exception_type,  # 排除不应该重试的异常类型.
    stop_after_attempt,  # 限制最大尝试次数.
    wait_exponential,  # 使用指数退避等待.
)

from microsweagent.models import GLOBAL_MODEL_STATS  # 共享全局费用和调用次数统计器.

# 使用独立 logger 名称, 便于用户通过 logging 配置只查看模型调用相关日志.
logger = logging.getLogger("litellm_model")


@dataclass
class LitellmModelConfig:
    """LiteLLM 模型的最小配置."""

    # LiteLLM 识别的模型名称, 例如 "anthropic/claude-..." 或其他 provider 模型名.
    model_name: str

    # 传给 litellm.completion() 的额外参数.
    # 示例: {"temperature": 0.2, "max_tokens": 4096, "api_key": "..."}.
    # default_factory 避免多个配置对象共享同一个可变字典.
    model_kwargs: dict[str, Any] = field(default_factory=dict)


class LitellmModel:
    """封装一次模型调用所需的配置、重试和统计逻辑."""

    def __init__(self, **kwargs):
        """创建模型对象并初始化本地统计值.

        Args:
            **kwargs: 传给 LitellmModelConfig 的配置, 例如:
                model_name="claude-...", model_kwargs={"temperature": 0}.
        """
        # 将关键字配置转换为 dataclass, 集中保存模型名称和额外参数.
        self.config = LitellmModelConfig(**kwargs)

        # 当前模型对象累计费用; 每次 query() 成功后增加本次 completion 的费用.
        self.cost = 0.0

        # 当前模型对象成功调用模型的次数, 不包含失败重试的中间尝试.
        self.n_calls = 0

    # 自动重试临时性模型请求失败:
    #   stop_after_attempt(10) - 最多尝试 10 次;
    #   wait_exponential(...) - 失败后指数等待, 至少 4 秒, 最多 60 秒;
    #   before_sleep_log(...) - 等待前记录 warning, 方便排查服务或网络问题;
    #   retry_if_not_exception_type(...) - 除列出的永久性/不适合重试的异常外,
    #       其他异常允许重试.
    # 把重试配置放在底层 _query(), 可以让每次真实 API 请求统一遵循同一策略,
    # 而 query() 只负责成功响应后的费用和计数处理.
    @retry(
        stop=stop_after_attempt(10),
        wait=wait_exponential(multiplier=1, min=4, max=60),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        retry=retry_if_not_exception_type(
            (
                # 参数不支持时, 继续重试通常不会改变结果.
                litellm.exceptions.UnsupportedParamsError,
                # 模型或路由不存在, 重试没有意义.
                litellm.exceptions.NotFoundError,
                # 权限不足不是暂时网络错误.
                litellm.exceptions.PermissionDeniedError,
                # 上下文窗口超限需要减少输入, 而不是重复发送同一请求.
                litellm.exceptions.ContextWindowExceededError,
                # 当前代码将 APIError 视为不重试类型, 避免不明确的 API 错误反复请求.
                litellm.exceptions.APIError,
                # 认证失败需要修复密钥, 重复请求不会解决问题.
                litellm.exceptions.AuthenticationError,
            )
        ),
    )
    def _query(self, messages: list[dict[str, str]], **kwargs):
        """执行一次 LiteLLM 请求; 重试行为由装饰器管理."""
        try:
            # 使用字典合并把默认模型参数和本次调用参数合并.
            # 右侧 kwargs 优先, 因此调用者可以临时覆盖配置中的同名参数.
            # 示例: 默认 temperature=0.2, 本次 kwargs={"temperature": 0},
            # 最终请求使用 temperature=0.
            return litellm.completion(
                model=self.config.model_name,
                messages=messages,
                **(self.config.model_kwargs | kwargs),
            )
        except litellm.exceptions.AuthenticationError as e:
            # 在原始认证错误后追加项目配置提示, 帮助用户知道如何持久设置 API key.
            # 重新抛出异常而不是吞掉它, 保持 tenacity 和上层错误处理能够识别异常类型.
            e.message += " You can permanently set your API key with `micro-extra config set KEY VALUE`."
            raise e

    def query(self, messages: list[dict[str, str]], **kwargs) -> dict:
        """请求模型、统计费用和调用次数, 并返回 Agent 使用的文本结果.

        Args:
            messages: 对话消息列表, 例如:
                [{"role": "user", "content": "运行测试并修复失败"}].
            **kwargs: 本次调用临时使用的额外参数.

        Returns:
            字典, 例如 {"content": "模型生成的回答"}.
        """
        # _query() 负责真正请求模型和失败重试.
        response = self._query(messages, **kwargs)

        # 根据完整响应计算当前请求的费用.
        cost = litellm.cost_calculator.completion_cost(response)

        # 只有拿到成功响应后才增加成功调用次数和费用.
        self.n_calls += 1
        self.cost += cost

        # 同时更新全局统计, 确保多个模型对象的费用都受到统一限制.
        GLOBAL_MODEL_STATS.add(cost)

        # LiteLLM 响应可能包含多个候选 choice; 当前 Agent 约定使用第一个候选
        # 的消息内容, 并包装成统一的 content 字段供上层处理.
        return {
            "content": response.choices[0].message.content,  # type: ignore
        }
