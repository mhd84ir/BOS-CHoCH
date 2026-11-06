"""Process settings from the environment and ``.env`` (plan task E-08).

* Prefix ``CTS_``; ``.env`` is read from the working directory when present
  (``.env*`` is gitignored, ``.env.example`` documents every variable).
* ``live_trading_enabled`` defaults to **False** and is one of the three
  independent live gates planned for the live path (plan K.1, E-31); it is a
  plain boolean, nothing in ``cts`` reads it yet (no exchange client or order
  path exists, the approval file and the CLI confirmation are not built), and
  nothing in ``cts`` may flip it in code.
* Exchange credentials are optional :class:`~pydantic.SecretStr` fields
  excluded from ``repr``; ``str()``, ``repr()``, ``model_dump_json()`` and
  :meth:`Settings.safe_dict` never contain the secret value.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REDACTED = "**********"


class Settings(BaseSettings):
    """Runtime settings; construct through :func:`load_settings`."""

    model_config = SettingsConfigDict(
        env_prefix="CTS_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
    )

    live_trading_enabled: bool = False
    exchange_id: str = "binanceusdm"
    exchange_sandbox: bool = True
    exchange_api_key: SecretStr | None = Field(default=None, repr=False)
    exchange_api_secret: SecretStr | None = Field(default=None, repr=False)
    data_dir: Path = Path("data")
    state_dir: Path = Path("state")
    artifacts_dir: Path = Path("artifacts")
    log_level: str = "INFO"

    @property
    def has_exchange_credentials(self) -> bool:
        return self.exchange_api_key is not None and self.exchange_api_secret is not None

    def safe_dict(self) -> dict[str, object]:
        """Loggable view: every secret replaced by a redaction marker (or ``None`` when unset)."""
        out: dict[str, object] = {}
        for name, value in self.model_dump().items():
            if isinstance(value, SecretStr):
                out[name] = REDACTED
            elif isinstance(value, Path):
                out[name] = str(value)
            else:
                out[name] = value
        return out


def load_settings(env_file: str | Path | None = ".env") -> Settings:
    """Build :class:`Settings` from the process environment and ``env_file`` (``None`` = environment only)."""
    # pydantic-settings accepts the private ``_env_file`` init keyword, but the dataclass-transform
    # signature mypy sees lists only the fields.
    return Settings(_env_file=env_file)  # type: ignore[call-arg]


__all__ = ["REDACTED", "Settings", "load_settings"]
