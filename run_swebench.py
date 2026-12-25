#!/usr/bin/env python3
"""批量运行 SWE-bench 数据集中的软件工程任务.

这个脚本负责完成批处理流程:

1. 根据命令行参数选择 SWE-bench 数据集和数据切分;
2. 读取任务实例, 例如问题描述、实例 ID 和 Docker 镜像名;
3. 为每个实例创建隔离的 Docker 环境并运行 Agent;
4. 统计每个实例的费用和执行步数;
5. 将模型生成的补丁结果持续保存到 JSON 文件.

与 run_github_issue.py 一次处理一个 GitHub Issue 不同, 本脚本面向
SWE-bench 的多个标准化任务, 适合批量评测 Agent 的代码修复能力.
"""

import argparse  # 解析命令行参数, 例如 --subset lite 或 --slice 0:5.
import json  # 读取和写入 JSON 格式的结果文件.
from pathlib import Path  # 以跨平台方式处理配置文件和输出文件路径.

import yaml  # 读取 YAML 格式的 Agent 配置文件.
from datasets import load_dataset  # 从 Hugging Face Datasets 加载 SWE-bench 数据集.

from agent import Agent, AgentConfig, DockerEnvironment

# 数据集简写名到 Hugging Face 数据集名称的映射.
# 例如命令行传入 --subset lite 时, 会加载:
#   DATASET_MAPPING["lite"] == "princeton-nlp/SWE-Bench_Lite"
#
# 使用映射表而不是在 main() 中写大量 if/elif, 是为了集中管理数据集名称,
# 后续添加新数据集时只需要增加一项映射.
DATASET_MAPPING = {
    "full": "princeton-nlp/SWE-Bench",
    "verified": "princeton-nlp/SWE-Bench_Verified",
    "lite": "princeton-nlp/SWE-Bench_Lite",
    "multimodal": "princeton-nlp/SWE-Bench_Multimodal",
    "multilingual": "swe-bench/SWE-Bench_Multilingual",
}


def get_image_name(instance: dict) -> str:
    """获取某个 SWE-bench 实例对应的 Docker 镜像名称.

    参数:
        instance: 一个 SWE-bench 任务字典. 例如可能包含:
            ``{
                "instance_id": "django__django-12345",
                "problem_statement": "修复某个 Django 问题",
                "image_name": "swebench/custom-image:latest"
            }``.

    返回:
        Docker 镜像名称字符串. 例如:
        ``"swebench/sweb.eval.x86_64.django__django-12345:latest"``,
        或数据集中已经提供的自定义镜像名.

    为什么需要这个函数:
        不同 SWE-bench 实例可能已经在数据集中提供了 image_name, 也可能没有.
        统一在这里处理"直接使用已有镜像"和"根据 instance_id 推导镜像"两种情况,
        可以让 process_instance() 不必关心镜像名称的生成细节.
    """
    # 优先读取数据集显式提供的 image_name.
    # 例如: instance.get("image_name", None) 可能得到:
    #   "swebench/custom-image:latest"
    # 如果字段不存在, 则返回 None, 下面会根据 instance_id 生成默认名称.
    image_name = instance.get("image_name", None)

    if image_name is None:
        # Docker 镜像名称不允许包含连续的双下划线(__).
        # SWE-bench 的 instance_id 经常使用双下划线分隔组织名和仓库名,
        # 例如: "django__django-12345", 所以需要将其替换成可用于镜像名的标记.
        iid = instance["instance_id"]

        # 使用 _1776_ 作为替代标记, 保证生成的名称不会含有双下划线.
        # 示例:
        #   iid = "django__django-12345"
        #   id_docker_compatible = "django_1776_django-12345"
        id_docker_compatible = iid.replace("__", "_1776_")

        # 按 SWE-bench 约定拼接镜像名称, 并统一转成小写.
        # 示例结果:
        #   "swebench/sweb.eval.x86_64.django_1776_django-12345:latest"
        # lower() 是为了满足 Docker 镜像名称通常要求小写的规则.
        image_name = f"swebench/sweb.eval.x86_64.{id_docker_compatible}:latest".lower()

    # 无论镜像来自数据集还是自动生成, 都统一从这个函数返回.
    return image_name


