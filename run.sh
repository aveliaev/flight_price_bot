#!/usr/bin/env bash
# Запуск бота с ключами через export.
# 1. Впишите свои токены в строки ниже.
# 2. Сделайте файл исполняемым один раз:  chmod +x run.sh
# 3. Запускайте:  ./run.sh

export TELEGRAM_BOT_TOKEN="сюда_токен_от_BotFather"
export TRAVELPAYOUTS_TOKEN="сюда_токен_от_travelpayouts"

# необязательно: как часто проверять цены, в секундах (по умолчанию 1800 = 30 мин)
export CHECK_INTERVAL="1800"

cd "$(dirname "$0")" || exit 1
exec ./venv/bin/python bot.py
