#!/usr/bin/env python3

"""批量运行 micro-SWE-agent 评测 SWE-bench 实例.

脚本负责加载数据集、筛选任务、为每个实例创建 Docker 环境和 Agent, 并使用线程池
并行处理. 每个实例会保存轨迹和预测结果, 终端同时显示整体进度、费用和退出状态.
"""

import concurrent.futures  # 使用线程池并行运行多个 SWE-bench 实例.
import json  # 读取已有预测结果并写入新的 preds.json.
import random  # 在 shuffle 模式下随机打乱任务顺序.
import re  # 按正则表达式筛选 instance_id.
import threading  # 保护多线程写入预测文件.
import time  # 生成进度报告文件名中的时间戳.
import traceback  # 保存和打印实例失败的完整堆栈.
from pathlib import Path  # 处理配置、输出目录和轨迹路径.

import typer  # 生成批量评测命令行参数.
import yaml  # 读取 SWE-bench Agent 配置.
from datasets import load_dataset  # 加载 Hugging Face SWE-bench 数据集.
from rich.live import Live  # 持续刷新 Rich 进度界面.

from microsweagent.agents.default import DefaultAgent
from microsweagent.config import builtin_config_dir, get_config_path
from microsweagent.environments.docker import DockerEnvironment
from microsweagent.models import get_model
from microsweagent.run.extra.utils.batch_progress import RunBatchProgressManager
from microsweagent.run.utils.save import save_traj

# Typer 应用; add_completion=False 减少批处理命令启动时的额外配置.
app = typer.Typer(rich_markup_mode="rich", add_completion=False)

# 数据集简称到 Hugging Face 数据集名称的映射.
# 例如 --subset lite 会加载 princeton-nlp/SWE-Bench_Lite; 如果传入的名称不在
# 映射表中, main() 会把它当成用户指定的数据集路径.
DATASET_MAPPING = {
    "full": "princeton-nlp/SWE-Bench",
    "verified": "princeton-nlp/SWE-Bench_Verified",
    "lite": "princeton-nlp/SWE-Bench_Lite",
    "multimodal": "princeton-nlp/SWE-Bench_Multimodal",
    "multilingual": "swe-bench/SWE-Bench_Multilingual",
    "smith": "SWE-bench/SWE-smith",
    "_test": "klieret/swe-bench-dummy-test-dataset",
}

# 多个 worker 可能同时更新 preds.json; 锁确保读取、修改、写回过程不会交叉.
_OUTPUT_FILE_LOCK = threading.Lock()


class ProgressTrackingAgent(DefaultAgent):
    """在基础 Agent 每一步执行时更新批量进度界面的包装器."""

    def __init__(
        self,
        *args,
        progress_manager: RunBatchProgressManager,
        instance_id: str = "",
        **kwargs,
    ):
        """初始化进度包装器.

        Args:
            progress_manager: 负责 Rich 进度条和实例状态的管理器.
            instance_id: 当前 SWE-bench 实例 ID, 例如 django__django-123.
            *args, **kwargs: 传给 DefaultAgent 的模型、环境和 Agent 配置.
        """
        super().__init__(*args, **kwargs)
        self.progress_manager: RunBatchProgressManager = progress_manager
        self.instance_id = instance_id

    def step(self) -> dict:
        """更新当前实例状态后执行基础 Agent 的一轮操作."""
        # n_calls 尚未包含即将发起的请求, 因此显示 n_calls + 1 作为下一步编号.
        self.progress_manager.update_instance_status(
            self.instance_id,
            f"Step {self.model.n_calls + 1:3d} (${self.model.cost:.2f})",
        )
        return super().step()


def get_swebench_docker_image_name(instance: dict) -> str:
    """获取 SWE-bench 实例对应的 Docker 镜像名称.

    Args:
        instance: SWE-bench 实例字典, 通常包含 instance_id 和可选 image_name.

    Returns:
        数据集提供的镜像名, 或根据 instance_id 生成的默认镜像名.
    """
    # 如果数据集显式提供了镜像, 优先使用它.
    image_name = instance.get("image_name", None)
    if image_name is None:
        # Docker 镜像名称不接受双下划线, 而 SWE-bench instance_id 常包含双下划线.
        iid = instance["instance_id"]
        id_docker_compatible = iid.replace("__", "_1776_")
        image_name = f"swebench/sweb.eval.x86_64.{id_docker_compatible}:latest".lower()
    return image_name


def update_preds_file(
    output_path: Path, instance_id: str, model_name: str, result: str
):
    """将一个实例的模型补丁结果写入预测 JSON 文件.

    Args:
        output_path: preds.json 路径, 例如 output/preds.json.
        instance_id: 实例 ID, 例如 django__django-123.
        model_name: 实际使用的模型名称.
        result: Agent 最终结果或错误信息.

    使用锁的原因:
        多个 worker 会同时完成任务; 如果不锁定读改写过程, 可能互相覆盖或写出
        损坏 JSON. 每完成一个实例就保存一次也能减少中断时的结果丢失.
    """
    with _OUTPUT_FILE_LOCK:
        output_data = {}
        if output_path.exists():
            output_data = json.loads(output_path.read_text())
        output_data[instance_id] = {
            "model_name_or_path": model_name,
            "instance_id": instance_id,
            "model_patch": result,
        }
        output_path.write_text(json.dumps(output_data, indent=2))