def update_output_file(
    output_path: Path, instance_id: str, agent_config: AgentConfig, result: str
):
    """将一个实例的 Agent 结果更新到 JSON 输出文件中.

    参数:
        output_path: 输出 JSON 文件路径. 例如 ``Path("results.json")``.
        instance_id: SWE-bench 实例 ID. 例如 ``"django__django-12345"``.
        agent_config: 当前使用的 AgentConfig, 用于记录模型名称.
        result: Agent 最终返回的结果, 通常是 Git 补丁或错误/限制信息.

    输出文件示例:
        ``{
            "django__django-12345": {
                "model_name_or_path": "claude-...",
                "instance_id": "django__django-12345",
                "model_patch": "diff --git a/..."
            }
        }```

    为什么采用"读取后更新再写回":
        脚本按实例逐个运行. 每完成一个实例就保存一次, 可以在批处理被中断后
        保留已经完成的结果, 也可以在后续运行时继续更新同一个结果文件.
    """
    # 默认使用空字典; 如果文件已经存在, 则先读取之前保存的所有结果.
    # 例如 output_path = Path("results.json"), 文件不存在时 output_data == {}.
    output_data = {}
    if output_path.exists():
        # read_text() 读取文本, json.loads() 将 JSON 字符串转换成 Python 字典.
        # 这里假设已有文件内容是合法 JSON; 否则 json.loads() 会抛出异常,
        # 让调用者发现结果文件已损坏, 而不是静默覆盖旧结果.
        output_data = json.loads(output_path.read_text())

    # 使用 instance_id 作为顶层键, 方便按任务 ID 查找结果.
    # 直接赋值也意味着重复处理同一个 instance_id 时会覆盖旧结果,
    # 这是有意的: 最新一次运行的结果通常应当成为该实例的当前结果.
    output_data[instance_id] = {
        # 记录实际使用的模型名称, 方便之后比较不同模型的评测结果.
        "model_name_or_path": agent_config.model_name,
        # 再保存一次实例 ID, 保证每条结果自身也包含明确的任务标识.
        "instance_id": instance_id,
        # 保存 Agent 返回的补丁或最终状态信息.
        "model_patch": result,
    }

    # indent=2 让结果文件格式化为易读的 JSON, 而不是一整行压缩文本.
    # 每处理一个实例都写回文件, 可以降低批量运行中断时的数据丢失风险.
    output_path.write_text(json.dumps(output_data, indent=2))


def process_instance(
    instance: dict, agent_config: AgentConfig, output_path: Path
) -> dict:
    """运行一个 SWE-bench 实例并保存它的结果.

    参数:
        instance: 一个 SWE-bench 任务字典. 例如包含:
            ``instance_id``、``problem_statement`` 和可选的 ``image_name``.
        agent_config: Agent 的共享配置, 例如模型名、提示词模板和费用上限.
        output_path: 保存结果的 JSON 文件路径.

    返回:
        包含实例 ID、Agent 结果、费用和步数的字典. 例如:
        ``{
            "instance_id": "django__django-12345",
            "result": "diff --git ...",
            "cost": 0.1234,
            "steps": 8
        }``.

    为什么每个实例创建新的 DockerEnvironment 和 Agent:
        SWE-bench 的每个任务通常需要独立的代码仓库和运行环境. 为每个实例
        单独创建环境, 可以避免前一个任务的代码修改、依赖安装或工作目录影响
        后一个任务.
    """
    # 读取任务的唯一 ID.
    # 示例: instance_id = "django__django-12345".
    instance_id = instance["instance_id"]

    # 读取任务描述, 作为 Agent 需要解决的问题.
    # 示例: problem_statement 可能包含 Issue 标题、正文和修复要求.
    problem_statement = instance["problem_statement"]

    # 根据数据集内容获取对应 Docker 镜像.
    # 如果实例没有 image_name, 就根据 instance_id 生成默认镜像名.
    image_name = get_image_name(instance)

    # 创建并启动实例专用的 Docker 环境.
    # Agent 后续执行测试、修改代码等命令都会在这个环境中完成.
    env = DockerEnvironment(image_name)

    # 使用共享的 AgentConfig、当前任务环境和问题描述创建 Agent.
    # agent_config 可以复用, 因为多个任务通常使用同一套模型和提示词配置;
    # env 和 problem_statement 则必须针对当前实例单独设置.
    agent = Agent(agent_config, env, problem_statement)

    # 启动代理循环, 让 Agent 读取代码、执行命令、修改代码并生成最终结果.
    result = agent.run()

    # 在重置或处理下一个实例之前保存本实例的统计信息.
    # agent.model.cost 是模型累计费用, agent.n_steps 是对话/执行步数.
    instance_cost = agent.model.cost
    instance_steps = agent.n_steps

    # 重置当前 Agent 对象的费用计数器.
    # 这样做是为了避免如果后续复用相关对象时把本实例费用误算到下一实例;
    # 但 instance_cost 已经保存, 所以输出结果仍然保留本实例的真实费用.
    agent.model.cost = 0.0

    # 输出当前实例的运行摘要, 便于用户在批量运行过程中观察进度.
    print(f"Instance {instance_id} completed")
    print(f"Cost: ${instance_cost:.4f}")
    print(f"Steps: {instance_steps}")

    # 立即保存当前实例结果, 而不是等所有实例都完成后再一次性写文件.
    update_output_file(output_path, instance_id, agent_config, result)

    # 返回结构化统计信息, 供 process_instances() 累加总费用和保存内存中的结果.
    return {
        "instance_id": instance_id,
        "result": result,
        "cost": instance_cost,
        "steps": instance_steps,
    }


