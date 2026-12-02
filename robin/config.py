"""Project-local configuration helpers."""

import os
import re
from pathlib import Path

from robin.security import is_secret_env_name


ENV_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _strip_quotes(value):
    """处理 strip quotes 对应的逻辑。"""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _parse_env_line(line):
    """解析输入文本并返回结构化结果。"""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    if line.startswith("export "):
        line = line[len("export "):].strip()
    if "=" not in line:
        raise ValueError("invalid .env line: expected NAME=value")
    name, value = line.split("=", 1)
    name = name.strip()
    if not ENV_KEY_PATTERN.match(name):
        raise ValueError(f"invalid .env variable name: {name}")
    return name, _strip_quotes(value)


def find_project_env(start):
    """处理 find project env 对应的逻辑。"""
    current = Path(start).resolve()
    if current.is_file():
        current = current.parent
    for path in (current, *current.parents):
        env_path = path / ".env"
        if env_path.exists():
            return env_path
    return None


def load_project_env(start, override=True):
    """加载 load project env 需要的数据。"""
    env_path = find_project_env(start)
    if env_path is None:
        return {}
    loaded = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        parsed = _parse_env_line(line)
        if parsed is None:
            continue
        name, value = parsed
        loaded[name] = value
        if override or name not in os.environ:
            os.environ[name] = value
    return loaded


def provider_env(name, legacy_names=(), default=""):
    """处理 provider env 对应的逻辑。"""
    for env_name in (name, *legacy_names):
        value = os.environ.get(env_name)
        if value:
            return value
    return default


def user_config_dir():
    """用户配置不随工作区切换；ROBIN_HOME 可用于隔离安装和测试。"""
    return Path(os.environ.get("ROBIN_HOME") or Path.home() / ".robin").expanduser()


def _read_env(path):
    return dict(filter(None, (_parse_env_line(line) for line in path.read_text(encoding="utf-8").splitlines())))


def ensure_user_config():
    root = user_config_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    templates = {
        "config.env": "# User-wide model configuration. Project .env and shell variables take precedence.\n# ROBIN_PROVIDER=deepseek\n# ROBIN_DEEPSEEK_MODEL=your-model\n# ROBIN_DEEPSEEK_API_BASE=https://api.deepseek.com/anthropic\n",
        "auth.env": "# User-wide API keys. Keep this file private.\n# ROBIN_DEEPSEEK_API_KEY=your-key\n",
    }
    for name, text in templates.items():
        path = root / name
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
    return root


def load_user_config():
    root = ensure_user_config()
    loaded = {**_read_env(root / "config.env"), **_read_env(root / "auth.env")}
    for name, value in loaded.items():
        os.environ.setdefault(name, value)
    return loaded


def import_user_config(source):
    """显式迁移已有配置；只导入 Robin 及其兼容供应商变量，不复制业务环境。"""
    values = _read_env(Path(source).expanduser())
    values = {name: value for name, value in values.items()
              if name.startswith(("ROBIN_", "OPENAI_", "ANTHROPIC_", "DEEPSEEK_", "RIGHT_CODES_"))
              and name != "ROBIN_HOME" and value}
    root = ensure_user_config()
    for filename, secret in (("config.env", False), ("auth.env", True)):
        path = root / filename
        existing = _read_env(path)
        existing.update({name: value for name, value in values.items() if is_secret_env_name(name) == secret})
        # 排他创建临时文件，并原子替换，避免认证文件在写入时暴露或截断。
        import tempfile
        fd, temporary = tempfile.mkstemp(dir=root, prefix=".config-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                for name, value in sorted(existing.items()):
                    stream.write(f'{name}="{value}"\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return root
