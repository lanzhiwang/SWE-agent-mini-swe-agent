"""批量 SWE-bench 运行的进度显示和状态报告工具."""

import collections  # 使用 defaultdict 按退出状态归类实例.
from pathlib import Path  # 保存 YAML 报告的路径.
from threading import Lock  # 保护并行 worker 共享的进度状态.

import yaml  # 将批量状态写入 YAML 文件.
from rich.console import Group  # 将多个 Rich 可渲染对象组合成一个视图.
from rich.progress import (
    BarColumn,  # 显示整体进度条.
    MofNCompleteColumn,  # 显示已完成数量和总数.
    Progress,  # 管理 Rich 任务进度.
    SpinnerColumn,  # 显示运行中的 spinner.
    TaskID,  # 标注 Rich 任务 ID 类型.
    TaskProgressColumn,  # 显示任务进度文本.
    TextColumn,  # 显示自定义状态文本.
    TimeElapsedColumn,  # 显示已耗时.
    TimeRemainingColumn,  # 显示预计剩余时间.
)
from rich.table import Table  # 显示退出状态统计表.

import microsweagent.models  # 读取全局模型累计费用.


def _shorten_str(s: str, max_len: int, shorten_left=False) -> str:
    """将字符串截断或补齐到固定宽度.

    Args:
        s: 原始字符串, 例如实例 ID 或状态信息.
        max_len: 返回字符串的最大宽度, 例如 30.
        shorten_left: 为 True 时保留字符串末尾; 否则保留开头.

    Returns:
        长度为 max_len 的字符串. 过长部分用 ... 替代, 过短部分右侧补空格.
    """
    if not shorten_left:
        # 保留左侧内容, 适合显示状态或错误摘要.
        s = s[: max_len - 3] + "..." if len(s) > max_len else s
    else:
        # 保留右侧内容, 适合从很长的 instance_id 中显示仓库/编号尾部.
        s = "..." + s[-max_len + 3 :] if len(s) > max_len else s
    # 左对齐补空格, 使 Rich 表格各行宽度稳定.
    return f"{s:<{max_len}}"


