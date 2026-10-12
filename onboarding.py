"""Interactive onboarding for the credentials AEGIS needs in live paper mode.

The wizard never prints secret values back to the terminal. It writes `.env`
with restrictive permissions and leaves optional integrations disabled when
the operator skips them.
"""

from __future__ import annotations

import asyncio
import getpass
import os
import stat
from pathlib import Path
from typing import Any, Callable

ENV_ORDER = [
    "PAPER_TRADING",
    "AEGIS_LIVE_CONFIRM",
    "OPENAI_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "SOLANA_RPC_URL",
    "BASE_RPC_URL",
    "BSC_RPC_URL",
    "WALLET_PRIVATE_KEY",
    "EVM_WALLET_PRIVATE_KEY",
    "JUPITER_API_URL",
    "JUPITER_API_KEY",
    "JITO_BLOCK_ENGINE_URL",
    "SOCIAL_PROVIDER",
    "SOCIAL_API_URL",
    "SOCIAL_API_KEY",
    "HOLDERS_PROVIDER",
    "HOLDERS_API_URL",
    "HOLDERS_API_KEY",
    "AEGIS_LIVE_TESTS",
]

SECRET_KEYS = {
    "OPENAI_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "WALLET_PRIVATE_KEY",
    "EVM_WALLET_PRIVATE_KEY",
    "JUPITER_API_KEY",
    "SOCIAL_API_KEY",
    "HOLDERS_API_KEY",
}

DEFAULT_MODELS = {
    "1": ("", "gpt-4o-mini"),
    "2": ("https://openrouter.ai/api/v1", "google/gemini-3.1-pro-preview"),
    "3": ("https://api.openai.com/v1", "gpt-4o-mini"),
}


def mask(value: str) -> str:
    if not value:
        return "not set"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}…{value[-4:]}"


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def write_env_file(path: Path, values: dict[str, str]) -> None:
    lines = []
    seen = set()
    for key in ENV_ORDER:
        if key in values:
            lines.append(f"{key}={values[key]}")
            seen.add(key)
    for key, value in values.items():
        if key not in seen:
            lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def _ask(prompt: str, default: str = "", secret: bool = False) -> str:
    current = f" [{mask(default)}]" if default and secret else (f" [{default}]" if default else "")
    text = f"{prompt}{current}: "
    try:
        value = getpass.getpass(text) if secret else input(text)
    except EOFError:
        return default
    value = value.strip()
    return value or default


async def _validate_llm(values: dict[str, str]) -> tuple[bool, str]:
    api_key = values.get("OPENAI_API_KEY", "")
    model = values.get("LLM_MODEL", "")
    if not api_key or not model:
        return False, "demo mode (no LLM key/model)"
    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(
            api_key=api_key,
            base_url=values.get("LLM_BASE_URL") or None,
            timeout=10.0,
            max_retries=0,
        )
        await client.models.list()
        return True, f"LLM reachable ({model})"
    except Exception as exc:
        return False, f"LLM validation failed: {exc.__class__.__name__}"


async def _validate_telegram(values: dict[str, str]) -> tuple[bool, str]:
    token = values.get("TELEGRAM_BOT_TOKEN", "")
    if not token or not values.get("TELEGRAM_CHAT_ID"):
        return False, "Telegram alerts disabled"
    try:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"https://api.telegram.org/bot{token}/getMe",
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                payload = await resp.json()
                if payload.get("ok"):
                    username = payload.get("result", {}).get("username", "bot")
                    return True, f"Telegram bot reachable (@{username})"
                return False, f"Telegram validation failed: {payload.get('description')}"
    except Exception as exc:
        return False, f"Telegram validation failed: {exc.__class__.__name__}"


