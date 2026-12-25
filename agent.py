import asyncio
import re
import subprocess
from typing import Any, Protocol

import litellm
from jinja2 import Template
from pydantic import BaseModel
from swerex.deployment.docker import DockerDeployment
from swerex.runtime.abstract import Command as RexCommand
from tenacity import retry, stop_after_attempt, wait_exponential


class AgentConfig(BaseModel):
    system_template: str
    instance_template: str
    step_limit: int = 0
    cost_limit: float = 3.0
    model_name: str
    model_kwargs: dict[str, Any] = {}


class Model:
    """对语言模型调用进行简单封装, 并累计本次任务的调用费用.

    Agent 不直接调用 `litellm.completion()`, 而是通过这个类的 `query()`
    方法请求模型. 这样做可以把模型名称、模型参数、重试策略和费用统计集中
    在一个对象中管理, Agent 只需要关心"发送消息并获得文本回答".
    """

    def __init__(self, model_name: str, model_kwargs: dict[str, Any]):
        """保存模型调用所需的配置, 并初始化费用计数器.

        参数:
            model_name: 模型名称. 例如 `"claude-..."`、`"gpt-..."`,
                或 LiteLLM 支持的其他模型标识. 实际可用的名称取决于项目配置
                和 LiteLLM 的 provider 路由方式.
            model_kwargs: 传给 `litellm.completion()` 的额外参数字典. 例如:
                `{"temperature": 0.2, "max_tokens": 4096}`, 也可能包含
                provider、API 基础地址或其他模型特有选项.

        初始化后的对象示例:
            `model = Model("claude-...", {"temperature": 0})`
            `model.model_name == "claude-..."`
            `model.model_kwargs == {"temperature": 0}`
            `model.cost == 0.0`
        """
        # 保存模型名称, 而不是把模型名称写死在 query() 中.
        # 这样同一个 Model 类可以通过配置切换不同模型.
        self.model_name = model_name

        # 保存额外参数, query() 调用时会使用 **self.model_kwargs 展开.
        # 例如 {"temperature": 0.2} 会变成 temperature=0.2.
        self.model_kwargs = model_kwargs

        # 记录当前 Agent 任务累计产生的模型费用.
        # 初始值为 0.0, 第一次成功调用后再根据响应计算并累加; Agent.step()
        # 可以使用这个值与 config.cost_limit 比较, 防止无限消耗 API 费用.
        self.cost = 0.0

    # 使用 tenacity 自动重试模型请求:
    #   stop_after_attempt(5) - 最多尝试 5 次(包括第一次调用);
    #   wait_exponential(multiplier=1, min=4, max=10) - 失败后指数等待,
    #       等待时间至少 4 秒、最多 10 秒, 避免网络或服务暂时异常时立即密集重试.
    # 这里把重试装饰在 query() 外层, 是为了让每次模型请求都自动获得相同的
    # 容错行为, 而不需要在 Agent.step() 中重复编写 try/except 和计数逻辑.
    @retry(
        stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=4, max=10)
    )
    def query(self, messages: list[dict[str, str]]) -> str:
        """把对话历史发送给模型, 并返回模型生成的文本.

        参数:
            messages: 对话消息列表. 每条消息通常包含 `role` 和 `content`,
                例如:
                [
                    {"role": "system", "content": "你是代码修复代理"},
                    {"role": "user", "content": "请运行测试"},
                ].
                Agent 会在每轮执行前把完整的 `self.history` 传进来.

        返回:
            模型回答文本. 例如:
            `"请先运行测试\\n```bash\\npytest -q\\n```"`.

        为什么返回字符串:
            Agent 后续需要把模型回答交给 `parse_action()`, 从代码块中提取
            Shell 命令, 因此这里将底层响应对象转换为最终消息文本.
        """
        # 调用 LiteLLM 的统一 completion 接口.
        #   model=self.model_name: 使用初始化时配置的模型;
        #   messages=messages: 传入完整对话历史;
        #   **self.model_kwargs: 展开额外参数, 例如:
        #       {"temperature": 0, "max_tokens": 4096}
        #       等价于 temperature=0, max_tokens=4096.
        # 使用统一接口的原因是 Agent 不需要针对不同模型 provider 编写不同的
        # 调用代码, 模型切换主要通过 model_name 和配置参数完成.
        response: litellm.types.utils.ModelResponse = litellm.completion(  # type: ignore
            model=self.model_name, messages=messages, **self.model_kwargs
        )

        # 根据完整响应计算本次调用费用, 并累加到任务总费用中.
        # 例如第一次调用费用为 0.01, 第二次为 0.02, 则:
        #   第一次后 self.cost == 0.01
        #   第二次后 self.cost == 0.03
        # 必须在每次成功请求后累加, 才能让 Agent 的 cost_limit 真正覆盖整个
        # 多轮任务, 而不是只限制单次请求.
        self.cost += litellm.cost_calculator.completion_cost(response)

        # LiteLLM 响应通常包含 choices 列表; 这里取第一候选结果的消息正文.
        # 例如 response.choices[0].message.content 可能是:
        #   "```bash\\npytest -q\\n```"
        # Agent 需要纯文本来解析动作, 所以不把 response 对象整体返回.
        return response.choices[0].message.content  # type: ignore