class RunBatchProgressManager:
    """管理批量任务的进度条、实例状态和 YAML 汇总报告."""

    def __init__(
        self,
        num_instances: int,
        yaml_report_path: Path | None = None,
    ):
        """创建批量进度管理器.

        Args:
            num_instances: 任务总数, 例如 100.
            yaml_report_path: 可选的 YAML 报告路径, 例如 Path("exit_statuses.yaml").

        使用锁的原因是 SWE-bench 可以由多个 worker 线程并行处理, 进度对象和状态
        字典会被多个线程同时更新.
        """
        # 将 instance_id 映射到 Rich 任务 ID, 便于更新和删除对应进度行.
        self._spinner_tasks: dict[str, TaskID] = {}

        # 保护进度条、状态集合和报告写入操作.
        self._lock = Lock()

        # 记录每种退出状态对应的实例 ID 列表.
        # 示例: {"Submitted": ["django__django-1"], "ERROR": ["..."].}
        self._instances_by_exit_status = collections.defaultdict(list)

        # 主进度条显示总任务、费用、完成数、耗时和 ETA.
        self._main_progress_bar = Progress(
            SpinnerColumn(spinner_name="dots2"),
            TextColumn(
                "[progress.description]{task.description} (${task.fields[total_cost]})"
            ),
            BarColumn(),
            MofNCompleteColumn(),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            TextColumn("[cyan]eta:[/cyan]"),
            TimeRemainingColumn(),
            # 延迟 5 分钟后再根据历史速度估算 ETA, 避免初期速度波动导致误导.
            speed_estimate_period=60 * 5,
        )

        # 每个实例一个任务行, 显示实例 ID、当前状态和耗时.
        self._task_progress_bar = Progress(
            SpinnerColumn(spinner_name="dots2"),
            TextColumn("{task.fields[instance_id]}"),
            TextColumn("{task.fields[status]}"),
            TimeElapsedColumn(),
        )

        # 主任务代表整个批次, total_cost 作为自定义字段显示累计模型费用.
        self._main_task_id = self._main_progress_bar.add_task(
            "[cyan]Overall Progress", total=num_instances, total_cost="0.00"
        )

        # Group 让 Live 同时渲染退出状态表、实例进度和总体进度.
        self.render_group = Group(
            Table(), self._task_progress_bar, self._main_progress_bar
        )
        self._yaml_report_path = yaml_report_path

    @property
    def n_completed(self) -> int:
        """返回已记录退出状态的实例数量."""
        return sum(
            len(instances) for instances in self._instances_by_exit_status.values()
        )

    def update_exit_status_table(self):
        """重建并更新退出状态统计表."""
        # Rich Table 不直接修改当前渲染对象, 因此创建新表再替换 Group 中的第一个元素.
        t = Table()
        t.add_column("Exit Status")
        t.add_column("Count", justify="right", style="bold cyan")
        t.add_column("Most recent instances")
        t.show_header = False
        with self._lock:
            t.show_header = True
            # 按每种状态的实例数量倒序排列, 最常见的状态显示在前面.
            sorted_items = sorted(
                self._instances_by_exit_status.items(),
                key=lambda x: len(x[1]),
                reverse=True,
            )
            for status, instances in sorted_items:
                # 只显示最近实例的摘要, 避免表格因实例列表过长而失控.
                instances_str = _shorten_str(", ".join(reversed(instances)), 55)
                t.add_row(status, str(len(instances)), instances_str)
        assert self.render_group is not None
        self.render_group.renderables[0] = t

    def _update_total_costs(self) -> None:
        """将全局模型费用刷新到主进度条."""
        with self._lock:
            self._main_progress_bar.update(
                self._main_task_id,
                total_cost=f"{microsweagent.models.GLOBAL_MODEL_STATS.cost:.2f}",
            )

    def update_instance_status(self, instance_id: str, message: str):
        """更新一个实例的当前状态, 并同步累计费用.

        Args:
            instance_id: 任务 ID, 例如 "django__django-123".
            message: 状态文本, 例如 "Step  3 ($0.12)".
        """
        assert self._task_progress_bar is not None
        assert self._main_progress_bar is not None
        with self._lock:
            self._task_progress_bar.update(
                self._spinner_tasks[instance_id],
                status=_shorten_str(message, 30),
                instance_id=_shorten_str(instance_id, 25, shorten_left=True),
            )
        self._update_total_costs()

    def on_instance_start(self, instance_id: str):
        """注册一个开始运行的实例并创建对应进度行."""
        with self._lock:
            self._spinner_tasks[instance_id] = self._task_progress_bar.add_task(
                description=f"Task {instance_id}",
                status="Task initialized",
                total=None,
                instance_id=instance_id,
            )

    def on_instance_end(self, instance_id: str, exit_status: str | None) -> None:
        """记录实例结束状态、推进总体进度并保存可选报告."""
        # 状态字典会被多个 worker 更新, 因此追加操作也必须位于锁内.
        with self._lock:
            self._instances_by_exit_status[exit_status].append(instance_id)
            try:
                self._task_progress_bar.remove_task(self._spinner_tasks[instance_id])
            except KeyError:
                # 如果任务已经被清理, 忽略重复删除, 保证批处理可以继续.
                pass
            self._main_progress_bar.update(TaskID(0), advance=1)
        self.update_exit_status_table()
        self._update_total_costs()
        if self._yaml_report_path is not None:
            self._save_overview_data_yaml(self._yaml_report_path)

    def on_uncaught_exception(self, instance_id: str, exception: Exception) -> None:
        """将 worker 未捕获异常转换为带异常类型的结束状态."""
        self.on_instance_end(instance_id, f"Uncaught {type(exception).__name__}")

    def print_report(self) -> None:
        """在终端打印每种退出状态的实例数量和实例列表."""
        for status, instances in self._instances_by_exit_status.items():
            print(f"{status}: {len(instances)}")
            for instance in instances:
                print(f"  {instance}")

    def _get_overview_data(self) -> dict:
        """生成可序列化的状态汇总字典."""
        return {
            # defaultdict 不是必要的输出类型, 转换为普通 dict 便于 YAML 序列化.
            "instances_by_exit_status": dict(self._instances_by_exit_status),
        }

    def _save_overview_data_yaml(self, path: Path) -> None:
        """将退出状态汇总保存为 YAML 文件."""
        with self._lock:
            # indent=4 让生成的 YAML 更易读, 适合人工检查批量评测结果.
            path.write_text(yaml.dump(self._get_overview_data(), indent=4))