def process_instances(
    agent_config: AgentConfig, instances: list[dict], output_path: Path
):
    """依次处理一组 SWE-bench 实例并打印累计费用.

    参数:
        agent_config: 所有实例共用的 Agent 配置.
        instances: 任务字典列表. 例如 [instance1, instance2, instance3].
        output_path: 结果 JSON 文件路径.

    处理过程:
        函数使用 enumerate() 同时获得实例下标和实例内容, 逐个调用
        process_instance(), 并在每次完成后更新累计费用.

    为什么默认串行处理:
        每个实例需要启动 Docker 容器并调用模型. 串行执行可以降低宿主机资源
        竞争、模型并发压力和费用统计复杂度, 也能让终端输出更容易对应到具体任务.
    """
    # 保存每个实例的返回结果, 便于在当前函数中保留批处理摘要.
    # 示例: results = [{"instance_id": "...", "cost": 0.1, ...}, ...].
    results = []

    # 记录当前已经完成实例的累计费用.
    # 它与单个实例的 result["cost"] 不同, 表示从本批次开始到当前为止的总费用.
    running_cost = 0.0

    # enumerate() 的 i 从 0 开始, instance 是当前任务字典.
    # 例如第一轮 i == 0, 第二轮 i == 1.
    for i, instance in enumerate(instances):
        # 先取得 ID 和镜像名, 用于在终端显示当前任务信息.
        instance_id = instance["instance_id"]
        image_name = get_image_name(instance)

        # 打印分隔线和进度信息, 方便用户在大量输出中定位每个实例的开始位置.
        # i + 1 用于显示人类习惯的第 1 个实例, 而不是从第 0 个开始显示.
        print(f"\n{'=' * 60}")
        print(f"Running instance {i + 1}/{len(instances)}: {instance_id}")
        print(f"Image: {image_name}")
        print(f"{'=' * 60}")

        # 处理当前实例; 这个函数内部会创建环境、运行 Agent 并更新 JSON 文件.
        result = process_instance(instance, agent_config, output_path)
        results.append(result)

        # 将当前实例费用加入本批次累计费用.
        running_cost += result["cost"]

        # 每完成一个实例就打印一次累计摘要, 避免用户只能等整个批处理结束
        # 才知道当前消耗了多少费用.
        print(
            f"\nRunning total - Instances: {i + 1}/{len(instances)}, Cost: ${running_cost:.4f}"
        )


