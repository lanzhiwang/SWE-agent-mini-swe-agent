"""模型选择、模型统计和全局调用限制.

本模块提供两个层面的能力:

1. GlobalModelStats: 统计所有模型调用的累计费用和调用次数, 并可通过环境变量设置全局限制;
2. get_model() / get_model_name() / get_model_class(): 根据显式参数、环境变量
   或配置字典选择并初始化具体模型实现.

把这些逻辑集中在包入口中, 可以让命令行程序和 Agent 使用一致的模型选择规则.
"""

import copy  # 深复制配置, 避免初始化模型时修改调用者传入的字典.
import os  # 读取模型名称、API key 和全局限制等环境变量.
import threading  # 使用锁保护并行线程共享的统计数据.

from microsweagent import Model  # 导入模型接口类型, 用于 get_model() 的返回类型标注.


class GlobalModelStats:
    """记录所有模型对象共享的调用次数和费用, 并可选地执行全局限制."""

    def __init__(self):
        """初始化统计值和环境变量中的全局限制."""
        # 所有模型调用累计费用, 例如三次调用后可能是 0.1234.
        self._cost = 0.0

        # 所有模型调用累计次数, 例如完成 10 次请求后为 10.
        self._n_calls = 0

        # 多个 Agent 线程可能同时更新统计值, 锁用于保护递增操作.
        self._lock = threading.Lock()

        # MSWEA_GLOBAL_COST_LIMIT 控制全局费用上限.
        # 例如环境变量为 "5.0", 则 self.cost_limit == 5.0; 值为 0 表示不启用费用限制.
        self.cost_limit = float(os.getenv("MSWEA_GLOBAL_COST_LIMIT", "0"))

        # MSWEA_GLOBAL_CALL_LIMIT 控制全局调用次数上限.
        # 例如环境变量为 "100", 则用于检测累计调用是否超过 100 次; 值为 0 表示不启用次数检查.
        # 当前检查发生在调用完成后, 不能阻止已经发出的那一次请求.
        self.call_limit = int(os.getenv("MSWEA_GLOBAL_CALL_LIMIT", "0"))

        # 默认打印已启用的全局限制, 方便用户确认预算配置是否生效.
        # MICRO_SWE_AGENT_SILENT_STARTUP 非空时抑制启动提示, 适合脚本或测试环境.
        if (self.cost_limit > 0 or self.call_limit > 0) and not os.getenv(
            "MICRO_SWE_AGENT_SILENT_STARTUP"
        ):
            print(f"Global cost/call limit: ${self.cost_limit:.4f} / {self.call_limit}")

    def add(self, cost: float) -> None:
        """登记一次模型调用的费用, 并检查全局限制.

        Args:
            cost: 本次模型调用费用, 例如 0.0123.

        该方法先在锁内更新共享计数, 再检查限制. 使用锁的原因是多个并行 Agent
        可能同时调用模型; 至少可以保证费用和调用次数的递增操作不会同时修改同一状态.
        """
        # 在同一个锁内更新并检查共享计数, 避免并发线程读取到不一致的中间状态.
        with self._lock:
            self._cost += cost
            self._n_calls += 1
            cost_exceeded = 0 < self.cost_limit < self._cost
            calls_exceeded = 0 < self.call_limit < self._n_calls
            total_cost = self._cost
            total_calls = self._n_calls

        # 只有限制大于 0 时才启用对应检查; 0 被约定为"不限制".
        # 这是一次调用完成后的事后检查, 因此超限调用已经产生的费用无法撤销;
        # 抛出异常的目的是阻止后续流程继续使用超出限制的统计状态.
        if cost_exceeded or calls_exceeded:
            raise RuntimeError(
                f"Global cost/call limit exceeded: ${total_cost:.4f} / {total_calls}"
            )

    @property
    def cost(self) -> float:
        """返回所有模型对象累计的调用费用."""
        return self._cost

    @property
    def n_calls(self) -> int:
        """返回所有模型对象累计的调用次数."""
        return self._n_calls