class Environment(Protocol):
    """定义执行命令所需的最小接口.

    这里使用 `Protocol` 而不是具体的父类, 是为了采用结构化类型(鸭子类型):
    只要一个对象提供符合下面签名的 `execute` 方法, 就可以作为 Agent 的执行环境.
    因此, DockerEnvironment 和 LocalEnvironment 虽然没有显式继承这个 Protocol,
    也都可以传给 Agent.
    """

    def execute(self, command: str, cwd: str = "/testbed") -> str:
        """在环境中执行命令, 并返回包含标准输出、错误输出和退出码的字符串.

        参数:
            command: 要执行的 Shell 命令. 例如 `"pytest -q"` 或 `"git diff --cached"`.
            cwd: 执行命令时的当前工作目录, 默认是 `"/testbed"`, 也就是 Agent 通常操作的代码仓库目录.

        返回:
            命令执行结果字符串. 例如:
            `"stdout: all tests passed\\nstderr: \\nexit_code: 0"`.

        `...` 表示 Protocol 只规定接口, 不提供具体实现. 具体如何执行命令,
        由 DockerEnvironment 或 LocalEnvironment 分别实现.
        """
        ...


class DockerEnvironment:
    """在 Docker 容器中执行 Shell 命令的环境实现.

    使用 Docker 的主要原因是隔离 Agent 执行的命令. Agent 可能会修改代码、
    安装依赖或运行测试, 将这些操作放在容器中可以减少对宿主机文件和系统环境
    的影响, 也有助于为不同任务提供相对一致的运行环境.
    """

    def __init__(self, image: str):
        """根据 Docker 镜像创建并启动一个执行环境.

        参数:
            image: Docker 镜像名称. 例如 `"python:3.11"`, 或者项目自定义的 `"swe-agent:latest"`.

        `self.deployment` 保存容器部署对象, 后续执行命令时会通过它访问容器内
        的 runtime. 构造函数中立即启动容器, 是因为 Agent 创建完成后通常马上就
        需要调用 `execute`; 提前启动可以保证执行命令时环境已经准备好.
        """
        # 根据传入的镜像名称创建 Docker 部署对象.
        # 例如 image = "python:3.11" 时, 相当于准备使用 Python 3.11 镜像.
        self.deployment = DockerDeployment(image=image)

        # DockerDeployment 的 start() 是异步方法, 而当前构造函数是同步方法.
        # asyncio.run() 用来创建事件循环、等待异步启动完成并返回结果,
        # 这样调用者不需要自行管理异步事件循环.
        asyncio.run(self.deployment.start())

    def execute(self, command: str, cwd: str = "/testbed") -> str:
        """在 Docker 容器中执行命令并整理执行结果.

        参数:
            command: 要执行的命令. 例如 `"git status"`.
            cwd: 容器内的工作目录. 例如 `"/"` 表示容器根目录,
                `"/testbed"` 表示被测试的代码仓库目录.

        返回值示例:
            `command = "pwd"` 时, 可能返回:
            `"stdout: /testbed\\nstderr: \\nexit_code: 0"`.
        """
        # Docker runtime 的 execute() 是异步方法, 因此同样使用 asyncio.run()
        # 将一次异步命令执行转换成同步调用. 调用方只需要写:
        #     env.execute("pytest -q")
        # 不需要处理 async/await.
        output = asyncio.run(
            self.deployment.runtime.execute(
                # RexCommand 描述要执行的命令及其运行选项:
                #   command - 例如 "git clone https://... /testbed";
                #   shell=True - 通过 Shell 执行, 支持管道、&& 等 Shell 语法;
                #   check=False - 命令失败时不要由底层立即抛异常, 而是把退出码
                #                返回给上层, 让 Agent 能看到错误并决定下一步;
                #   cwd - 指定命令在容器内的哪个目录执行.
                RexCommand(command=command, shell=True, check=False, cwd=cwd)
            )
        )

        # 同时保留 stdout、stderr 和 exit_code, 而不是只返回标准输出.
        # 这样 Agent 可以区分"命令没有输出"和"命令执行失败", 并能读取编译器
        # 或测试框架写入 stderr 的错误信息.
        return f"stdout: {output.stdout}\\nstderr: {output.stderr}\\nexit_code: {output.exit_code}"