def parse_args():
    """解析命令行参数并返回 argparse.Namespace 对象.

    支持的命令示例:
        python run_swebench.py --subset lite --split dev --slice 0:5 -o results.json

    上述命令解析后大致得到:

    Namespace(
        subset="lite",
        split="dev",
        slice="0:5",
        output="results.json"
    )
    """
    # 创建参数解析器; description 会出现在 python run_swebench.py --help 中.
    parser = argparse.ArgumentParser(
        description="Run nano-SWE-agent on SWEBench instances"
    )

    # 选择数据集子集. choices 可以在命令行阶段阻止拼写错误的名称,
    # default="lite" 表示用户不传 --subset 时默认运行较小的 Lite 数据集.
    parser.add_argument(
        "--subset",
        choices=["lite", "verified", "full", "multimodal", "multilingual"],
        default="lite",
        help="SWEBench subset to use",
    )

    # 选择数据集切分, 例如 dev 或 test.
    # 默认使用 dev, 适合开发和调试时先运行一部分任务.
    parser.add_argument(
        "--split", choices=["dev", "test"], default="dev", help="Dataset split"
    )

    # 允许使用 Python 切片格式指定任务范围.
    # 示例:
    #   "0:5"   - 取第 0 到第 4 个实例;
    #   "10:20" - 取第 10 到第 19 个实例;
    #   ":5"    - 从开头取前 5 个实例;
    #   "5:"    - 从第 5 个实例取到结尾.
    parser.add_argument(
        "--slice",
        default="",
        help="Slice specification (e.g., '0:5' for first 5 instances)",
    )

    # 设置结果 JSON 文件路径; 短选项 -o 和长选项 --output 等价.
    # 例如 -o experiment-1.json 会将结果保存到 experiment-1.json.
    parser.add_argument(
        "-o", "--output", default="results.json", help="Output JSON file path"
    )

    # 返回解析后的 Namespace, 而不是在这个函数中直接执行任务,
    # 这样参数解析逻辑可以独立测试, main() 只负责使用解析结果.
    return parser.parse_args()


def main():
    """程序主入口: 加载数据集、配置 Agent 并启动批量处理."""
    # 解析用户从命令行传入的所有选项.
    # 例如 args.subset == "lite", args.split == "dev".
    args = parse_args()

    # 根据用户选择的数据集简写名, 查找 Hugging Face 数据集路径.
    # 例如 --subset lite 时:
    #   dataset_path = "princeton-nlp/SWE-Bench_Lite"
    dataset_path = DATASET_MAPPING[args.subset]

    # 输出即将加载的数据集和切分, 便于确认命令行参数是否生效.
    print(f"Loading dataset {dataset_path}, split {args.split}...")

    # 从 Hugging Face 加载指定切分, 并转换为 list.
    # load_dataset() 返回 Dataset 对象; 转成 list 后可以使用普通 Python 切片,
    # 也可以先取得总长度并在后面逐个遍历. 代价是数据会整体加载到内存中.
    instances = list(load_dataset(dataset_path, split=args.split))

    # 如果用户提供了 --slice, 则把字符串转换成 Python slice 对象.
    # 例如:
    #   args.slice == "0:5"
    #   values == [0, 5]
    #   slice(*values) == slice(0, 5, None)
    if args.slice:
        # 空字符串会转换成 None, 因此 ":5" 和 "5:" 也可以正常工作.
        values = [int(x) if x else None for x in args.slice.split(":")]

        # 使用 Dataset/list 的切片语法筛选实例.
        # 例如 instances = instances[slice(0, 5)] 只保留前 5 个任务.
        instances = instances[slice(*values)]

    # 读取与当前脚本同目录下的 Agent 配置文件.
    # 使用 Path(__file__).parent 而不是依赖当前工作目录, 意味着从其他目录
    # 启动脚本时仍然可以找到项目自带的 config/github_issue.yaml.
    config_path = Path(__file__).parent / "config" / "github_issue.yaml"
    config = yaml.safe_load(config_path.read_text())

    # 将 YAML 字典展开为 AgentConfig 的关键字参数.
    # 例如 config 中的 model_name、system_template 等字段会被传入配置模型,
    # Pydantic 会同时负责字段校验和默认值处理.
    agent_config = AgentConfig(**config)

    # 将用户给出的字符串路径转换成 Path 对象, 供 update_output_file() 使用.
    output_path = Path(args.output)

    # 显示最终要处理的实例数量和结果文件位置.
    print(f"Running on {len(instances)} instances...")
    print(f"Results will be saved to {output_path}")

    # 启动批量处理流程. 每个实例完成后都会立即更新 output_path 文件.
    process_instances(agent_config, instances, output_path)


# 直接执行本文件时, Python 会将 __name__ 设置为 "__main__", 从而调用 main().
# 如果其他模块 import run_swebench, 则不会自动加载数据集或启动批量任务,
# 这样可以安全地复用本文件中的函数, 例如单独测试 get_image_name().
if __name__ == "__main__":
    main()
