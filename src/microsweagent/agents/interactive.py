"""带人工参与功能的 Agent.

InteractiveAgent 在 DefaultAgent 基础上增加三种模式:

- human: 用户直接输入命令;
- confirm: 模型动作在未匹配白名单时请求用户确认;
- yolo: 模型动作直接执行, 不进行确认.
"""

import re  # 使用正则匹配白名单动作.
from dataclasses import dataclass, field  # 定义交互 Agent 配置.
from typing import Literal  # 限制 mode 只能取预定义字符串.

from prompt_toolkit.history import FileHistory  # 保存交互输入历史.
from prompt_toolkit.shortcuts import PromptSession  # 读取用户命令和确认信息.
from rich.console import Console  # 输出带颜色的交互提示.
from rich.rule import Rule  # 在每个步骤之间显示分隔线.

from microsweagent import global_config_dir  # 获取全局配置目录.
from microsweagent.agents.default import (
    AgentConfig,  # 复用基础 Agent 配置字段.
    DefaultAgent,  # 复用基础模型请求和命令执行循环.
    LimitsExceeded,  # 处理步数或费用限制.
    NonTerminatingException,  # 将用户中断作为可继续的反馈.
    Submitted,  # 处理 Agent 请求结束任务的状态.
)

# 关闭 Rich 的自动高亮, 避免模型输出中的字符被误解释为 Rich 标记.
console = Console(highlight=False)

# 保存交互 Agent 的输入历史, 例如用户输入过的命令或反馈可以通过方向键找回.
prompt_session = PromptSession(
    history=FileHistory(global_config_dir / "interactive_history.txt")
)


@dataclass
class InteractiveAgentConfig(AgentConfig):
    """交互 Agent 在基础配置上增加的配置项."""

    # 当前交互模式:
    # human 由用户输入命令, confirm 对模型动作确认, yolo 直接执行模型动作.
    mode: Literal["human", "confirm", "yolo"] = "confirm"
    """是否对模型动作请求确认. """

    # 永不请求确认的动作正则表达式列表.
    # 示例:  ["git status", "pytest.*"].
    whitelist_actions: list[str] = field(default_factory=list)
    """匹配这些正则表达式的动作不需要确认. """


