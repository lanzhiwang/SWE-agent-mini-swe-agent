"""配置文件定位和加载工具.

本模块提供内置配置目录以及 get_config_path(). 运行脚本可以接受绝对路径、相对
路径或配置文件名, 而不需要每个脚本自行实现搜索顺序.
"""

import os  # 读取 MSWEA_CONFIG_DIR 环境变量.
from pathlib import Path  # 统一处理配置文件路径.

# 当前 config 包所在目录, 例如 /project/src/microsweagent/config.
# 内置 YAML 和 CSS 配置文件都以它作为查找基准.
builtin_config_dir = Path(__file__).parent


def get_config_path(config_spec: str | Path) -> Path:
    """按照固定优先级查找配置文件并返回实际路径.

    Args:
        config_spec: 配置文件名或路径, 例如 "local.yaml"、"extra/swebench.yaml"
            或 Path("/tmp/custom.yaml").

    Returns:
        第一个存在的配置文件路径.

    查找顺序是:
        1. 直接使用 config_spec;
        2. MSWEA_CONFIG_DIR 目录下的 config_spec;
        3. 包内置 config 目录下的 config_spec;
        4. 包内置 config/extra 目录下的 config_spec.

    这样既支持用户传入自定义配置, 也保留项目内置默认配置作为兜底.
    """
    # 候选路径列表示例: config_spec="local.yaml" 时, 会依次检查用户路径、
    # 环境变量目录、config/local.yaml 和 config/extra/local.yaml.
    candidates = [
        Path(config_spec),
        Path(os.getenv("MSWEA_CONFIG_DIR", ".")) / config_spec,
        builtin_config_dir / config_spec,
        builtin_config_dir / "extra" / config_spec,
    ]

    # 返回第一个存在的候选路径, 保证搜索顺序就是配置优先级.
    for candidate in candidates:
        if candidate.exists():
            return candidate

    # 全部候选都不存在时抛出异常, 并列出尝试过的路径, 方便用户排查配置问题.
    raise FileNotFoundError(
        f"Could not find config file for {config_spec} (tried: {candidates})"
    )


# 限制 from microsweagent.config import * 导出的公共名称, 隐藏内部实现细节.
__all__ = ["builtin_config_dir", "get_config_path"]
