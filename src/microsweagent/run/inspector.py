#!/usr/bin/env python3

"""使用 Textual 浏览 Agent 对话轨迹文件.

轨迹文件通常是 save_traj() 生成的 .traj.json. Inspector 支持从单个文件或目录
递归加载轨迹, 并通过快捷键按步骤、按轨迹切换查看消息.
"""

import json  # 解析轨迹 JSON 文件.
import os  # 读取自定义 CSS 路径环境变量.
from pathlib import Path  # 搜索文件和读取 CSS/轨迹内容.

import typer  # 定义 inspector 命令.
from rich.text import Text  # 将消息内容作为普通文本显示.
from textual.app import App, ComposeResult  # 定义 Textual 应用和布局类型.
from textual.binding import Binding  # 定义键盘快捷键.
from textual.containers import Container, Vertical, VerticalScroll  # 组织页面布局.
from textual.widgets import Footer, Header, Static  # 使用基础 UI 控件.

from microsweagent.agents.interactive_textual import _messages_to_steps

# Typer 应用对象; add_completion=False 减少命令启动时的补全配置.
app = typer.Typer(rich_markup_mode="rich", add_completion=False)


class TrajectoryInspector(App):
    """加载并浏览多个 Agent 轨迹的 Textual 应用."""

    # 快捷键依次绑定到 action 方法:
    #   方向键或 h/l: 切换步骤; 0/$: 跳到首尾; j/k: 滚动; H/L: 切换轨迹.
    BINDINGS = [
        Binding("right,l", "next_step", "Step++"),
        Binding("left,h", "previous_step", "Step--"),
        Binding("0", "first_step", "Step=0"),
        Binding("$", "last_step", "Step=-1"),
        Binding("j,down", "scroll_down", "Scroll down"),
        Binding("k,up", "scroll_up", "Scroll up"),
        Binding("L", "next_trajectory", "Next trajectory"),
        Binding("H", "previous_trajectory", "Previous trajectory"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, trajectory_files: list[Path]):
        """初始化轨迹列表和浏览状态.

        Args:
            trajectory_files: 要浏览的 JSON 轨迹路径列表, 例如
                [Path("runs/a.traj.json"), Path("runs/b.traj.json")].
        """
        # MSWEA_INSPECTOR_STYLE_PATH 可以指定自定义 CSS; 否则使用项目内置样式.
        css_path = os.environ.get(
            "MSWEA_INSPECTOR_STYLE_PATH",
            str(Path(__file__).parent.parent / "config" / "local2.tcss"),
        )
        self.__class__.CSS = Path(css_path).read_text()

        super().__init__()

        # 保存文件列表以及当前轨迹、当前步骤的索引.
        self.trajectory_files = trajectory_files
        self._i_trajectory = 0
        self._i_step = 0
        self.messages = []
        self.steps = []

        # 有文件时立即加载第一条轨迹; 空列表时由 update_content() 显示无数据提示.
        if trajectory_files:
            self._load_current_trajectory()

    # --- 基础状态 ---

    @property
    def i_step(self) -> int:
        """返回当前步骤索引."""
        return self._i_step

    @i_step.setter
    def i_step(self, value: int) -> None:
        """设置步骤索引并限制在有效范围内."""
        if value != self._i_step and self.n_steps > 0:
            self._i_step = max(0, min(value, self.n_steps - 1))
            self.query_one(VerticalScroll).scroll_to(y=0, animate=False)
            self.update_content()

    @property
    def n_steps(self) -> int:
        """返回当前轨迹的步骤数量."""
        return len(self.steps)

    @property
    def i_trajectory(self) -> int:
        """返回当前轨迹文件的索引."""
        return self._i_trajectory

    @i_trajectory.setter
    def i_trajectory(self, value: int) -> None:
        """设置轨迹索引, 重新加载轨迹并限制在有效范围内."""
        if value != self._i_trajectory and self.n_trajectories > 0:
            self._i_trajectory = max(0, min(value, self.n_trajectories - 1))
            self._load_current_trajectory()
            self.query_one(VerticalScroll).scroll_to(y=0, animate=False)
            self.update_content()

    @property
    def n_trajectories(self) -> int:
        """返回可浏览的轨迹文件数量."""
        return len(self.trajectory_files)

    def _load_current_trajectory(self) -> None:
        """读取当前选中的轨迹文件, 并将消息分组为步骤."""
        if not self.trajectory_files:
            self.messages = []
            self.steps = []
            return

        trajectory_file = self.trajectory_files[self.i_trajectory]
        try:
            # 轨迹可能直接是消息列表, 也可能是 save_traj() 产生的带 messages 字段字典.
            data = json.loads(trajectory_file.read_text())

            if isinstance(data, list):
                self.messages = data
            elif isinstance(data, dict) and "messages" in data:
                self.messages = data["messages"]
            else:
                raise ValueError("Unrecognized trajectory format")

            # 复用 Textual Agent 的分组规则, 让 Inspector 与运行界面显示一致.
            self.steps = _messages_to_steps(self.messages)
            self._i_step = 0
        except (json.JSONDecodeError, FileNotFoundError, ValueError) as e:
            # 文件损坏、被删除或格式未知时清空当前内容, 并在 UI 中显示错误.
            self.messages = []
            self.steps = []
            self.notify(f"Error loading {trajectory_file.name}: {e}", severity="error")

    @property
    def current_trajectory_name(self) -> str:
        """返回当前轨迹文件名; 没有轨迹时返回提示文本."""
        if not self.trajectory_files:
            return "No trajectories"
        return self.trajectory_files[self.i_trajectory].name

    def compose(self) -> ComposeResult:
        """创建 Header、可滚动内容区和 Footer."""
        yield Header()
        with Container(id="main"):
            with VerticalScroll():
                yield Vertical(id="content")
        yield Footer()

    def on_mount(self) -> None:
        """界面挂载后首次渲染当前轨迹内容."""
        self.update_content()

    def update_content(self) -> None:
        """根据当前步骤重建消息显示区域和标题."""
        container = self.query_one("#content", Vertical)
        container.remove_children()

        if not self.steps:
            container.mount(Static("No trajectory loaded or empty trajectory"))
            self.title = "Trajectory Inspector - No Data"
            return

        # 只渲染当前步骤的消息, 避免多个步骤同时占满屏幕.
        for message in self.steps[self.i_step]:
            # 内容可能是字符串, 也可能是文本块列表; 统一转换为显示字符串.
            if isinstance(message["content"], list):
                content_str = "\n".join([item["text"] for item in message["content"]])
            else:
                content_str = str(message["content"])

            message_container = Vertical(classes="message-container")
            container.mount(message_container)
            role = message["role"].replace("assistant", "micro-swe-agent")
            message_container.mount(Static(role.upper(), classes="message-header"))
            message_container.mount(
                Static(Text(content_str, no_wrap=False), classes="message-content")
            )

        # 标题同时显示当前轨迹、文件名和步骤进度, 帮助用户定位浏览位置.
        self.title = (
            f"Trajectory {self.i_trajectory + 1}/{self.n_trajectories} - "
            f"{self.current_trajectory_name} - "
            f"Step {self.i_step + 1}/{self.n_steps}"
        )

    # --- 导航动作 ---

    def action_next_step(self) -> None:
        """切换到下一步."""
        self.i_step += 1

    def action_previous_step(self) -> None:
        """切换到上一步."""
        self.i_step -= 1

    def action_first_step(self) -> None:
        """跳转到当前轨迹的第一步."""
        self.i_step = 0

    def action_last_step(self) -> None:
        """跳转到当前轨迹的最后一步."""
        self.i_step = self.n_steps - 1

    def action_next_trajectory(self) -> None:
        """切换到下一条轨迹."""
        self.i_trajectory += 1

    def action_previous_trajectory(self) -> None:
        """切换到上一条轨迹."""
        self.i_trajectory -= 1

    def action_scroll_down(self) -> None:
        """向下滚动当前步骤内容."""
        vs = self.query_one(VerticalScroll)
        vs.scroll_to(y=vs.scroll_target_y + 15)

    def action_scroll_up(self) -> None:
        """向上滚动当前步骤内容."""
        vs = self.query_one(VerticalScroll)
        vs.scroll_to(y=vs.scroll_target_y - 15)


@app.command(help=__doc__)
def main(
    path: str = typer.Argument(
        ".", help="Directory to search for trajectory files or specific trajectory file"
    ),
) -> None:
    """查找轨迹文件并启动浏览器.

    Args:
        path: 文件或目录路径. 目录会递归搜索 *.traj.json, 文件则直接打开.
    """
    path_obj = Path(path)

    if path_obj.is_file():
        # 直接浏览用户指定的单个轨迹文件.
        trajectory_files = [path_obj]
    elif path_obj.is_dir():
        # 递归查找批量任务和子目录中的轨迹文件, 并排序保证浏览顺序稳定.
        trajectory_files = sorted(path_obj.rglob("*.traj.json"))
        if not trajectory_files:
            raise typer.BadParameter(f"No trajectory files found in '{path}'")
    else:
        raise typer.BadParameter(f"Error: Path '{path}' does not exist")

    # 创建并启动 Textual Inspector.
    inspector = TrajectoryInspector(trajectory_files)
    inspector.run()


if __name__ == "__main__":
    app()
