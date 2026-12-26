"""基础 Agent 实现.

DefaultAgent 负责完成模型驱动代码代理的核心循环: 请求模型、解析 Shell 动作、
执行命令、记录观察结果, 并在模型输出最终标记或达到限制时结束任务.
"""

import os  # 将宿主机环境变量提供给 Jinja2 模板.
import platform  # 获取当前操作系统和机器信息, 用于模板渲染.
import re  # 从模型回答中提取 bash 代码块.
import subprocess  # 识别本地子进程超时异常.
from collections.abc import Callable  # 标注可调用的配置类类型.
from dataclasses import asdict, dataclass  # 定义配置类并将配置转换为字典.

from jinja2 import Template  # 渲染系统提示词和任务模板.

from microsweagent import Environment, Model  # Agent 使用的执行环境和模型接口.


@dataclass
class AgentConfig:
    """基础 Agent 的运行配置."""

    # 最低限度的系统提示词, 规定模型扮演的角色.
    # 示例: "You are a helpful coding agent.".
    system_template: str = "You are a helpful assistant that can do anything."

    # 任务提示词模板, {{task}} 会被替换为用户实际输入的任务.
    # 模型被要求只返回一个 bash 代码块, 便于 parse_action() 可靠提取动作.
    # 示例渲染结果: "Your task: 修复测试. ...".
    instance_template: str = (
        "Your task: {{task}}. Please reply with a single shell command in triple backticks. "
        "To finish, the first line of the output of the shell command must be 'MICRO_SWE_AGENT_FINAL_OUTPUT'."
    )

    # 命令超时时发送给模型的提示词模板.
    # action 和 output 是模板变量, 分别表示超时命令和已有输出.
    timeout_template: str = (
        "The last command <command>{{action['action']}}</command> timed out and has been killed.\n"
        "The output of the command was:\n <output>\n{{output}}\n</output>\n"
        "Please try another command and make sure to avoid those requiring interactive input."
    )

    # 模型返回格式不正确时使用的提示词.
    # 重新把错误作为 user 消息加入历史, 让模型有机会修正格式并继续任务.
    format_error_template: str = (
        "Please always provide EXACTLY ONE action in triple backticks."
    )

    # 将执行结果包装成下一轮模型可读的观察消息.
    # 例如 output="pytest failed" 时, 结果可能是 "Observation: pytest failed".
    action_observation_template: str = "Observation: {{output}}"

    # 最大模型调用步数; 0 表示不启用步数限制.
    # 示例: step_limit=20 表示达到 20 次模型调用后停止.
    step_limit: int = 0

    # 最大模型费用; 0 表示不启用费用限制.
    # 示例: cost_limit=3.0 表示模型累计费用达到 3 美元时停止.
    cost_limit: float = 3.0


class NonTerminatingException(Exception):
    """表示可以反馈给模型并继续执行的异常."""


class FormatError(NonTerminatingException):
    """表示模型输出没有符合要求的动作格式."""


class ExecutionTimeoutError(NonTerminatingException):
    """表示执行环境中的命令超时."""


class TerminatingException(Exception):
    """表示应该终止当前 Agent 任务的异常."""


class Submitted(TerminatingException):
    """表示模型已经声明任务完成, 并提供最终结果."""


class LimitsExceeded(TerminatingException):
    """表示 Agent 达到了步数或费用限制."""