def remove_from_preds_file(output_path: Path, instance_id: str):
    """从预测文件中移除一个实例的旧结果."""
    if not output_path.exists():
        return
    with _OUTPUT_FILE_LOCK:
        output_data = json.loads(output_path.read_text())
        if instance_id in output_data:
            del output_data[instance_id]
            output_path.write_text(json.dumps(output_data, indent=2))


def process_instance(
    instance: dict,
    output_dir: Path,
    model_name: str | None,
    config_path: str | Path,
    progress_manager: RunBatchProgressManager,
) -> None:
    """创建环境并运行一个 SWE-bench 实例.

    Args:
        instance: 当前数据集实例, 包含 instance_id 和 problem_statement.
        output_dir: 批量输出目录, 例如 Path("runs/experiment-1").
        model_name: 可选模型名称; 为空时从配置和环境变量解析.
        config_path: Agent 配置文件路径.
        progress_manager: 共享批量进度管理器.

    每个实例单独创建 DockerEnvironment 和 Agent, 避免仓库修改、依赖安装或工作目录
    状态从一个任务泄漏到另一个任务.
    """
    instance_id = instance["instance_id"]
    instance_dir = output_dir / instance_id

    # 先删除旧预测和轨迹, 避免本次失败后留下看似成功的旧文件.
    remove_from_preds_file(output_dir / "preds.json", instance_id)
    (instance_dir / f"{instance_id}.traj.json").unlink(missing_ok=True)

    # 读取当前实例的镜像、配置、模型和任务文本.
    image_name = get_swebench_docker_image_name(instance)
    config = yaml.safe_load(get_config_path(config_path).read_text())
    model = get_model(model_name, config=config.get("model", {}))
    task = instance["problem_statement"]

    # 在创建容器前就显示实例开始和镜像启动状态, 避免用户误以为任务卡住.
    progress_manager.on_instance_start(instance_id)
    progress_manager.update_instance_status(instance_id, "Pulling/starting docker")

    # 先设为 None, 确保即使 Agent 创建失败, finally 也能保存错误轨迹.
    agent = None
    extra_info = None

    try:
        # environment 配置可以包含 timeout、cwd 等字段, image 由当前实例强制覆盖.
        env = DockerEnvironment(
            **(config.get("environment", {}) | {"image": image_name})
        )
        agent = ProgressTrackingAgent(
            model,
            env,
            progress_manager=progress_manager,
            instance_id=instance_id,
            **config.get("agent", {}),
        )
        exit_status, result = agent.run(task)
    except Exception as e:
        # 单个实例失败不应终止整个批次; 记录错误并把 traceback 放入轨迹元数据.
        print(f"Error processing instance {instance_id}: {e}\n{traceback.format_exc()}")
        exit_status, result = type(e).__name__, str(e)
        extra_info = {"traceback": traceback.format_exc()}
    finally:
        # 无论成功或失败都保存轨迹、预测结果和进度状态.
        save_traj(
            agent,
            instance_dir / f"{instance_id}.traj.json",
            exit_status=exit_status,
            result=result,
            extra_info=extra_info,
            instance_id=instance_id,
        )
        update_preds_file(
            output_dir / "preds.json", instance_id, model.config.model_name, result
        )
        progress_manager.on_instance_end(instance_id, exit_status)


def filter_instances(
    instances: list[dict],
    *,
    filter_spec: str,
    slice_spec: str = "",
    shuffle: bool = False,
) -> list[dict]:
    """按实例 ID 正则、切片和可选随机顺序筛选任务.

    Args:
        instances: 数据集实例列表.
        filter_spec: 实例 ID 正则表达式; 空字符串会匹配所有实例.
        slice_spec: Python 切片格式, 例如 "0:5" 或 "10:".
        shuffle: 是否在筛选前按固定随机种子打乱顺序.

    Returns:
        筛选后的实例列表.

    使用固定种子 42 的原因, 是让相同参数下的批量任务顺序可复现, 方便比较不同模型.
    """
    if shuffle:
        # 复制列表后再排序和打乱, 避免修改调用者持有的原始列表.
        instances = sorted(instances.copy(), key=lambda x: x["instance_id"])
        random.seed(42)
        random.shuffle(instances)

    before_filter = len(instances)

    # 用正则匹配 instance_id, 例如 ^django__ 表示只运行 Django 任务.
    instances = [
        instance
        for instance in instances
        if re.match(filter_spec, instance["instance_id"])
    ]
    if (after_filter := len(instances)) != before_filter:
        print(f"Instance filter: {before_filter} -> {after_filter} instances")

    if slice_spec:
        # 将 "0:5" 转换成 slice(0, 5), 空片段转换为 None 以支持 ":5" 和 "5:".
        values = [int(x) if x else None for x in slice_spec.split(":")]
        instances = instances[slice(*values)]
        if (after_slice := len(instances)) != before_filter:
            # 保留现有输出行为: 这里使用筛选前数量作为比较基准.
            print(f"Instance slice: {before_filter} -> {after_slice} instances")
    return instances


