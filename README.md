# Telegram Premium Bot

Бот для автоматической оплаты Telegram Premium через официальный API с поддержкой ротации прокси и очереди аккаунтов.

## Переменные окружения
- `API_ID`, `API_HASH` — с my.telegram.org
- `BOT_TOKEN` — токен бота
- `CARD_NUMBER`, `CARD_EXP_MONTH`, `CARD_EXP_YEAR`, `CARD_CVV`, `CARD_HOLDER`
- `MAX_PURCHASES_PER_CARD` — лимит (по умолчанию 20)
- `PROXY_POOL` — список прокси через запятую: `socks5://user:pass@host:port, socks5://...`

## Запуск
```bash
pip install -r requirements.txt
python main.py
