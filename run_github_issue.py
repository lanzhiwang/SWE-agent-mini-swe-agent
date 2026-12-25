#!/usr/bin/env python3
"""从 GitHub Issue 启动一次 SWE-agent 任务.

这个脚本把"GitHub Issue 地址"转换成智能代理可以处理的问题描述,
然后准备 Docker 环境、克隆目标仓库并运行代理, 最后将代理生成的结果
保存到本地文件中.

python -m run_github_issue.py https://github.com/SWE-agent/test-repo/issues/1 这样执行命令, 代码是怎么执行的, 从哪里开始?

先注意: 你写的命令中 -m 的用法不正确:
python -m run_github_issue.py https://github.com/SWE-agent/test-repo/issues/1
-m 后面应该写模块名, 不能写 .py 后缀. 正确写法有两种.
方式一: 直接运行 Python 文件
在 mini-swe-agent 目录下执行:
python run_github_issue.py https://github.com/SWE-agent/test-repo/issues/1
如果系统中没有 python 命令, 则使用:
python3 run_github_issue.py https://github.com/SWE-agent/test-repo/issues/1
方式二: 以模块方式运行
仍然需要在包含 run_github_issue.py 的目录下执行:
python -m run_github_issue https://github.com/SWE-agent/test-repo/issues/1
注意这里是:
run_github_issue
而不是:
run_github_issue.py

---

一、Python 从哪里开始执行?
Python 运行文件时, 并不是从 main() 函数第一行开始, 而是先从文件顶部开始执行.
对于这个文件:
#!/usr/bin/env python3
首先会读取解释器声明和模块文档字符串.
然后执行导入:
import argparse
from pathlib import Path
import requests
import yaml
from agent import Agent, AgentConfig, DockerEnvironment
这些代码的作用是加载程序依赖:
- argparse: 解析命令行参数;
- Path: 处理文件路径;
- requests: 访问 GitHub API;
- yaml: 读取 YAML 配置;
- Agent: 运行智能代理;
- AgentConfig: 保存代理配置;
- DockerEnvironment: 创建 Docker 执行环境.
接下来, Python 会读取并定义两个函数:
def fetch_github_issue(issue_url: str) -> str:
def main():
这里要注意: 定义函数时, 函数体不会立即执行. Python 只是先把函数保存起来, 等待后面调用.
最后执行文件底部的判断:
if __name__ == "__main__":
    main()
当你直接执行这个文件时:
python run_github_issue.py ...
Python 会把:
__name__
设置成:
"__main__"
于是条件成立, 开始调用:
main()
所以, 这个程序真正的业务入口是:
main()
"""

import argparse  # 解析命令行参数, 例如脚本后面的 GitHub Issue URL.
from pathlib import Path  # 以跨平台的方式处理文件路径.

import requests  # 通过 HTTP 请求访问 GitHub API.
import yaml  # 读取 YAML 格式的代理配置文件.

from agent import Agent, AgentConfig, DockerEnvironment


def fetch_github_issue(issue_url: str) -> str:
    """根据 GitHub Issue 页面地址获取标题和正文, 并拼成问题描述.

    参数:
        issue_url: GitHub Issue 的网页地址. 例如:
            `https://github.com/psf/requests/issues/123`.

    返回:
        一个字符串, 格式类似:
        `GitHub Issue: 修复某个问题\\n\\nIssue 正文内容`.

    为什么单独封装这个函数:
        获取远程数据和主流程中的代理启动逻辑属于不同职责. 单独封装后,
        主函数只需要关心"拿到问题描述", 也便于今后单独测试或替换数据来源.
    """
    # GitHub 网页地址和 API 地址的路径结构基本一致:
    #   网页地址: https://github.com/组织名/仓库名/issues/编号
    #   API 地址:  https://api.github.com/repos/组织名/仓库名/issues/编号
    #
    # 例如:
    #   issue_url = "https://github.com/psf/requests/issues/123"
    #   api_url   = "https://api.github.com/repos/psf/requests/issues/123"
    #
    # 先替换域名, 再保留 /issues/ 路径, 使 requests.get 能访问 GitHub API.
    # 当前的第二个 replace 是等值替换, 实际不会改变字符串; 保留它可以直观
    # 地表达 API 路径中需要使用 /issues/, 但如果以后扩展 URL 转换逻辑,
    # 应注意用更严谨的 URL 解析方式避免误替换路径中的普通文本.
    api_url = issue_url.replace("github.com", "api.github.com/repos").replace(
        "/issues/", "/issues/"
    )

    # 发起 GET 请求获取 Issue 的 JSON 数据.
    # response 是 requests.Response 对象; 例如 response.status_code 可能是 200,
    # response.json() 返回的字典可能包含 title、body、user、labels 等字段.
    # 这里直接调用 json() 是因为 GitHub Issue API 返回 JSON 格式的数据.
    response = requests.get(api_url)
    issue_data = response.json()

    # 从 API 返回的字典中读取 Issue 标题和正文.
    # title 示例: "Fix timeout handling"
    # body 示例: "Requests occasionally times out when ..."
    # GitHub 允许 Issue 没有正文, 此时 body 为 None; 使用 or "" 将其转换为空
    # 字符串, 避免下面的字符串拼接出现 None 或类型错误.
    title = issue_data["title"]
    body = issue_data["body"] or ""

    # 将标题和正文合并成代理可直接理解的问题描述.
    # 两个换行符用于把标题和正文分成两个段落, 提高提示文本的可读性.
    return f"GitHub Issue: {title}\n\n{body}"