class LocalEnvironment:
    """直接在当前机器上执行 Shell 命令的环境实现.

    这是 DockerEnvironment 的本地版本: 接口相同, 但命令不会进入容器, 而是
    直接在当前 Python 进程所在的操作系统中执行. 保持相同的 execute() 方法签名,
    可以让 Agent 不必关心当前使用的是 Docker 还是本地环境.
    """

    def __init__(self):
        """初始化本地执行环境.

        本地环境没有需要提前启动的服务或对象, 因此构造函数使用 `pass`.
        保留显式构造函数是为了让 DockerEnvironment 和 LocalEnvironment 的使用方式
        保持一致, 调用者都可以写成 `env = ...Environment(...)`.
        """
        # 当前不需要初始化字段; pass 表示有意不执行任何操作.
        pass

    def execute(self, command: str, cwd: str = "/testbed") -> str:
        """在本地机器执行命令, 并返回统一格式的执行结果.

        参数:
            command: 要执行的 Shell 命令. 例如 `"git status"`.
            cwd: 命令的本地工作目录. 默认值仍为 `"/testbed"`, 与 Docker
                环境保持一致; 实际使用时该目录必须存在且可访问.

        返回值示例:
            `"stdout: On branch main\\nstderr: \\nexit_code: 0"`.

        为什么捕获 TimeoutExpired:
            某些命令可能等待用户输入或长时间不结束. 捕获这个异常并转换成
            项目自己的 TimeoutError, 可以让 Agent 上层统一处理 Docker 和本地
            环境中的超时情况.
        """
        try:
            # subprocess.run() 会等待命令执行结束并返回 CompletedProcess 对象.
            # 例如 command = "git status" 时, result 可能包含:
            #   result.stdout     - 标准输出文本;
            #   result.stderr     - 错误输出文本;
            #   result.returncode - 退出码, 通常 0 表示成功.
            result = subprocess.run(
                command,
                # 使用 Shell 执行命令, 使其支持 "&&"、管道等语法.
                # 例如 Agent 提交操作可能是 "git add -A && git diff --cached".
                shell=True,
                # 同时捕获 stdout 和 stderr, 而不是直接打印到当前终端,
                # 这样函数可以把完整结果返回给 Agent 作为下一轮观察信息.
                capture_output=True,
                # 以字符串形式返回输出, 避免调用方手动把 bytes 解码成文本.
                text=True,
                # 指定命令的当前目录; 相对路径和 Git 操作都会以此目录为基准.
                cwd=cwd,
                # 防止命令无限等待, 30 秒后 subprocess 会抛出 TimeoutExpired.
                timeout=30,
            )

            # 与 DockerEnvironment 使用完全相同的返回格式.
            # 统一格式的好处是 Agent 可以复用同一套错误处理和提示逻辑,
            # 不需要判断当前命令是在容器中还是本机执行.
            return f"stdout: {result.stdout}\\nstderr: {result.stderr}\\nexit_code: {result.returncode}"
        except subprocess.TimeoutExpired as e:
            # 将 subprocess 专有的异常转换成环境接口层使用的 TimeoutError.
            # `from e` 保留原始异常作为链路信息, 便于调试超时原因.
            raise TimeoutError from e


