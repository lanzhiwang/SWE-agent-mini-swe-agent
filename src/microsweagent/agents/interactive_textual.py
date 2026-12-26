"""使用 Textual 构建交互式终端界面的 Agent.

这个模块把 DefaultAgent 的运行循环放到后台线程中, 并通过 Textual UI 显示消息、
步骤、费用、日志和动作确认窗口. 与 interactive.py 相比, 它适合需要浏览多轮
历史和持续查看运行状态的用户界面.
"""

import logging  # 捕获 warning 及更高级别的日志并显示为 UI 通知.
import os  # 读取 Textual CSS 文件路径环境变量.
import re  # 根据白名单正则判断动作是否需要确认.
import threading  # 在后台线程运行 Agent, 并用 Event 等待确认结果.
import time  # 生成 spinner 动画帧.
from dataclasses import dataclass, field  # 定义 Textual Agent 配置.
from pathlib import Path  # 处理 CSS 文件路径.
from typing import Literal  # 限制交互模式的取值.

from rich.spinner import Spinner  # 生成运行状态动画.
from rich.text import Text  # 将消息文本作为不自动换行的 Rich 文本处理.
from textual.app import App, ComposeResult  # 定义 Textual 应用和 compose 返回类型.
from textual.binding import Binding  # 将键盘快捷键绑定到动作方法.
from textual.containers import Container, Vertical, VerticalScroll  # 组织界面布局.
from textual.css.query import NoMatches  # 处理应用关闭时找不到 UI 组件的情况.
from textual.events import Key  # 处理确认窗口中的按键事件.
from textual.widgets import Footer, Header, Static, TextArea  # 使用 Textual 基础控件.

from microsweagent.agents.default import (
    AgentConfig,  # 复用基础 Agent 的模型和任务配置.
    DefaultAgent,  # 复用基础 Agent 的执行循环.
    NonTerminatingException,  # 用户拒绝动作时反馈给模型并继续.
)


@dataclass
class TextualAgentConfig(AgentConfig):
    """Textual Agent 在基础配置上增加的 UI 执行配置."""

    # confirm 模式请求用户确认, yolo 模式直接执行模型动作.
    mode: Literal["confirm", "yolo"] = "confirm"
    """动作执行模式: confirm 要求确认, yolo 立即执行. """

    # 匹配这些正则表达式的动作不会弹出确认窗口.
    # 示例:  ["git status", "pytest.*"].
    whitelist_actions: list[str] = field(default_factory=list)
    """不需要确认的动作正则表达式列表. """


class TextualAgent(DefaultAgent):
    """将基础 Agent 的状态和消息同步到 AgentApp 的 Textual 界面."""

    def __init__(self, app: "AgentApp", *args, **kwargs):
        """绑定宿主 AgentApp, 并使用 TextualAgentConfig 初始化.

        Args:
            app: 宿主 Textual 应用, 例如 AgentApp 实例.
            *args, **kwargs: 传给 DefaultAgent 的模型、环境和配置参数.
        """
        # 保存 UI 引用, 后续消息和任务状态变化时通过它更新界面.
        self.app = app
        super().__init__(*args, config_class=TextualAgentConfig, **kwargs)

    def add_message(self, role: str, content: str):
        """追加消息并通知 Textual 界面刷新内容."""
        super().add_message(role, content)

        # Agent 可能运行在后台线程; 只有 UI 已初始化后才调用 Textual 更新方法.
        if self.app.agent_state != "UNINITIALIZED":
            self.app.call_from_thread(self.app.on_message_added)

    def run(self, task: str) -> tuple[str, str]:
        """运行基础 Agent, 并把完成或错误状态发送给 UI."""
        try:
            exit_status, result = super().run(task)
        except Exception as e:
            # 将未处理异常转换成 UI 可显示的 ERROR 状态, 而不是让后台线程静默退出.
            result = str(e)
            self.app.call_from_thread(self.app.on_agent_finished, "ERROR", result)
            return "ERROR", result
        else:
            # Textual 的 UI 更新必须在应用线程中执行, 因此使用 call_from_thread.
            self.app.call_from_thread(self.app.on_agent_finished, exit_status, result)
        return exit_status, result

    def execute_action(self, action: dict) -> dict:
        """在 confirm 模式下通过 UI 确认模型动作, 再执行命令."""
        # action["action"] 示例为 "pytest -q"; 不匹配白名单时显示确认窗口.
        if self.config.mode == "confirm" and not any(
            re.match(r, action["action"]) for r in self.config.whitelist_actions
        ):
            # request_confirmation() 会阻塞 Agent 后台线程, 直到用户确认或拒绝.
            if result := self.app.confirmation_container.request_confirmation(
                action["action"]
            ):
                # 非空 result 表示用户拒绝, 并把拒绝原因反馈给 Agent 循环.
                raise NonTerminatingException(f"Command not executed: {result}")
        return super().execute_action(action)


