# 配置文件

`config` 目录保存 micro-SWE-agent 的内置 YAML 配置和 Textual CSS 样式.
运行脚本会通过 `get_config_path()` 按优先级查找配置:

1. 命令行直接指定的路径;
2. `MSWEA_CONFIG_DIR` 指定的目录;
3. 当前包的 `config` 目录;
4. 当前包的 `config/extra` 目录.

## 配置文件说明

* `local.yaml` - `micro` 和 Textual 本地交互模式使用的配置.
  包含模型提示词、环境变量和交互 Agent 配置.

* `default.yaml` - 基础 `DefaultAgent` 使用的配置.
  适合最小的模型请求和本地命令执行流程.

* `github_issue.yaml` - GitHub Issue 运行脚本使用的配置.
  包含 Docker 镜像和 Issue 修复 Agent 的运行参数.

* `extra/swebench.yaml` - SWE-bench 评测使用的配置.
  包含 Docker 工作目录、超时时间、模型名称和批处理 Agent 提示词.

* `local2.tcss` - Textual 界面样式文件.
  定义消息容器、标题、确认提示和底部栏的布局与颜色.

## 常见配置项

```yaml
agent:
  step_limit: 20       # 最多执行的模型步骤数, 0 通常表示不限制
  cost_limit: 3.0      # 模型费用上限
  mode: confirm        # confirm 或 yolo 等交互模式

environment:
  image: "python:3.11"  # Docker 镜像
  cwd: "/testbed"       # 容器内默认工作目录
  timeout: 60            # 单条命令超时时间

model:
  model_name: "..."     # 模型名称
  model_kwargs:         # 传给模型调用的额外参数
    temperature: 0.0
```

提示词模板中的 `{{task}}`、`{{output}}` 等变量由 Agent 在运行时使用 Jinja2
替换. 将提示词放在 YAML 中的目的是让用户可以调整 Agent 行为, 而不必修改 Python
代码.
