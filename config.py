import os

# Получаем из переменных окружения Railway (или локального .env)
API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Данные карты
CARD_NUMBER = os.getenv("CARD_NUMBER", "")
CARD_EXP_MONTH = os.getenv("CARD_EXP_MONTH", "")
CARD_EXP_YEAR = os.getenv("CARD_EXP_YEAR", "")
CARD_CVV = os.getenv("CARD_CVV", "")
CARD_HOLDER = os.getenv("CARD_HOLDER", "")

# Лимит покупок на одну карту (по умолчанию 20)
MAX_PURCHASES_PER_CARD = int(os.getenv("MAX_PURCHASES_PER_CARD", "20"))

# Список прокси (каждая строка — отдельный прокси)
# Формат: socks5://user:pass@host:port
# Можно оставить пустым, если прокси будут передаваться вручную
PROXY_POOL = [p.strip() for p in os.getenv("PROXY_POOL", "").split(",") if p.strip()]