class AddLogEmitCallback(logging.Handler):
    """将 Python logging 记录转发给 Textual 回调的日志处理器."""

    def __init__(self, callback):
        """保存日志回调函数.

        Args:
            callback: 接收一个 logging.LogRecord 的函数, 例如 AgentApp 的 UI 更新回调.
        """
        super().__init__()
        self.callback = callback

    def emit(self, record: logging.LogRecord):
        """在日志产生时调用回调."""
        # callback 的具体参数约定由 AgentApp 创建时提供.
        self.callback(record)  # type: ignore[attr-defined]


def _messages_to_steps(messages: list[dict]) -> list[list[dict]]:
    """将消息历史分组为 UI 显示的步骤页面.

    Args:
        messages: 按时间顺序排列的消息列表, 例如 system、user、assistant、user.

    Returns:
        二维列表; 外层每个元素是一页, 内层保存该页对应的消息.

    每遇到一条 user 消息就结束当前步骤, 这样 UI 可以按步骤浏览模型回答和执行
    观察结果, 而不是把全部消息堆在同一个滚动区域中.
    """
    # steps 保存所有页面, current_step 保存当前正在收集的消息.
    steps = []
    current_step = []

    for message in messages:
        current_step.append(message)
        if message["role"] == "user":
            # user 消息通常是任务输入或命令观察结果, 作为一轮的页面边界.
            steps.append(current_step)
            current_step = []

    # 如果最后一组消息没有以 user 结束, 也要保留它, 避免丢失最新的 assistant 消息.
    if current_step:
        steps.append(current_step)
    return steps


