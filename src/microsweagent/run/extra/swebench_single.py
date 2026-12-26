"""在单个 SWE-bench 实例上运行 Agent."""

from pathlib import Path  # 处理配置文件路径.

import typer  # 生成命令行参数.
import yaml  # 读取 YAML 配置.
from datasets import load_dataset  # 加载 SWE-bench 数据集.

from microsweagent.agents.interactive import InteractiveAgent
from microsweagent.config import builtin_config_dir, get_config_path
from microsweagent.environments.docker import DockerEnvironment
from microsweagent.models import get_model
from microsweagent.run.extra.swebench import (
    DATASET_MAPPING,  # 复用批量评测中的数据集名称映射.
    get_swebench_docker_image_name,  # 复用 SWE-bench Docker 镜像生成逻辑.
)

# 创建单实例命令应用; 关闭自动补全以减少命令启动开销.
app = typer.Typer(add_completion=False)


@app.command()
def main(
    subset: str = typer.Option(
        "lite", "--subset", help="SWEBench subset to use or path to a dataset"
    ),
    split: str = typer.Option("dev", "--split", help="Dataset split"),
    instance_spec: str = typer.Option(
        None, "-i", "--instance", help="SWE-Bench instance ID"
    ),
    model_name: str | None = typer.Option(None, "-m", "--model", help="Model to use"),
    config_path: Path = typer.Option(
        builtin_config_dir / "extra" / "swebench.yaml",
        "-c",
        "--config",
        help="Path to a config file",
    ),
) -> None:
    """加载一个 SWE-bench 实例并在 Docker 中运行 InteractiveAgent.

    Args:
        subset: 数据集简称或直接的数据集路径, 例如 lite 或自定义数据集名.
        split: 数据集切分, 例如 dev 或 test.
        instance_spec: 实例 ID, 也可以传数字字符串表示排序后的实例索引.
        model_name: 可选模型名称; 为空时使用配置文件或环境变量.
        config_path: SWE-bench Agent 配置文件路径.
    """
    # 先从预设映射中查找数据集; 找不到时把 subset 当作用户提供的完整路径.
    try:
        dataset_path = DATASET_MAPPING[subset]
    except KeyError:
        dataset_path = subset
    print(f"Loading dataset {dataset_path}, split {split}...")

    # 将数据集转换为 instance_id 到任务字典的映射, 便于 O(1) 查找指定实例.
    instances = {
        inst["instance_id"]: inst  # type: ignore
        for inst in load_dataset(dataset_path, split=split)
    }

    # 如果用户传入纯数字, 则把它解释为按 ID 排序后的列表索引, 方便快速选择任务.
    if instance_spec.isnumeric():
        instance_spec = sorted(instances.keys())[int(instance_spec)]
    instance: dict = instances[instance_spec]  # type: ignore

    # 加载模型、环境和 Agent 配置.
    _config = yaml.safe_load(get_config_path(config_path).read_text())
    env = DockerEnvironment(
        **(
            _config.get("environment", {})
            | {"image": get_swebench_docker_image_name(instance)}
        )
    )
    agent = InteractiveAgent(
        get_model(model_name, _config.get("model", {})),
        env,
        # 单实例评测默认使用 yolo, 避免批处理过程中每个动作都等待人工确认.
        **(_config.get("agent", {}) | {"mode": "yolo"}),
    )

    # 将数据集中的问题描述交给 Agent, Agent 会在实例专用容器中修改和测试代码.
    agent.run(instance["problem_statement"])


# 直接执行模块时启动命令行应用.
if __name__ == "__main__":
    app()
