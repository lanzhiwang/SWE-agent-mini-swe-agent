"""用于测试 Agent 控制流程的确定性模型.

真实模型具有随机性、网络依赖和费用, 因此不适合所有单元测试. DeterministicModel
按照预设 outputs 列表依次返回固定文本, 并支持 /sleep 和 /warning 测试指令,
让测试可以稳定验证 Agent 的循环、日志和超时相关行为.
"""

import logging  # 输出 /warning 指令对应的日志.
import time  # 实现 /sleep 指令的等待效果.
from dataclasses import dataclass  # 定义确定性模型配置.

from microsweagent.models import GLOBAL_MODEL_STATS  # 复用全局费用和调用次数统计.


@dataclass
class DeterministicModelConfig:
    """确定性模型的配置."""

    # 模型按顺序返回的文本列表.
    # 示例: ["bash: echo first", "submit"], 表示两次依次返回的测试文本.
    outputs: list[str]

    # 用于结果记录的模型名称, 不影响实际推理.
    model_name: str = "deterministic"

    # 每次返回一个普通输出时记入的模拟费用.
    # 例如 cost_per_call=0.1, 执行三次普通输出后本地 cost 为 0.3.
    cost_per_call: float = 1.0


class DeterministicModel:
    """按固定顺序返回预设文本的测试模型."""

    def __init__(self, **kwargs):
        """使用关键字配置初始化确定性模型."""
        # 将 outputs、model_name 和 cost_per_call 解析成配置对象.
        self.config = DeterministicModelConfig(**kwargs)

        # 初始设置为 -1; query() 第一次调用时先加 1, 读取 outputs[0].
        # 这样可以直观表示"尚未消费任何输出".
        self.current_index = -1

        # 记录该测试模型累计模拟费用.
        self.cost = 0.0

        # 记录普通模型回答的次数.
        self.n_calls = 0

    def query(self, messages: list[dict[str, str]], **kwargs) -> dict:
        """返回下一个预设结果, 并处理测试用控制指令.

        Args:
            messages: 为了兼容真实模型接口而保留的消息列表; 确定性模型不读取它.
            **kwargs: 为了兼容上层调用而保留的额外参数.

        Returns:
            统一的结果字典, 例如 {"content": "bash: echo ok"}.

        Special directives:
            /sleepN: 例如 "/sleep0.5" 会等待 0.5 秒, 然后继续读取下一个输出;
            /warning文本: 例如 "/warning模型提示" 会写入 warning 日志, 然后继续.
        """
        # 消费一个输出位置. 每次递归调用都会继续向后读取, 避免特殊控制输出
        # 被当成真正的模型回答返回给 Agent.
        self.current_index += 1
        output = self.config.outputs[self.current_index]

        # /sleep 后面的部分被解析为秒数.
        # 例如 output="/sleep1.5" 时, split 后取到 "1.5" 并暂停 1.5 秒.
        if "/sleep" in output:
            print("SLEEPING")
            time.sleep(float(output.split("/sleep")[1]))
            # 递归读取下一个预设输出, 使 sleep 指令本身不计为模型回答.
            return self.query(messages, **kwargs)

        # /warning 后面的部分作为 warning 日志输出, 同样不作为模型回答返回.
        # 这可以测试 Agent 遇到警告或外部日志时的处理流程.
        if "/warning" in output:
            logging.warning(output.split("/warning")[1])
            return self.query(messages, **kwargs)

        # 普通输出才计入调用次数和模拟费用.
        self.n_calls += 1
        self.cost += self.config.cost_per_call
        GLOBAL_MODEL_STATS.add(self.config.cost_per_call)

        # 保持与真实模型的 query() 返回结构一致, 方便测试替换真实模型.
        return {"content": output}