class ConfirmationPromptContainer(Container):
    """负责显示动作确认窗口并在线程之间传递确认结果."""

    def __init__(self, app: "AgentApp"):
        """初始化确认状态.

        Args:
            app: 宿主 AgentApp, 用于调用 UI 更新方法.
        """
        super().__init__(id="confirmation-container")
        self._app = app

        # rejecting 表示用户当前正在输入拒绝原因.
        self.rejecting = False

        # 允许容器获得键盘焦点, 才能处理 Enter、Backspace 和 Ctrl+D.
        self.can_focus = True
        self.display = False

        # 等待确认的命令; None 表示当前没有待处理动作.
        # 示例: "pytest -q".
        self._pending_action: str | None = None

        # Agent 线程调用 request_confirmation() 后等待此 Event, UI 线程完成操作时 set.
        self._confirmation_event = threading.Event()

        # 用户确认时为 None, 拒绝时保存拒绝消息.
        self._confirmation_result: str | None = None

    def compose(self) -> ComposeResult:
        """创建确认提示、拒绝输入框和帮助文本."""
        yield Static(
            "Press [bold]ENTER[/bold] to confirm action or [bold]BACKSPACE[/bold] to reject (or [bold]y[/bold] to toggle YOLO mode)",
            classes="confirmation-prompt",
        )
        yield TextArea(id="rejection-input")

        # 拒绝帮助只在用户开始输入拒绝原因时显示.
        rejection_help = Static(
            "Press [bold]Ctrl+D[/bold] to submit rejection message",
            id="rejection-help",
            classes="rejection-help",
        )
        rejection_help.display = False
        yield rejection_help

    def request_confirmation(self, action: str) -> str | None:
        """请求用户确认动作, 并等待 UI 线程返回结果.

        Args:
            action: 待执行的 Shell 命令, 例如 "git diff".

        Returns:
            None 表示确认执行; 字符串表示拒绝原因.

        使用 threading.Event 的原因是 Agent 在后台线程中运行, 而按键事件在 UI
        线程中处理; Event 可以让后台线程安全地等待用户决定.
        """
        self._confirmation_event.clear()
        self._confirmation_result = None
        self._pending_action = action

        # 通知 UI 显示最新待确认动作, 然后阻塞当前 Agent 线程.
        self._app.call_from_thread(self._app.update_content)
        self._confirmation_event.wait()
        return self._confirmation_result

    def _complete_confirmation(self, rejection_message: str | None):
        """完成确认流程并唤醒等待中的 Agent 线程."""
        self._confirmation_result = rejection_message
        self._pending_action = None
        self.display = False
        self.rejecting = False

        # 清空拒绝输入框和帮助文字, 为下一次确认恢复初始状态.
        rejection_input = self.query_one("#rejection-input", TextArea)
        rejection_input.display = False
        rejection_input.text = ""
        rejection_help = self.query_one("#rejection-help", Static)
        rejection_help.display = False

        # 确认成功后恢复运行状态; 拒绝时由 Agent 循环处理反馈异常.
        if rejection_message is None:
            self._app.agent_state = "RUNNING"
        self._confirmation_event.set()
        self._app.update_content()

    def on_key(self, event: Key) -> None:
        """处理确认窗口中的键盘事件."""
        # Ctrl+D 提交拒绝原因.
        if self.rejecting and event.key == "ctrl+d":
            event.prevent_default()
            rejection_input = self.query_one("#rejection-input", TextArea)
            self._complete_confirmation(rejection_input.text)
            return

        if not self.rejecting:
            if event.key == "enter":
                # Enter 表示确认动作.
                event.prevent_default()
                self._complete_confirmation(None)
            elif event.key == "backspace":
                # Backspace 进入拒绝输入模式, 而不是立即拒绝, 允许用户填写原因.
                event.prevent_default()
                self.rejecting = True
                rejection_input = self.query_one("#rejection-input", TextArea)
                rejection_input.display = True
                rejection_input.focus()
                rejection_help = self.query_one("#rejection-help", Static)
                rejection_help.display = True