@app.command()
def main(
    subset: str = typer.Option(
        "lite", "--subset", help="SWEBench subset to use or path to a dataset"
    ),
    split: str = typer.Option("dev", "--split", help="Dataset split"),
    slice_spec: str = typer.Option(
        "", "--slice", help="Slice specification (e.g., '0:5' for first 5 instances)"
    ),
    filter_spec: str = typer.Option(
        "", "--filter", help="Filter instance IDs by regex"
    ),
    shuffle: bool = typer.Option(False, "--shuffle", help="Shuffle instances"),
    output: str = typer.Option("", "-o", "--output", help="Output directory"),
    workers: int = typer.Option(
        1, "-w", "--workers", help="Number of worker threads for parallel processing"
    ),
    model: str | None = typer.Option(None, "-m", "--model", help="Model to use"),
    redo_existing: bool = typer.Option(
        False, "--redo-existing", help="Redo existing instances"
    ),
    config: Path = typer.Option(
        builtin_config_dir / "extra" / "swebench.yaml",
        "-c",
        "--config",
        help="Path to a config file",
    ),
) -> None:
    """加载数据集并并行运行筛选后的 SWE-bench 实例.

    Args:
        subset: 数据集简称或完整路径, 例如 lite.
        split: 数据集切分, 例如 dev 或 test.
        slice_spec: 任务切片, 例如 0:5.
        filter_spec: instance_id 正则过滤条件.
        shuffle: 是否以固定种子打乱任务.
        output: 输出目录.
        workers: 并行 worker 线程数, 例如 4.
        model: 可选模型名称.
        redo_existing: 是否重新运行 preds.json 中已有的实例.
        config: Agent 配置文件路径.
    """
    # 用户可以传入映射简称, 也可以直接传 Hugging Face 数据集路径.
    dataset_path = DATASET_MAPPING.get(subset, subset)
    print(f"Loading dataset {dataset_path}, split {split}...")
    instances = list(load_dataset(dataset_path, split=split))

    # 先应用筛选、切片和打乱, 之后再根据旧结果跳过任务.
    instances = filter_instances(
        instances, filter_spec=filter_spec, slice_spec=slice_spec, shuffle=shuffle
    )
    output_path = Path(output)

    # 默认跳过 preds.json 中已经存在的实例, 便于中断后继续批处理.
    if not redo_existing and (output_path / "preds.json").exists():
        existing_instances = list(
            json.loads((output_path / "preds.json").read_text()).keys()
        )
        print(f"Skipping {len(existing_instances)} existing instances")
        instances = [
            instance
            for instance in instances
            if instance["instance_id"] not in existing_instances
        ]

    # 创建输出目录并显示预计任务数量.
    output_path.mkdir(parents=True, exist_ok=True)
    print(f"Running on {len(instances)} instances...")
    print(f"Results will be saved to {output_path}")

    # 使用时间戳生成每次运行独立的退出状态报告文件.
    progress_manager = RunBatchProgressManager(
        len(instances), output_path / f"exit_statuses_{time.time()}.yaml"
    )

    def process_futures(futures: dict[concurrent.futures.Future, str]):
        """按完成顺序收集 worker 结果, 并把未捕获异常反馈给进度管理器."""
        for future in concurrent.futures.as_completed(futures):
            try:
                future.result()
            except concurrent.futures.CancelledError:
                # Ctrl+C 后被取消的任务不需要重复报告错误.
                pass
            except Exception as e:
                instance_id = futures[future]
                print(f"Error in future for instance {instance_id}: {e}")
                traceback.print_exc()
                progress_manager.on_uncaught_exception(instance_id, e)

    # Live 持续刷新三个进度组件; ThreadPoolExecutor 并行执行实例任务.
    with Live(progress_manager.render_group, refresh_per_second=4):
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            # futures 字典把 Future 映射回 instance_id, 便于异常时定位任务.
            futures = {
                executor.submit(
                    process_instance,
                    instance,
                    output_path,
                    model,
                    config,
                    progress_manager,
                ): instance["instance_id"]
                for instance in instances
            }
            try:
                process_futures(futures)
            except KeyboardInterrupt:
                # 第一次 Ctrl+C 取消尚未开始的任务; 已运行任务允许自行结束.
                print(
                    "Cancelling all pending jobs. Press ^C again to exit immediately."
                )
                for future in futures:
                    if not future.running() and not future.done():
                        future.cancel()
                process_futures(futures)


# 直接执行模块时启动批量评测命令; 被导入时不立即加载数据集.
if __name__ == "__main__":
    app()