def run_setup(
    env_path: Path | None = None,
    *,
    input_fn: Callable[[str], str] | None = None,
    secret_fn: Callable[[str], str] | None = None,
    validate: bool = True,
) -> dict[str, Any]:
    """Collect credentials interactively and persist them to `.env`."""
    path = env_path or Path(".env")
    values = load_env_file(path)

    def ask(prompt: str, default: str = "", secret: bool = False) -> str:
        current = (
            f" [{mask(default)}]" if default and secret else (f" [{default}]" if default else "")
        )
        text = f"{prompt}{current}: "
        try:
            if secret:
                return (secret_fn or getpass.getpass)(text).strip() or default
            return (input_fn or input)(text).strip() or default
        except EOFError:
            return default

    print("\nProject AEGIS onboarding")
    print("Press Enter to keep an existing value. Secrets are never echoed or stored in logs.\n")

    values["PAPER_TRADING"] = "true"
    provider = ask("LLM provider (1=OpenAI, 2=OpenRouter, 3=custom OpenAI-compatible, 0=skip)", "1")
    if provider in {"1", "2", "3"}:
        base_default, model_default = DEFAULT_MODELS[provider]
        base_current = values.get("LLM_BASE_URL", base_default)
        model_current = values.get("LLM_MODEL", model_default)
        values["OPENAI_API_KEY"] = ask("API key", values.get("OPENAI_API_KEY", ""), secret=True)
        values["LLM_BASE_URL"] = ask("Base URL", base_current)
        values["LLM_MODEL"] = ask("Model", model_current)
    else:
        print("Skipping LLM setup. The agent will refuse live entries and use demo mode.")

    if ask("Configure Telegram alerts? (y/N)", "n").lower().startswith("y"):
        values["TELEGRAM_BOT_TOKEN"] = ask(
            "Bot token", values.get("TELEGRAM_BOT_TOKEN", ""), secret=True
        )
        values["TELEGRAM_CHAT_ID"] = ask("Chat ID", values.get("TELEGRAM_CHAT_ID", ""))

    if ask("Configure private RPC endpoints? (y/N)", "n").lower().startswith("y"):
        values["SOLANA_RPC_URL"] = ask(
            "Solana RPC URL",
            values.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"),
        )
        values["BASE_RPC_URL"] = ask("Base RPC URL", values.get("BASE_RPC_URL", ""))
        values["BSC_RPC_URL"] = ask("BSC RPC URL", values.get("BSC_RPC_URL", ""))

    if ask("Configure holder-distribution provider? (y/N)", "n").lower().startswith("y"):
        values["HOLDERS_PROVIDER"] = ask(
            "Holder provider (moralis or rpc_complete)",
            values.get("HOLDERS_PROVIDER", "moralis"),
        )
        values["HOLDERS_API_URL"] = ask(
            "Holder API base URL",
            values.get("HOLDERS_API_URL", "https://api.moralis-stream.com"),
        )
        values["HOLDERS_API_KEY"] = ask(
            "Holder API key", values.get("HOLDERS_API_KEY", ""), secret=True
        )

    if ask("Configure social provider? (y/N)", "n").lower().startswith("y"):
        values["SOCIAL_PROVIDER"] = ask(
            "Social provider (http_json, public_page, or null)",
            values.get("SOCIAL_PROVIDER", "http_json"),
        )
        values["SOCIAL_API_URL"] = ask("Social API URL", values.get("SOCIAL_API_URL", ""))
        values["SOCIAL_API_KEY"] = ask(
            "Social API key", values.get("SOCIAL_API_KEY", ""), secret=True
        )

    write_env_file(path, values)
    for key in ("OPENAI_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "PAPER_TRADING"):
        os.environ[key] = values.get(key, os.environ.get(key, ""))

    checks: list[str] = []
    llm_ok = bool(values.get("OPENAI_API_KEY"))
    telegram_ok = bool(values.get("TELEGRAM_BOT_TOKEN") and values.get("TELEGRAM_CHAT_ID"))
    if validate:
        llm_ok, llm_msg = asyncio.run(_validate_llm(values))
        telegram_ok, telegram_msg = asyncio.run(_validate_telegram(values))
        checks.extend([llm_msg, telegram_msg])
    else:
        checks.append("LLM configured" if llm_ok else "demo mode (no LLM key/model)")
        checks.append("Telegram configured" if telegram_ok else "Telegram alerts disabled")

    print(f"\nSaved {path} (mode 600).")
    print("Validation:")
    for msg in checks:
        print(f"  - {msg}")
    print("\nNext:")
    print("  python main.py demo       # narrated decision walkthrough")
    print("  python main.py --paper    # live paper desk")
    return {
        "env_path": str(path),
        "llm_ready": llm_ok,
        "telegram_ready": telegram_ok,
        "values": values,
    }