class AgentApp(App):
    """显示 Agent 运行状态、消息历史和交互控件的 Textual 应用."""

    # Textual 快捷键绑定表.
    # 每项依次是按键、调用的 action 方法和 Footer 中显示的说明.
    BINDINGS = [
        Binding("right,l", "next_step", "Step++"),
        Binding("left,h", "previous_step", "Step--"),
        Binding("0", "first_step", "Step=0"),
        Binding("$", "last_step", "Step=-1"),
        Binding("j,down", "scroll_down", "Scroll down"),
        Binding("k,up", "scroll_up", "Scroll up"),
        Binding("q", "quit", "Quit"),
        Binding("y", "yolo", "Switch to YOLO Mode"),
        Binding("c", "confirm", "Switch to Confirm Mode"),
    ]

    def __init__(self, model, env, task: str, **kwargs):
        """初始化 UI、Agent、日志处理器和步骤状态.

        Args:
            model: 模型对象, 例如 LitellmModel.
            env: 执行环境, 例如 LocalEnvironment.
            task: 用户任务文本, 例如 "修复测试失败".
            **kwargs: TextualAgentConfig 的配置, 例如 mode 和 whitelist_actions.
        """
        # 允许通过环境变量指定 CSS 文件; 没有设置时使用项目内置 local2.tcss.
        css_path = os.environ.get(
            "MSWEA_LOCAL2_STYLE_PATH",
            str(Path(__file__).parent.parent / "config" / "local2.tcss"),
        )
        self.__class__.CSS = Path(css_path).read_text()

        # 初始化 Textual 基类后设置 Agent 和 UI 的初始状态.
        super().__init__()
        self.agent_state = "UNINITIALIZED"
        self.agent_task = task
        self.agent = TextualAgent(self, model=model, env=env, **kwargs)

        # _i_step 是当前显示页面的内部索引; n_steps 是当前总页面数.
        self._i_step = 0
        self.n_steps = 1

        # 创建确认容器, 并将日志转为 UI 通知.
        self.confirmation_container = ConfirmationPromptContainer(self)
        self.log_handler = AddLogEmitCallback(
            lambda record: self.call_from_thread(self.on_log_message_emitted, record)
        )
        logging.getLogger().addHandler(self.log_handler)

        # 运行状态下使用 dots spinner; 结束状态只显示文字.
        self._spinner = Spinner("dots")

        # Agent 结束后保存的状态和结果, 初始值为 None.
        self.exit_status: str | None = None
        self.result: str | None = None

    # --- 基础状态和布局 ---

    @property
    def i_step(self) -> int:
        """返回当前显示的步骤索引."""
        return self._i_step

    @i_step.setter
    def i_step(self, value: int) -> None:
        """设置步骤索引, 并将其限制在有效范围内.

        Args:
            value: 目标步骤索引, 例如 0、1 或 -1.

        将索引限制在 0 到 n_steps - 1 之间, 可以防止快捷键浏览到不存在的页面.
        """
        if value != self._i_step:
            # max/min 同时处理向前越界和向后越界.
            self._i_step = max(0, min(value, self.n_steps - 1))
            self.query_one(VerticalScroll).scroll_to(y=0, animate=False)
            self.update_content()

    def compose(self) -> ComposeResult:
        """构建 Header、主内容滚动区、确认区和 Footer."""
        yield Header()
        with Container(id="main"):
            with VerticalScroll():
                yield Vertical(id="content")
            yield self.confirmation_container
        yield Footer()

    def on_mount(self) -> None:
        """应用挂载后初始化状态、启动标题刷新和 Agent 后台线程."""
        self.agent_state = "RUNNING"
        self.update_content()

        # 每 1/8 秒刷新一次标题, 使 spinner 动画和费用显示保持更新.
        self.set_interval(1 / 8, self._update_headers)

        # Agent 运行可能包含网络请求和命令执行, 放在 daemon 线程中避免阻塞 UI.
        threading.Thread(
            target=lambda: self.agent.run(self.agent_task), daemon=True
        ).start()

    # --- 事件处理 ---

    def on_message_added(self) -> None:
        """收到新 Agent 消息后更新页面数量和内容."""
        vs = self.query_one(VerticalScroll)

        # 如果用户原本在最后一步且没有明显向上滚动, 就继续自动跟随最新消息.
        auto_follow = self.i_step == self.n_steps - 1 and vs.scroll_target_y <= 1
        self.n_steps = len(_messages_to_steps(self.agent.messages))
        self.update_content()
        if auto_follow:
            self.action_last_step()

    def on_log_message_emitted(self, record: logging.LogRecord) -> None:
        """将 warning 及更高级别日志显示为 Textual 通知."""
        if record.levelno >= logging.WARNING:
            self.notify(
                f"[{record.levelname}] {record.getMessage()}", severity="warning"
            )

    def on_unmount(self) -> None:
        """应用关闭时移除日志处理器, 避免重复注册和资源泄漏."""
        if hasattr(self, "log_handler"):
            logging.getLogger().removeHandler(self.log_handler)

    def on_agent_finished(self, exit_status: str, result: str):
        """接收 Agent 完成事件并保存状态、结果."""
        self.agent_state = "STOPPED"
        self.notify(f"Agent finished with status: {exit_status}")
        self.exit_status = exit_status
        self.result = result
        self.update_content()

    # --- UI 更新逻辑 ---

    def update_content(self) -> None:
        """根据当前步骤消息重建主内容区域和确认窗口状态."""
        container = self.query_one("#content", Vertical)
        container.remove_children()
        items = _messages_to_steps(self.agent.messages)

        if not items:
            # Agent 还没有消息时显示等待提示.
            container.mount(Static("Waiting for agent to start..."))
            return

        # 只渲染当前步骤的消息, 步骤切换时通过 i_step 再次调用本方法.
        for message in items[self.i_step]:
            # API 消息 content 可能是字符串, 也可能是文本内容块列表.
            if isinstance(message["content"], list):
                content_str = "\n".join([item["text"] for item in message["content"]])
            else:
                content_str = str(message["content"])

            message_container = Vertical(classes="message-container")
            container.mount(message_container)

            # 将 assistant 标题显示为 micro-swe-agent, 其他角色保持原名.
            role = message["role"].replace("assistant", "micro-swe-agent")
            message_container.mount(Static(role.upper(), classes="message-header"))
            message_container.mount(
                Static(Text(content_str, no_wrap=False), classes="message-content")
            )

        # 有待确认动作时进入等待确认状态, 并只在最后一步显示确认容器.
        if self.confirmation_container._pending_action is not None:
            self.agent_state = "AWAITING_CONFIRMATION"
        self.confirmation_container.display = (
            self.confirmation_container._pending_action is not None
            and self.i_step == len(items) - 1
        )
        if self.confirmation_container.display:
            self.confirmation_container.focus()

        # 刷新标题、费用和 Textual 组件.
        self._update_headers()
        self.refresh()

    def _update_headers(self) -> None:
        """更新标题中的步骤、状态、spinner 和累计费用."""
        status_text = self.agent_state
        if self.agent_state == "RUNNING":
            spinner_frame = str(self._spinner.render(time.time())).strip()
            status_text = f"{self.agent_state} {spinner_frame}"
        self.title = f"Step {self.i_step + 1}/{self.n_steps} - {status_text} - Cost: ${self.agent.model.cost:.2f}"
        try:
            self.query_one("Header").set_class(self.agent_state == "RUNNING", "running")
        except NoMatches:
            # 应用关闭阶段 Header 可能已经卸载, 此时忽略找不到组件的异常.
            pass

    # --- Textual 快捷键动作 ---

    def action_yolo(self):
        """切换到 yolo 模式并完成当前确认."""
        self.agent.config.mode = "yolo"
        self.confirmation_container._complete_confirmation(None)
        self.notify("YOLO mode enabled - actions will execute immediately")

    def action_confirm(self):
        """切换到 confirm 模式."""
        self.agent.config.mode = "confirm"
        self.notify("Confirm mode enabled - actions will require confirmation")

    def action_next_step(self) -> None:
        """显示下一步."""
        self.i_step += 1

    def action_previous_step(self) -> None:
        """显示上一步."""
        self.i_step -= 1

    def action_first_step(self) -> None:
        """跳转到第一步."""
        self.i_step = 0

    def action_last_step(self) -> None:
        """跳转到最后一步."""
        self.i_step = self.n_steps - 1

    def action_scroll_down(self) -> None:
        """向下滚动当前步骤内容."""
        vs = self.query_one(VerticalScroll)
        vs.scroll_to(y=vs.scroll_target_y + 15)

    def action_scroll_up(self) -> None:
        """向上滚动当前步骤内容."""
        vs = self.query_one(VerticalScroll)
        vs.scroll_to(y=vs.scroll_target_y - 15)