class DefaultAgent:
    """协调模型、消息历史和命令执行环境的基础 Agent."""

    def __init__(
        self,
        model: Model,
        env: Environment,
        *,
        config_class: Callable = AgentConfig,
        **kwargs,
    ):
        """创建 Agent 对象.

        Args:
            model: 模型对象, 例如 LitellmModel, 必须提供 query()、cost 和 n_calls.
            env: 执行环境, 例如 LocalEnvironment 或 DockerEnvironment, 必须提供 execute().
            config_class: 配置类, 默认是 AgentConfig; 交互 Agent 会传入子类.
            **kwargs: 配置字段, 例如 system_template、step_limit 和 cost_limit.

        使用 config_class 的原因是让基础循环可以被不同 Agent 复用, 同时允许子类
        通过继承 AgentConfig 增加 mode、whitelist_actions 等交互配置.
        """
        # 通过配置类解析关键字参数.
        # 示例: kwargs={"step_limit": 20} 后, self.config.step_limit == 20.
        self.config = config_class(**kwargs)

        # 消息历史按 API 常见格式保存, 每条消息包含 role 和 content.
        # 初始为空, run() 开始时会加入 system 和 user 消息.
        self.messages: list[dict] = []

        # 保存模型和环境, 使后续 query() 和 execute_action() 能访问它们.
        self.model = model
        self.env = env

    def render_template(self, template: str, **kwargs) -> str:
        """使用 Agent、环境、模型、系统和宿主机变量渲染 Jinja2 模板.

        Args:
            template: 模板文本, 例如 "任务: {{task}}, 系统: {{system_template}}".
            **kwargs: 本次渲染临时变量, 例如 task="修复测试".

        Returns:
            渲染后的字符串.

        模板上下文由系统配置、环境配置、模型配置、平台信息、显式 kwargs 和宿主机
        环境变量共同提供. 调用方应避免这些来源出现同名键, 因为它们会以多个关键字
        参数展开, 重复键可能导致 Python 抛出重复参数错误.
        """
        # 将不同来源的配置转换成一个模板上下文字典.
        # 例如 cs 可能包含 step_limit、cwd、model_name、system 等字段.
        cs = (
            asdict(self.config)
            | asdict(self.env.config)
            | asdict(self.model.config)
            | platform.uname()._asdict()
        )

        # 将任务变量、配置和宿主机环境变量展开为模板关键字参数.
        # 这些来源应避免使用相同键名, 否则重复展开可能导致调用错误.
        return Template(template).render(**kwargs, **cs, **os.environ)

    def add_message(self, role: str, content: str):
        """向消息历史追加一条消息.

        Args:
            role: 消息角色, 例如 "system"、"user" 或 "assistant".
            content: 消息文本, 例如模型回答或命令执行观察结果.
        """
        # 保持 role/content 的通用消息结构, 方便直接传给模型 API.
        self.messages.append({"role": role, "content": content})

    def run(self, task: str) -> tuple[str, str]:
        """循环执行 Agent, 直到任务完成或出现终止异常.

        Args:
            task: 用户任务, 例如 "修复当前项目的测试失败".

        Returns:
            二元组: 退出状态和最终消息. 例如 ("Submitted", "补丁内容"),
            或 ("LimitsExceeded", "").

        为什么区分两类异常:
            NonTerminatingException 会被写入消息历史, 让模型修正后继续;
            TerminatingException 会结束任务并返回状态, 避免无限循环.
        """
        # 每次运行都清空旧历史, 确保一个 Agent 对象重新运行任务时不会混入旧对话.
        self.messages = []

        # 第一条消息规定系统行为, 第二条消息通过模板提供具体任务.
        self.add_message("system", self.config.system_template)
        self.add_message(
            "user", self.render_template(self.config.instance_template, task=task)
        )

        # 持续执行 step, 直到捕获到终止异常并返回.
        while True:
            try:
                self.step()
            except NonTerminatingException as e:
                # 将格式错误或超时说明作为 user 消息反馈给模型, 允许下一轮修复.
                self.add_message("user", str(e))
            except TerminatingException as e:
                # 终止异常也记录到历史, 然后返回异常类名和消息.
                self.add_message("user", str(e))
                return type(e).__name__, str(e)

    def step(self) -> dict:
        """执行一轮模型请求、动作执行和观察结果记录."""
        # 将 query() 与 get_observation() 串起来, 保持单轮流程清晰.
        return self.get_observation(self.query())

    def query(self) -> dict:
        """检查限制、请求模型并记录 assistant 消息.

        Returns:
            模型返回的字典, 例如 {"content": "bash 命令代码块: pytest -q"}.
        """
        # 只有大于 0 的限制才启用检查; 0 表示不限制.
        # 使用 <= 是为了在真正发起下一次模型请求前阻止超限调用.
        if (
            0 < self.config.step_limit <= self.model.n_calls
            or 0 < self.config.cost_limit <= self.model.cost
        ):
            raise LimitsExceeded()

        # 请求模型, 模型对象负责具体 provider、重试和费用统计.
        response = self.model.query(self.messages)

        # 将模型回答保存为 assistant 消息, 使下一轮模型能看到自己的上一条回答.
        self.add_message("assistant", response["content"])
        return response

    def get_observation(self, response: dict) -> dict:
        """解析模型动作、执行命令并把结果加入消息历史.

        Args:
            response: 模型响应字典, 例如 {"content": "bash 命令代码块: git status"}.

        Returns:
            执行环境返回的结果字典, 例如 {"output": "...", "returncode": 0}.
        """
        # 先从模型文本提取命令, 再交给执行环境运行.
        output = self.execute_action(self.parse_action(response))

        # 将执行结果渲染成模型下一轮能理解的观察消息.
        observation = self.render_template(
            self.config.action_observation_template, output=output
        )
        self.add_message("user", observation)
        return output

    def parse_action(self, response: dict) -> dict:
        """从模型回答中提取唯一的 bash 代码块.

        Args:
            response: 包含 content 字段的模型响应字典.

        Returns:
            包含 action 和原始响应字段的字典, 例如
            {"action": "pytest -q", "content": "..."}.

        如果没有代码块或出现多个代码块, 会抛出 FormatError. 严格要求一个动作,
        是为了避免 Agent 在一轮中执行模型没有明确选择的多个命令.
        """
        # 正则要求代码块语言标记为 bash, 并捕获其中的多行命令.
        # re.DOTALL 让 . 可以匹配换行, 支持多行 Shell 命令.
        actions = re.findall(r"```bash\n(.*?)\n```", response["content"], re.DOTALL)
        if len(actions) == 1:
            # strip() 去掉代码块首尾空白, 再保留原响应字段供后续逻辑使用.
            return {"action": actions[0].strip(), **response}

        # 把提取到的动作列表渲染进错误提示, 反馈给模型重新生成格式正确的回答.
        raise FormatError(
            self.render_template(self.config.format_error_template, actions=actions)
        )

    def execute_action(self, action: dict) -> dict:
        """在执行环境中运行动作, 并将超时转换为 Agent 可处理的异常.

        Args:
            action: parse_action() 返回的动作字典, 例如 {"action": "pytest -q"}.

        Returns:
            执行环境返回的结果字典. 若命令超时, 则抛出 ExecutionTimeoutError.
        """
        try:
            # 环境负责真正执行命令; 不同环境可以使用本地、Docker 或其他后端.
            output = self.env.execute(action["action"])
        except subprocess.TimeoutExpired as e:
            # 本地 subprocess 可能把输出以 bytes 放在 e.output 中, 存在时先解码.
            output = e.output.decode("utf-8", errors="replace") if e.output else ""
            raise ExecutionTimeoutError(
                self.render_template(
                    self.config.timeout_template, action=action, output=output
                )
            )
        except TimeoutError:
            # 其他环境可能抛出内置 TimeoutError, 统一转换为 Agent 异常.
            raise ExecutionTimeoutError(
                self.render_template(
                    self.config.timeout_template, action=action, output=""
                )
            )

        # 命令成功返回后检查是否包含最终输出标记.
        self.has_finished(output)
        return output

    def has_finished(self, output: dict[str, str | int]):
        """检测命令输出中的最终标记, 并在任务完成时抛出 Submitted."""
        # 只检查去除前导空白后的第一行, 避免普通日志中偶然出现标记导致提前结束.
        lines = output.get("output", "").lstrip().splitlines()
        if lines and lines[0].strip() == "MICRO_SWE_AGENT_FINAL_OUTPUT":
            # 标记之后的内容就是最终结果, 使用终止异常跳出 run() 循环.
            raise Submitted("\n".join(lines[1:]))