class InteractiveAgent(DefaultAgent):
    """提供命令确认、手动输入和交互模式切换的 Agent."""

    # 用户可以在输入提示中使用这些快捷命令切换模式.
    # /u -> human, /c -> confirm, /y -> yolo.
    _MODE_COMMANDS_MAPPING = {"/u": "human", "/c": "confirm", "/y": "yolo"}

    def __init__(self, *args, **kwargs):
        """使用 InteractiveAgentConfig 初始化基础 Agent."""
        # 强制使用交互配置类, 同时保留 DefaultAgent 的 model、env 和其他参数.
        super().__init__(*args, config_class=InteractiveAgentConfig, **kwargs)

        # 记录最近一次用户确认时的费用, 供后续交互扩展使用.
        self.cost_last_confirmed = 0.0

    def add_message(self, role: str, content: str):
        """保存消息并将其显示在终端中.

        Args:
            role: 消息角色, 例如 assistant 或 user.
            content: 消息文本, 例如模型动作或命令输出.
        """
        # 先执行父类逻辑, 确保消息进入 Agent 历史, 再显示到终端.
        super().add_message(role, content)

        if role == "assistant":
            # assistant 消息旁显示当前步骤和模型累计费用, 方便用户观察消耗.
            console.print(
                f"\n[red][bold]micro-swe-agent[/bold] (step [bold]{self.model.n_calls}[/bold], [bold]${self.model.cost:.2f}[/bold]):[/red]\n",
                end="",
                highlight=False,
            )
        else:
            # 其他角色以绿色标题显示, 例如 User 或 System.
            console.print(
                f"\n[bold green]{role.capitalize()}[/bold green]:\n",
                end="",
                highlight=False,
            )

        # markup=False 防止模型回答中的方括号被当作 Rich 标记解析.
        console.print(content, highlight=False, markup=False)

    def query(self) -> dict:
        """根据当前模式读取用户命令或请求模型回答."""
        # human 模式下不调用模型, 直接让用户输入命令.
        if self.config.mode == "human":
            match command := self._prompt_and_handle_special(
                "[bold yellow]>[/bold yellow] "
            ):
                case "/y" | "/c":  # 切换模式后继续走父类逻辑, 请求模型生成下一步动作.
                    pass
                case _:
                    # 把用户命令包装成基础 Agent 能识别的 bash 代码块.
                    return {"content": f"\n```bash\n{command}\n```"}

        try:
            # 请求模型时显示等待状态, 避免用户误以为程序无响应.
            with console.status("Waiting for the LM to respond..."):
                return super().query()
        except LimitsExceeded:
            # 允许用户在交互过程中调整限制, 然后重试当前查询.
            console.print(
                f"Limits exceeded. Limits: {self.config.step_limit} steps, ${self.config.cost_limit}.\n"
                f"Current spend: {self.model.n_calls} steps, ${self.model.cost:.2f}."
            )
            self.config.step_limit = int(input("New step limit: "))
            self.config.cost_limit = float(input("New cost limit: "))
            return super().query()

    def step(self) -> dict:
        """显示步骤分隔线, 并将用户中断转换成可反馈给模型的异常."""
        try:
            console.print(Rule())
            return super().step()
        except KeyboardInterrupt:
            # Ctrl+C 不直接终止整个 Agent, 而是允许用户输入评论或命令.
            interruption_message = self._prompt_and_handle_special(
                "\n\n[bold yellow]Interrupted.[/bold yellow] "
                "[green]Type a comment/command[/green] (/h for available commands)"
                "\n[bold yellow]>[/bold yellow] "
            ).strip()
            if (
                not interruption_message
                or interruption_message in self._MODE_COMMANDS_MAPPING
            ):
                # 空输入或单纯模式切换不提供有意义的反馈, 使用固定说明.
                interruption_message = "Temporary interruption caught."
            raise NonTerminatingException(
                f"Interrupted by user: {interruption_message}"
            )

    def execute_action(self, action: dict) -> dict:
        """在执行模型动作前根据模式和白名单请求确认."""
        # confirm 模式下, should_ask_confirmation() 会检查动作是否匹配白名单.
        if self.should_ask_confirmation(action["action"]):
            self.ask_confirmation()
        return super().execute_action(action)

    def should_ask_confirmation(self, action: str) -> bool:
        """判断某个动作是否需要用户确认.

        Args:
            action: Shell 动作, 例如 "rm -rf build" 或 "pytest -q".

        Returns:
            confirm 模式下, 如果动作不匹配任何白名单正则, 则返回 True; 其他情况返回 False.
        """
        return self.config.mode == "confirm" and not any(
            re.match(r, action) for r in self.config.whitelist_actions
        )

    def ask_confirmation(self) -> None:
        """显示确认提示, 并根据用户输入确认、拒绝或切换模式."""
        prompt = (
            "[bold yellow]Execute?[/bold yellow] [green][bold]Enter[/bold] to confirm[/green], "
            "or [green]Type a comment/command[/green] (/h for available commands)\n"
            "[bold yellow]>[/bold yellow] "
        )
        match user_input := self._prompt_and_handle_special(prompt).strip():
            case "" | "/y":
                # 空输入或 /y 表示确认, 继续执行动作.
                pass
            case "/u":
                # /u 跳过当前动作并切换到 human 模式.
                raise NonTerminatingException(
                    "Command not executed. Switching to human mode"
                )
            case _:
                # 其他输入视为拒绝原因, 反馈给模型而不执行命令.
                raise NonTerminatingException(
                    f"Command not executed. The user rejected your command with the following message: {user_input}"
                )

    def _prompt_and_handle_special(self, prompt: str) -> str:
        """读取用户输入, 并处理帮助和模式切换命令.

        Args:
            prompt: 显示给用户的 Rich 格式提示文本.

        Returns:
            用户的实际输入, 或模式切换命令本身.

        /h 会显示帮助后递归重新询问; /u、/c、/y 会更新当前模式并返回命令.
        递归调用的目的, 是让帮助和重复模式选择不会打断上层确认流程.
        """
        console.print(prompt, end="")
        user_input = prompt_session.prompt("")

        if user_input == "/h":
            # 显示当前模式和三个模式切换命令.
            console.print(
                f"Current mode: [bold green]{self.config.mode}[/bold green]\n"
                f"[bold green]/y[/bold green] to switch to [bold yellow]yolo[/bold yellow] mode (execute LM commands without confirmation)\n"
                f"[bold green]/c[/bold green] to switch to [bold yellow]confirmation[/bold yellow] mode (ask for confirmation before executing LM commands)\n"
                f"[bold green]/u[/bold green] to switch to [bold yellow]human[/bold yellow] mode (execute commands issued by the user)\n"
            )
            return self._prompt_and_handle_special(prompt)

        if user_input in self._MODE_COMMANDS_MAPPING:
            # 已经处于目标模式时重新询问, 避免把切换命令误当成动作.
            if self.config.mode == self._MODE_COMMANDS_MAPPING[user_input]:
                return self._prompt_and_handle_special(
                    f"[bold red]Already in {self.config.mode} mode.[/bold red]\n{prompt}"
                )

            # 更新配置中的模式, 后续 query/execute_action 会读取新值.
            self.config.mode = self._MODE_COMMANDS_MAPPING[user_input]
            console.print(
                f"Switched to [bold green]{self.config.mode}[/bold green] mode."
            )
            return user_input

        return user_input

    def has_finished(self, output: dict[str, str | int]):
        """处理基础 Agent 的 Submitted 状态, 并允许用户追加新任务."""
        try:
            return super().has_finished(output)
        except Submitted as e:
            # Agent 想结束时先让用户选择直接退出, 或输入新任务继续运行.
            console.print(
                "[bold green]Agent wants to finish.[/bold green] "
                "[green]Type a comment to give it a new task or press enter to quit.\n"
                "[bold yellow]>[/bold yellow] ",
                end="",
            )
            if new_task := self._prompt_and_handle_special("").strip():
                raise NonTerminatingException(f"The user added a new task: {new_task}")
            raise e
