"""应用配置中心。

通过 Pydantic Settings 读取 .env 与 YAML，实现配置与逻辑分离。
环境分离：dev / staging / prod，通过 .env 与 settings.yaml 切换。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

_YAML_PATH = Path(__file__).resolve().parent / "settings.yaml"


class _YamlSettingsSource(PydanticBaseSettingsSource):
    """YAML defaults, ranked below environment variables and `.env`.

    pydantic-settings gives init arguments the highest priority, so passing the
    YAML document as constructor keywords used to make container environment
    variables ineffective. Supplying it as a source keeps YAML as defaults only.
    """

    def __init__(self, settings_cls: type[BaseSettings], path: Path = _YAML_PATH) -> None:
        super().__init__(settings_cls)
        self._path = path

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        # Values are loaded in bulk by __call__; the protocol still requires this.
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        if not self._path.exists():
            return {}
        data = yaml.safe_load(self._path.read_text(encoding="utf-8")) or {}
        return data if isinstance(data, dict) else {}


class DatabaseSettings(BaseSettings):
    """PostgreSQL 连接配置（业务库）。"""

    host: str = "localhost"
    port: int = 5432
    user: str = "ontology"
    password: str = "ontology"
    name: str = "ontology_agent"

    @property
    def url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"
        )


class MySQLSettings(BaseSettings):
    """本体表结构库 MySQL 连接配置（OAG 知识源，与业务 PG 库隔离）。"""

    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "root"
    password: str = "root"
    database: str = "ontology"  # 对象定义（业务表）库
    meta_database: str = "ontology_meta"  # 本体元数据（关系/逻辑/字段描述/表描述）库


class RedisSettings(BaseSettings):
    """Redis 连接配置（任务队列 / 结果缓存 / 会话）。"""

    host: str = "localhost"
    port: int = 6379
    db: int = 0

    @property
    def url(self) -> str:
        return f"redis://{self.host}:{self.port}/{self.db}"


class HiveSettings(BaseSettings):
    """Hive 集群连接配置（执行生成的 HiveSQL）。"""

    host: str = "localhost"
    port: int = 10000
    user: str = "hive"
    database: str = "default"
    timeout_seconds: int = 300


class LLMSettings(BaseSettings):
    """商业 LLM API 配置。

    LLM 仅参与生成 SQL（接收需求 + 表结构，不脱敏）；
    SQL 执行与结果存储在本地，数据不流出。
    """

    base_url: str = ""
    api_key: str = ""
    model: str = "qwen2.5-coder-32b-instruct"
    temperature: float = 0.0
    max_input_tokens: int | None = Field(default=None, gt=0)
    max_output_tokens: int | None = Field(default=None, gt=0)
    # Deprecated compatibility fields. New deployments should use the limits above.
    max_tokens: int | None = Field(default=None, gt=0)
    timeout_seconds: int = 60
    context_window_tokens: int | None = Field(default=None, gt=0)
    context_static_prompt_reserve_tokens: int = 8192
    context_compression_trigger_ratio: float = 0.8
    context_compression_target_ratio: float = 0.6
    context_keep_recent_turns: int = 6


class OntologySettings(BaseSettings):
    """现有本体平台 API 配置（4 个工具）。"""

    base_url: str = ""
    ontology_id: str = ""
    timeout_seconds: int = 30
    retry_times: int = 2
    package_path: str = ""
    shadow_enabled: bool = True
    management_root: str = ""
    management_workspace: str = "evaluation"
    import_token_ttl_seconds: int = 900
    max_upload_bytes: int = 20 * 1024 * 1024
    max_xlsx_uncompressed_bytes: int = 100 * 1024 * 1024
    maintainer_roles: tuple[str, ...] = ("本体维护者", "全省管理员")
    administrator_roles: tuple[str, ...] = ("全省管理员",)

    @property
    def management_configured(self) -> bool:
        """Return whether durable ontology-management storage was configured."""
        return bool(self.management_root.strip())


class Settings(BaseSettings):
    """全局配置入口。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        case_sensitive=False,
    )

    app_name: str = "ontology-agent"
    # canonical remains a configuration alias, not a second production renderer.
    sql_pipeline: Literal["llm", "canonical", "legacy"] = "llm"
    env: str = "dev"
    debug: bool = False
    secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 480

    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    mysql: MySQLSettings = Field(default_factory=MySQLSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    hive: HiveSettings = Field(default_factory=HiveSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    ontology: OntologySettings = Field(default_factory=OntologySettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Precedence: init arguments > environment > .env > YAML defaults."""
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            _YamlSettingsSource(settings_cls),
            file_secret_settings,
        )


def get_settings() -> Settings:
    """Build settings once: YAML supplies defaults, environment overrides them."""
    return Settings()


settings = get_settings()