def main():
    """解析参数、准备运行环境、执行代理并保存最终结果."""
    # 创建命令行参数解析器.
    # 这样用户可以通过 `python run_github_issue.py <issue_url>` 启动脚本,
    # 而不必修改源代码中的固定配置; description 会显示在 --help 输出中.
    parser = argparse.ArgumentParser(description="Run nano-SWE-agent on a GitHub issue")

    # 添加一个必填的位置参数 issue_url.
    # 例如:
    #   python run_github_issue.py https://github.com/psf/requests/issues/123
    # 解析后, args.issue_url 就是上面传入的完整字符串.
    parser.add_argument("issue_url", help="GitHub issue URL")

    # 将命令行参数解析为 Namespace 对象.
    # 例如 args 可能等价于: Namespace(issue_url="https://github.com/a/b/issues/1").
    args = parser.parse_args()

    # 目标仓库地址是 Issue URL 中 /issues/ 之前的部分.
    # 示例:
    #   args.issue_url = "https://github.com/psf/requests/issues/123"
    #   repo_url       = "https://github.com/psf/requests"
    # 这样做是因为 git clone 需要仓库地址, 而不需要 Issue 编号部分.
    repo_url = args.issue_url.split("/issues/")[0]

    # 获取 Issue 标题和正文, 作为代理要解决的问题描述.
    # 将结果提前保存到 problem_statement 变量, 可以让后面的 Agent 初始化
    # 与"如何从 GitHub 获取数据"的细节解耦.
    problem_statement = fetch_github_issue(args.issue_url)

    # 读取与本脚本同目录下的代理配置文件.
    # Path(__file__).parent 表示当前 Python 文件所在目录, 而不是用户运行
    # 命令时所在的目录, 因此从任意工作目录启动脚本都能找到配置文件.
    # 例如本文件位于 /test/mini-swe-agent/run_github_issue.py 时,
    # 配置路径就是 /test/mini-swe-agent/config/github_issue.yaml.
    config_path = Path(__file__).parent / "config" / "github_issue.yaml"
    config = yaml.safe_load(config_path.read_text())

    # 将 YAML 字典展开为 AgentConfig 的关键字参数.
    # 例如 config 可能包含:
    #   {"model": "...", "temperature": 0, "image": "python:3.11"}
    # 使用 **config 可以让配置文件决定 AgentConfig 的具体选项, 避免在代码中
    # 重复写死配置; safe_load 用于只解析 YAML 数据, 不执行其中的代码.
    agent_config = AgentConfig(**config)

    # 根据配置中的 Docker 镜像创建执行环境.
    # config["image"] 示例: "python:3.11" 或项目专用的镜像名.
    # 使用 DockerEnvironment 的原因是让代理在隔离且可复现的容器内修改、
    # 测试代码, 避免直接污染运行脚本的宿主机环境.
    env = DockerEnvironment(config["image"])

    # 创建代理对象, 并把三项核心输入传进去:
    #   agent_config       - 模型和运行行为配置;
    #   env                - 代理执行命令时使用的 Docker 环境;
    #   problem_statement  - 从 GitHub Issue 取得的待解决问题.
    # 先初始化 Agent 再克隆仓库, 是因为 Agent 需要绑定已经准备好的执行环境;
    # 仓库则在下面明确克隆到容器中的 /testbed 目录.
    agent = Agent(agent_config, env, problem_statement)

    # 向用户提示即将进行的操作.
    # /testbed 是容器中的固定工作目录, 统一目录名可以让代理配置和后续
    # 工具调用使用稳定路径, 不受宿主机当前目录影响.
    print(f"Cloning {repo_url} to /testbed...")

    # 在容器根目录 cwd="/" 下执行 git clone, 把目标仓库复制到 /testbed.
    # cwd 使用根目录是为了确保 /testbed 是 clone 的目标路径, 而不是把仓库
    # 克隆到某个未知的当前工作目录; f-string 则把示例中的 repo_url 动态传入.
    agent.env.execute(f"git clone {repo_url} /testbed", cwd="/")

    # 启动代理处理问题. Agent.run() 通常会让代理读取仓库、修改代码并运行
    # 测试, 最终返回一个字符串结果; 此结果可能是补丁内容或代理的最终答复,
    # 具体形式由 Agent 的实现和配置决定.
    result = agent.run()

    # 输出本次执行的结果和两个统计信息, 便于用户快速了解运行情况:
    #   result        - 代理最终生成的内容;
    #   agent.model.cost - 模型调用累计成本, 格式化为小数点后 4 位;
    #   agent.n_steps  - 代理执行过的步骤数量.
    print(f"\nFinal result: {result}")
    print(f"Total cost: ${agent.model.cost:.4f}")
    print(f"Total steps: {agent.n_steps}")

    # 把代理结果写入当前宿主机目录下的 patch.txt.
    # 使用 Path.write_text 而不是手动 open/close, 可以自动处理文件关闭;
    # 这里不使用 /testbed/patch.txt, 是因为希望结果留在启动脚本的本地目录,
    # 方便用户在容器结束后仍能查看和提交补丁.
    print("Saving patch to patch.txt...")
    Path("patch.txt").write_text(result)


# 只有直接执行本文件时才调用 main(); 被其他模块 import 时不会自动运行.
# 这是 Python 脚本常见的入口保护写法, 可以让 main 函数在测试或复用时被单独调用.
if __name__ == "__main__":
    main()
