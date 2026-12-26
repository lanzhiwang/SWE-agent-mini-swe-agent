"""Anthropic 模型的专用适配器.

Anthropic 模型需要在消息中显式设置提示词缓存控制标记; 当多个 Agent 线程
并行运行时, 还可能需要在多个 API key 之间轮换, 以减少缓存断点和配额限制之间
的互相影响. 本类在 LitellmModel 的通用调用之上补充这些逻辑.
"""

import os  # 读取用于 key 轮换的 ANTHROPIC_API_KEYS 环境变量.

from microsweagent.models.litellm_model import (
    LitellmModel,
)  # 复用通用 LiteLLM 调用逻辑.
from microsweagent.models.utils.cache_control import (
    set_cache_control,
)  # 为消息添加缓存断点.
from microsweagent.models.utils.key_per_thread import (
    get_key_per_thread,
)  # 为线程选择 API key.


class AnthropicModel(LitellmModel):
    """为 Anthropic 模型增加提示词缓存和线程级 API key 轮换."""

    def query(self, messages: list[dict], **kwargs) -> dict:
        """处理消息后调用通用模型接口.

        Args:
            messages: 对话消息列表, 例如:
                [{"role": "user", "content": "请修复测试失败"}].
            **kwargs: 本次请求额外参数, 例如 temperature 或临时 api_key.

        Returns:
            与 LitellmModel.query() 相同的结果字典, 例如:
            {"content": "模型回答文本"}.

        Processing order:
            1. 如果配置了多个 Anthropic API key, 按当前线程选择一个;
            2. 为消息添加缓存控制标记;
            3. 调用父类 query() 发起实际模型请求.
        """
        # 只有配置了轮换 key 时才覆盖父类配置中的 API key.
        # 没有轮换配置时不向父类传入 api_key=None, 这样 model_kwargs 或本次调用
        # 中已有的 API key 可以继续生效.
        api_key = None

        # ANTHROPIC_API_KEYS 可以用 "::" 分隔多个 key, 例如:
        # "key_for_worker_1::key_for_worker_2::key_for_worker_3".
        # 使用环境变量而不是把密钥写进配置文件, 可以降低密钥泄露风险.
        if rotating_keys := os.getenv("ANTHROPIC_API_KEYS"):
            # 按分隔符拆成列表, 再根据当前线程稳定地选择其中一个 key.
            api_key = get_key_per_thread(rotating_keys.split("::"))

        # set_cache_control() 返回带缓存标记的消息列表; 父类负责调用 LiteLLM、
        # 计算费用、更新调用次数和全局统计. 将通用逻辑放在父类可以避免重复实现.
        # 只有实际选出轮换 key 时才加入 api_key, 避免 None 覆盖已有配置.
        query_kwargs = dict(kwargs)
        if api_key is not None:
            query_kwargs["api_key"] = api_key
        return super().query(set_cache_control(messages), **query_kwargs)
