import os

# Ключи берутся из переменных окружения. Можно задать их через export:
#   export TELEGRAM_BOT_TOKEN="..."
#   export TRAVELPAYOUTS_TOKEN="..."
# Либо через файл .env (если установлен python-dotenv) — как удобнее.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _clean(value: str) -> str:
    # Убираем ВСЕ пробельные символы, включая невидимые: неразрывный пробел
    # U+00A0, zero-width space/joiner U+200B/U+200C/U+200D, BOM U+FEFF.
    # Они часто прилипают к токену при копировании и ломают авторизацию
    # (ошибка 401 Unauthorized).
    invisible = " ​‌‍﻿"
    for ch in invisible:
        value = value.replace(ch, "")
    return "".join(value.split())


TELEGRAM_BOT_TOKEN = _clean(os.getenv("TELEGRAM_BOT_TOKEN", ""))
TRAVELPAYOUTS_TOKEN = _clean(os.getenv("TRAVELPAYOUTS_TOKEN", ""))
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "1800"))

DB_PATH = os.path.join(os.path.dirname(__file__), "subscriptions.db")

_HINT = (
    'Задайте его через export, например:\n'
    '  export {name}="ваш_токен"\n'
    'или отредактируйте run.sh и запустите ./run.sh'
)


def require_tokens() -> None:
    """Проверяет, что оба токена заданы. Вызывается при старте бота.

    Проверка живёт в функции, а не на уровне модуля: импорт не должен убивать
    процесс — иначе `import db` в тестах или в REPL молча завершает работу.
    """
    if not TELEGRAM_BOT_TOKEN:
        raise SystemExit("Не задан TELEGRAM_BOT_TOKEN. " + _HINT.format(name="TELEGRAM_BOT_TOKEN"))
    if not TRAVELPAYOUTS_TOKEN:
        raise SystemExit("Не задан TRAVELPAYOUTS_TOKEN. " + _HINT.format(name="TRAVELPAYOUTS_TOKEN"))
