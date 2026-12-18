"""Вызов языковой модели через распространённый совместимый интерфейс.

Настройки берутся из файла .env в корне практикума (см. .env.example):
LLM_BASE_URL, LLM_API_KEY, LLM_MODEL. Переменные окружения с теми же
именами имеют приоритет над файлом.
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
KEYS = {"base_url": "LLM_BASE_URL", "api_key": "LLM_API_KEY", "model": "LLM_MODEL"}
REQUIRED = ("base_url", "model")
RETRY_PAUSES = (2, 4)


class SettingsError(Exception):
    """Не хватает настроек модели. Текст показывается читателю как есть."""


class LLMError(Exception):
    """Сервис модели не ответил или ответил не так, как ожидалось."""


def _read_env_file(path: Path) -> Dict[str, str]:
    values = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load_settings(env_path: Optional[Path] = None) -> Dict[str, str]:
    """Возвращает словарь с ключами base_url, api_key, model."""
    file_values = _read_env_file(Path(env_path) if env_path else ROOT / ".env")
    settings = {name: os.environ.get(env, file_values.get(env, "")).strip() for name, env in KEYS.items()}
    missing = [KEYS[name] for name in REQUIRED if not settings[name]]
    if missing:
        raise SettingsError(f"Не задано: {', '.join(missing)}. Скопируйте .env.example в .env и заполните.")
    if not settings["base_url"].startswith(("http://", "https://")):
        raise SettingsError(
            f"LLM_BASE_URL должен начинаться с https:// (или с http:// для модели на своём компьютере). "
            f"Сейчас записано: {settings['base_url']}"
        )
    settings["base_url"] = settings["base_url"].rstrip("/")
    return settings


def _default_opener(request, timeout):
    return urllib.request.urlopen(request, timeout=timeout)


def chat(messages: List[dict], *, settings: Dict[str, str], temperature: float = 0.0,
         timeout: float = 120.0, opener=None, sleep=time.sleep) -> dict:
    """Отправляет диалог модели. Возвращает {"text", "model", "raw"}."""
    opener = opener or _default_opener
    body = json.dumps(
        {"model": settings["model"], "messages": messages, "temperature": temperature},
        ensure_ascii=False,
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if settings.get("api_key"):
        headers["Authorization"] = f"Bearer {settings['api_key']}"
    url = settings["base_url"].rstrip("/") + "/chat/completions"

    last_error = ""
    for attempt in range(len(RETRY_PAUSES) + 1):
        try:
            request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        except ValueError:
            raise LLMError(f"Адрес сервиса записан неверно: {url}. Он должен начинаться с https://.")
        try:
            with opener(request, timeout) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_error = f"сервис вернул код {exc.code}"
            if exc.code != 429 and exc.code < 500:
                raise LLMError(f"Модель не ответила: {last_error}. Проверьте ключ, адрес и название модели в .env.")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = f"нет связи с сервисом ({exc})"
        except ValueError:
            last_error = "ответ сервиса не разобран"
        else:
            try:
                text = raw["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                raise LLMError("Сервис ответил в неожиданном виде: в ответе нет текста модели.")
            return {"text": text or "", "model": raw.get("model") or settings["model"], "raw": raw}
        if attempt < len(RETRY_PAUSES):
            sleep(RETRY_PAUSES[attempt])
    raise LLMError(f"Модель не ответила после {len(RETRY_PAUSES) + 1} попыток: {last_error}.")
