"""配置优先级：环境变量必须能覆盖 config/settings.yaml 的默认值。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _run(expression: str, environment: dict[str, str]) -> str:
    result = subprocess.run(
        [sys.executable, "-c", f"from config.settings import settings; {expression}"],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_environment_overrides_yaml_defaults() -> None:
    environment = os.environ.copy()
    environment["DATABASE__HOST"] = "db-from-env.invalid"
    environment["HIVE__TIMEOUT_SECONDS"] = "123"

    output = _run("print(settings.database.host, settings.hive.timeout_seconds)", environment)

    assert output == "db-from-env.invalid 123"


def test_yaml_still_supplies_defaults_for_unset_values() -> None:
    environment = os.environ.copy()
    environment.pop("REDIS__HOST", None)

    output = _run("print(settings.redis.host)", environment)

    assert output == "localhost"