# 模块加载时创建唯一的全局统计对象.
# 所有模型实现都引用这个实例, 才能把不同模型对象的调用合并到同一个预算中.
GLOBAL_MODEL_STATS = GlobalModelStats()


def get_model(input_model_name: str | None = None, config: dict | None = None) -> Model:
    """根据显式输入、环境变量和配置创建一个模型对象.

    Args:
        input_model_name: 显式指定的模型名称, 例如 "anthropic/claude-...".
        config: 模型配置字典, 例如 {"model_kwargs": {"temperature": 0.2}}.

    Returns:
        LitellmModel 或 AnthropicModel 实例, 具体类型由模型名称决定.

    为什么复制配置:
        调用者可能还要复用原始配置. 使用 deepcopy 后, 在这里补充 model_name
        或 API key 不会修改外部字典, 避免产生难以发现的共享状态.
    """
    # 先按照统一优先级解析最终模型名.
    resolved_model_name = get_model_name(input_model_name, config)

    # None 表示没有额外配置, 转换成新字典后可以安全写入默认字段.
    if config is None:
        config = {}

    # 深复制嵌套配置, 避免修改调用方传入的 model_kwargs 等子字典.
    config = copy.deepcopy(config)

    # 以最终解析出的名称覆盖配置中的名称, 保证 get_model_name() 的优先级生效.
    config["model_name"] = resolved_model_name

    # API key 的来源优先使用 MSWEA_MODEL_API_KEY 环境变量.
    # 这样密钥可以通过运行环境注入, 而不用写入配置文件或提交到版本库.
    if "model_kwargs" not in config:
        config["model_kwargs"] = {}
    if from_env := os.getenv("MSWEA_MODEL_API_KEY"):
        config["model_kwargs"]["api_key"] = from_env

    # 根据模型名称选择类, 再把配置展开为构造函数关键字参数.
    return get_model_class(resolved_model_name)(**config)


def get_model_name(
    input_model_name: str | None = None, config: dict | None = None
) -> str:
    """按照固定优先级解析最终模型名称.

    优先级从高到低是: 显式参数、MSWEA_MODEL_NAME 环境变量、配置字典中的
    model_name. 如果都没有配置, 则抛出 ValueError, 提醒用户先完成配置.
    """
    # 允许 config 不传入, 统一用空字典读取配置.
    if config is None:
        config = {}

    # 代码调用者显式传入的名称优先级最高, 便于临时切换模型进行实验.
    if input_model_name:
        return input_model_name

    # 环境变量适合容器、CI 或不同机器之间注入统一默认值.
    if from_env := os.getenv("MSWEA_MODEL_NAME"):
        return from_env

    # 没有显式名称或环境变量时, 使用配置文件中的模型名称.
    if from_config := config.get("model_name"):
        return from_config

    # 没有任何来源时尽早失败, 避免后面以空模型名发起难以理解的 API 请求.
    raise ValueError(
        "No default model set. Please run `micro-extra config setup` to set one."
    )


def get_model_class(model_name: str) -> type:
    """根据模型名称选择最合适的模型封装类.

    Args:
        model_name: 模型标识, 例如 "claude-..." 或其他 LiteLLM 模型名称.

    Returns:
        AnthropicModel 或 LitellmModel 类本身, 而不是实例; 调用方随后会使用
        get_model_class(...)(**config) 创建对象.

    为什么使用名称启发式判断:
        Anthropic 模型需要额外处理缓存控制和 API key 轮换, 而其他模型可以使用
        通用 LiteLLM 实现. 通过名称选择可以保持配置简单, 不要求用户手动填写类名.
    """
    # 转成小写后检查多个常见关键词, 避免用户使用不同大小写造成判断失败.
    if any(s in model_name.lower() for s in ["anthropic", "sonnet", "opus", "claude"]):
        # 延迟导入 AnthropicModel, 避免模块初始化时产生不必要的循环导入或额外依赖.
        from microsweagent.models.anthropic import AnthropicModel

        return AnthropicModel

    # 未识别为 Anthropic 的模型使用通用 LiteLLM 封装.
    from microsweagent.models.litellm_model import LitellmModel

    return LitellmModel
