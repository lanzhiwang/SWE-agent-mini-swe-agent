# Agent 实现

`agents` 目录负责协调模型、执行环境和用户交互. Agent 的基本流程是:

1. 将系统提示词和任务描述加入消息历史;

2. 请求模型生成一个 Shell 动作;

3. 解析模型返回的动作并在执行环境中运行;

4. 把命令输出作为观察结果加入消息历史;

5. 重复执行, 直到任务完成或达到限制.

## 文件说明

* `default.py` - 最小的基础 Agent 实现.

  负责消息历史、模型请求、动作解析、命令执行、超时处理和最终结果判断.

* `interactive.py` - 在 `default.py` 基础上增加人工参与功能.

  支持 human、confirm 和 yolo 三种模式, 并允许用户确认、拒绝或手动输入动作.

* `interactive_textual.py` - 使用 Textual 构建交互式终端界面.

  支持步骤浏览、日志通知、状态显示和可视化的动作确认窗口.

* `__init__.py` - 说明本包提供的 Agent 类型和它们之间的职责关系.

## 配置示例

基础 Agent 配置可以类似下面这样:

```python
{
    "system_template": "你是一个代码修复代理",
    "instance_template": "请解决以下任务: {{task}}",
    "step_limit": 20,
    "cost_limit": 3.0,
}
```

交互 Agent 还可以增加:

```python
{
    "mode": "confirm",
    "whitelist_actions": ["git status", "pytest.*"],
}
```

* `confirm` 模式会对没有匹配白名单的模型动作请求确认;

* `yolo` 模式直接执行模型动作;

* `human` 模式由用户直接提供动作, 不请求模型生成动作.
