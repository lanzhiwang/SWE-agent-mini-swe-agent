"""micro-SWE-agent 的 Agent 实现集合.

本包提供基础 Agent、命令行交互 Agent 和 Textual 图形化终端 Agent:

- DefaultAgent: 负责模型请求、动作解析、命令执行和结束判断;

- InteractiveAgent: 在基础 Agent 上增加人工确认、手动命令和模式切换;

- TextualAgent/AgentApp: 使用 Textual 提供可视化消息、步骤浏览和确认界面.

不同 Agent 复用相同的模型和执行环境接口, 使用户可以在不改变核心任务流程的
情况下选择不同的交互方式.
"""
