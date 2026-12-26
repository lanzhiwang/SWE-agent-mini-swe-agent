"""保存 Agent 运行轨迹和统计信息的工具."""

import json  # 将轨迹字典序列化为 JSON 文本.
from pathlib import Path  # 创建父目录并写入输出文件.

from microsweagent import Agent  # 使用 Agent Protocol 标注参数接口.


def save_traj(
    agent: Agent | None,
    path: Path,
    *,
    exit_status: str | None = None,
    result: str | None = None,
    extra_info: dict | None = None,
    **kwargs,
):
    """将 Agent 的运行信息、消息和模型统计保存为 JSON 轨迹文件.

    Args:
        agent: 已运行的 Agent; 可以为 None, 适用于 Agent 创建前就发生错误的情况.
        path: 输出 JSON 路径, 例如 Path("runs/task.traj.json").
        exit_status: 任务退出状态, 例如 "Submitted" 或 "LimitsExceeded".
        result: Agent 最终结果或错误信息.
        extra_info: 额外元数据, 例如 traceback 和 instance_id.
        **kwargs: 写入顶层 data 的其他字段.

    为什么先创建默认结构:
        即使 agent 为 None, 也要生成格式完整的轨迹文件, 方便批量任务统一读取.
        如果有 Agent, 再用实际费用、调用次数和消息历史覆盖默认值.
    """
    # 初始化统一的轨迹结构.
    # 示例: instance_cost=0.0、api_calls=0 表示还没有成功创建或运行 Agent.
    data = {
        "info": {
            "exit_status": exit_status,
            "submission": result,
            "model_stats": {
                "instance_cost": 0.0,
                "api_calls": 0,
            },
        },
        "messages": [],
    } | kwargs

    if agent is not None:
        # Agent 存在时保存真实费用、模型调用次数和完整对话历史.
        data["info"]["model_stats"]["instance_cost"] = agent.model.cost
        data["info"]["model_stats"]["api_calls"] = agent.model.n_calls
        data["messages"] = agent.messages

    # 将批量任务捕获的 traceback 或其他信息合并到 info 中.
    if extra_info:
        data["info"].update(extra_info)

    # 确保输出目录存在, 再以缩进 JSON 写入, 方便人工检查和后续工具读取.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
