import os

# Данные из my.telegram.org
API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")

# Токен твоего бота-оркестратора (от @BotFather)
BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Данные карты (можно передавать как строку, но лучше через переменные окружения для безопасности)
CARD_NUMBER = os.getenv("CARD_NUMBER", "0000000000000000")
CARD_EXP_MONTH = os.getenv("CARD_EXP_MONTH", "12")
CARD_EXP_YEAR = os.getenv("CARD_EXP_YEAR", "29")
CARD_CVV = os.getenv("CARD_CVV", "123")
CARD_HOLDER = os.getenv("CARD_HOLDER", "IVAN IVANOV")