class Agent:
    """协调语言模型、执行环境和任务历史的代理对象.

    Agent 的一次工作循环可以概括为:

    1. 把已有的对话历史发送给语言模型;
    2. 读取模型返回的命令或 `submit` 动作;
    3. 在 Docker 或本地环境中执行动作;
    4. 把执行结果作为新的观察信息放回对话历史;
    5. 重复上述过程, 直到模型提交结果或达到步数/费用限制.

    这样设计可以把"思考"(Model)和"执行命令"(Environment)分开,
    Agent 只负责协调两者.
    """

    def __init__(self, config: AgentConfig, env: Environment, problem_statement: str):
        """初始化代理及其第一轮对话上下文.

        参数:
            config: AgentConfig 实例. 例如其中可能包含:
                `model_name="claude-..."`、`step_limit=20`、
                `cost_limit=3.0`、系统提示词模板等.
            env: 提供 `execute()` 方法的执行环境. 例如:
                `DockerEnvironment("python:3.11")` 或 `LocalEnvironment()`.
            problem_statement: 待解决的问题描述. 例如:
                `"GitHub Issue: 修复登录超时问题\\n\\nIssue 正文..."`.

        为什么在初始化时建立 history:
            语言模型通常需要看到系统规则、用户问题以及后续每轮的操作结果.
            先把系统消息和任务消息放入 history, 第一次调用 Model.query() 时就能
            获得完整上下文; 之后每一轮再继续追加 assistant 和 user 消息.
        """
        # 保存代理配置, 后续 step() 需要读取 step_limit 和 cost_limit 等限制.
        # 示例: self.config.step_limit == 20.
        self.config = config

        # 保存原始问题, 便于调试或后续扩展; 当前初始化流程主要通过
        # 渲染后的 instance_message 将问题传给模型.
        # 示例: self.problem_statement == "GitHub Issue: ...".
        self.problem_statement = problem_statement

        # 使用 Jinja2 将问题填充到实例提示词模板中.
        # 例如 config.instance_template 可能是:
        #   "请解决以下问题: \\n{{ problem_statement }}"
        # 渲染后 instance_message 可能是:
        #   "请解决以下问题: \\nGitHub Issue: 修复超时问题\\n\\n..."
        # 使用模板可以把固定的提示词格式与每个任务变化的内容分离.
        instance_message = Template(config.instance_template).render(
            problem_statement=problem_statement
        )

        # 打印系统提示词和任务提示词, 方便观察模型实际接收到的初始指令.
        # 这对调试模板变量是否替换成功、配置是否加载正确很有帮助.
        print(config.system_template)
        print(instance_message)

        # 初始化对话历史:
        #   role="system" - 规定模型的角色、规则和动作格式;
        #   role="user"   - 提供本次要解决的具体问题.
        # 例如:
        #   [
        #       {"role": "system", "content": "你是一个代码修复代理..."},
        #       {"role": "user", "content": "请修复 Issue #1..."},
        #   ]
        # 后续 step() 会继续追加 assistant 的模型回答和 user 的执行观察结果.
        self.history = [
            {"role": "system", "content": config.system_template},
            {"role": "user", "content": instance_message},
        ]

        # 根据配置创建模型封装对象.
        # Model 负责调用 litellm, 并记录累计费用; Agent 通过 self.model.query()
        # 获取模型回答, 而不需要直接处理具体的模型 API.
        self.model = Model(config.model_name, config.model_kwargs)

        # 保存执行环境. Agent 后续只调用统一的 self.env.execute(), 不必关心
        # 命令是在 Docker 容器还是本地机器中运行, 这正是 Environment Protocol
        # 带来的解耦效果.
        self.env = env

    @property
    def n_steps(self) -> int:
        """返回当前已经进行的对话步数.

        `history` 的初始内容有两条消息: system 和 user, 因此初始值为
        `2 // 2 == 1`. 每完成一轮 step(), 通常会追加一条 assistant 消息和
        一条 user 观察消息, 长度增加 2, 所以用 `len(history) // 2` 估算步数.

        例如:
            - 初始 history 长度为 2, n_steps 为 1;
            - 完成一轮后长度为 4, n_steps 为 2;
            - 完成两轮后长度为 6, n_steps 为 3.

        该属性使用 `@property`, 是为了让调用方像读取变量一样写
        `self.n_steps`, 而不需要显式调用 `self.n_steps()`.
        """
        return len(self.history) // 2

    def run(self) -> str:
        """循环执行代理步骤, 直到任务结束并返回最后一条观察信息.

        例如, step() 可能依次返回:

        1. (False, "```bash\\npytest -q\\n```", "测试失败...")
        2. (False, "```bash\\n...\\n```", "测试通过...")
        3. (True, "```\\nsubmit\\n```", "git diff ...")

        run() 只关心第一个返回值是否结束, 并在结束时返回最后的
        observation, 供 run_github_issue.py 保存到 patch.txt.
        """
        # 初始时任务尚未完成; 使用布尔变量控制循环是否继续.
        is_finished = False

        # 每次循环执行一轮"请求模型 → 执行动作 → 记录观察结果".
        # 直到 step() 返回 True, 例如模型提交结果, 或触发步数/费用限制.
        while not is_finished:
            # step() 返回三个值: 是否结束、模型原始回答、执行观察结果.
            # 这里用下划线忽略 response, 因为 run() 最终只需要最后的 observation.
            is_finished, _, observation = self.step()

        # 返回最后一次执行结果, 例如补丁内容、限制触发信息或错误信息.
        return observation

    def step(self) -> tuple[bool, str, str]:
        """执行代理的一轮工作.

        返回值是三元组:
            is_finished: `True` 表示代理应该停止, `False` 表示继续下一轮;
            response: 模型本轮返回的原始文本, 例如包含 Shell 命令的代码块;
            observation: 命令执行结果, 或没有正确动作/执行失败时的提示信息.

        一轮执行的顺序是:
            检查限制 → 请求模型 → 解析动作 → 执行动作 → 记录观察结果.
        """
        # 先检查最大步数, 避免代理无限循环或消耗过多资源.
        # 例如 n_steps=20 且 step_limit=20 时, 本轮直接结束并返回限制信息.
        # 注意: 当前代码使用 >= 判断, 因此如果 step_limit 配置为 0,
        # 第一次调用 step() 就会返回 step_limit_exceeded; 是否使用 0 作为
        # "不限制"的语义, 需要由配置和调用方另行保证.
        if self.n_steps >= self.config.step_limit:
            return True, "", "step_limit_exceeded"

        # 再检查模型累计费用, 防止 API 调用成本超过配置上限.
        # 例如 model.cost=2.95、cost_limit=3.0 时还可以继续, 达到或超过 3.0
        # 时就停止, 不再发送新的模型请求.
        if self.model.cost >= self.config.cost_limit:
            return True, "", "cost_limit_exceeded"

        # 把完整对话历史发送给模型, 获得本轮回答.
        # message 示例:
        #   "我先运行测试. \\n```bash\\npytest -q\\n```"
        message = self.model.query(self.history)

        # Model.query() 的类型声明已经是 str; 这里用断言再次确认, 避免后面的
        # 正则解析和 history 写入遇到 None 或其他类型导致更隐蔽的错误.
        assert isinstance(message, str)

        # 把模型原始回答打印到终端, 便于用户看到代理的决策过程.
        print(message)

        # 将模型回答追加到对话历史, role=assistant 表示这是模型说的话.
        # 下一轮请求模型时, 它可以看到自己之前给出的命令和说明.
        self.history.append({"role": "assistant", "content": message})

        # 从模型回答中提取第一个三反引号代码块中的内容, 作为待执行动作.
        # 例如 message 中有 ```bash\\npytest -q\\n```, action 就是 "pytest -q".
        action = self.parse_action(message)

        # 默认本轮还没有结束; 只有动作明确是 submit 时才设置为 True.
        is_done = False

        if action:
            # 有动作时, 在当前执行环境中运行它, 并得到 stdout/stderr/退出码等
            # 组成的 observation.
            observation = self.execute_action(action)

            # submit 是约定的结束信号, 而不是普通 Shell 命令.
            # execute_action() 会先把它转换成 git diff 命令, 收集最终补丁,
            # 然后这里把本轮标记为完成, 使 run() 退出循环.
            if action == "submit":
                is_done = True
        else:
            # 模型没有提供符合约定的三反引号代码块时, 不执行任何命令,
            # 而是把格式错误作为观察结果反馈给模型, 让模型在下一轮修正格式.
            observation = (
                "Please always provide exactly one action in triple backticks."
            )

        # 将执行结果作为新的 user 消息放回 history.
        # 这样下一轮模型不仅能看到自己的上一条回答, 还能看到命令实际产生的
        # 结果, 例如测试失败信息, 从而决定下一步操作.
        self.history.append({"role": "user", "content": observation})

        # 打印观察结果, 方便用户实时查看命令执行情况.
        print(observation)

        # 返回本轮完整信息, 供 run() 决定是否继续, 并保留 response 供调试或扩展.
        return is_done, message, observation

    @staticmethod
    def parse_action(message: str) -> str:
        """从模型文本中提取第一个三反引号代码块作为动作.

        参数:
            message: 模型返回的文本. 例如:
                "请运行测试: \\n```bash\\npytest -q\\n```".

        返回:
            代码块中的纯文本动作. 例如 "pytest -q".
            如果没有找到代码块, 则返回空字符串 "".

        为什么单独使用静态方法:
            解析动作只依赖传入的 message, 不需要访问 self.config、self.history
            或其他实例状态, 因此用 `@staticmethod` 表达这个独立的纯处理逻辑,
            也便于单独测试.
        """
        # 正则表达式分为几部分:
        #   ```                  - 匹配代码块开始的三反引号;
        #   [a-zA-Z]*            - 可选的语言标记, 如 bash、python;
        #   \\n        #                        - 要求语言标记后有换行;
        #   (.*?)                 - 非贪婪地捕获代码块正文;
        #   (?=\\n```|```)       - 在结束反引号之前停止;
        #   re.DOTALL            - 让 . 也能匹配换行符, 使多行命令可以被提取.
        #
        # 例如:
        #   message = "```bash\\npytest -q\\ngit status\\n```"
        #   match.group(1) == "pytest -q\\ngit status"
        # 使用第一个代码块是因为当前协议要求模型只提供一个动作.
        match = re.search(r"```[a-zA-Z]*\n(.*?)(?=\n```|```)", message, re.DOTALL)

        # match 存在表示找到了代码块; strip() 去掉动作首尾多余空白,
        # 避免把格式换行误传给 Shell.
        if match:
            return match.group(1).strip()

        # 没有代码块时返回空字符串, 由 step() 负责生成格式错误提示.
        return ""

    def execute_action(self, action: str) -> str:
        """执行解析出的动作, 并将结果转换成模型可读取的观察信息.

        参数:
            action: 解析出的动作. 例如 "pytest -q"、
                "git diff --stat" 或特殊动作 "submit".

        返回:
            环境执行结果字符串; 如果执行超时或抛出异常, 则返回对应的错误提示,
            而不是让整个 Agent 进程立即崩溃.
        """
        # submit 是 Agent 协议中的特殊动作, 不直接交给 Shell 执行.
        # 它被转换成: 暂存所有修改, 然后输出暂存区差异, 作为最终补丁内容.
        if action == "submit":
            action = "git add -A && git diff --cached"

        try:
            # 调用统一的环境接口执行动作.
            # strip() 删除输出首尾空白; 如果命令没有任何输出, 则返回明确提示,
            # 避免空字符串让模型无法判断命令是否执行过.
            return self.env.execute(action).strip() or "The command returned no output."
        except TimeoutError:
            # 将超时转换成模型能理解的提示, 让模型下一轮修改命令,
            # 而不是因为单条命令超时导致整个代理程序退出.
            return "The command timed out. Please change your command and make sure it doesn't require input."
        except Exception as e:
            # 捕获其他执行异常并反馈给模型, 使 Agent 有机会根据错误继续处理.
            # f-string 会把异常详情嵌入返回文本, 例如: "Error executing action: ...".
            return f"Error executing action: {e}"
