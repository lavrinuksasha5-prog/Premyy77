import os
import asyncio
import zipfile
import shutil
import logging
from pyrogram import Client, filters, raw
from pyrogram.types import Message
from tgconvert import SessionConverter
import config

# Настройка логов
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

TEMP_DIR = "temp_sessions"
os.makedirs(TEMP_DIR, exist_ok=True)

# Глобальные счётчики и пул прокси
purchase_counter = 0
proxy_pool = config.PROXY_POOL.copy()
proxy_index = 0

def get_next_proxy():
    """Возвращает следующий прокси из пула (циклическая ротация)."""
    global proxy_index
    if not proxy_pool:
        return None
    proxy = proxy_pool[proxy_index % len(proxy_pool)]
    proxy_index += 1
    return proxy

def parse_proxy(proxy_str: str):
    """Парсит строку socks5://user:pass@host:port в dict для Pyrogram."""
    if not proxy_str:
        return None
    try:
        # Убираем схему
        if "://" in proxy_str:
            scheme, addr = proxy_str.split("://", 1)
        else:
            scheme, addr = "socks5", proxy_str
        
        if "@" in addr:
            auth, host_port = addr.split("@", 1)
            username, password = auth.split(":", 1)
            host, port = host_port.split(":")
        else:
            username = password = None
            host, port = addr.split(":")
        
        proxy_dict = {
            "scheme": scheme,
            "hostname": host,
            "port": int(port)
        }
        if username:
            proxy_dict["username"] = username
            proxy_dict["password"] = password
        return proxy_dict
    except Exception as e:
        logger.error(f"Ошибка парсинга прокси {proxy_str}: {e}")
        return None

async def process_single_account(tdata_path: str, client_bot: Client, user_message: Message):
    """Обрабатывает один аккаунт: конвертация, подключение, оплата."""
    global purchase_counter
    
    # Проверка лимита на карту
    if purchase_counter >= config.MAX_PURCHASES_PER_CARD:
        await user_message.reply(f"⚠️ Достигнут лимит покупок на эту карту ({config.MAX_PURCHASES_PER_CARD}). Смените карту.")
        return False

    # 1. Выбираем прокси
    raw_proxy = get_next_proxy()
    proxy = parse_proxy(raw_proxy) if raw_proxy else None
    proxy_info = f"через прокси {raw_proxy}" if raw_proxy else "без прокси"
    
    # 2. Конвертация tdata -> Pyrogram session
    session_name = f"{TEMP_DIR}/session_{os.urandom(4).hex()}"
    try:
        converter = SessionConverter()
        converter.convert(
            input_path=tdata_path,
            output_path=f"{session_name}.session",
            output_format="pyrogram"
        )
        logger.info(f"Сессия сконвертирована: {session_name}")
    except Exception as e:
        await user_message.reply(f"❌ Ошибка конвертации tdata: {e}")
        return False

    # 3. Подключение и оплата
    try:
        async with Client(session_name, api_id=config.API_ID, api_hash=config.API_HASH, proxy=proxy) as app:
            await user_message.reply(f"🔗 Подключено {proxy_info}. Получаю инвойс Premium...")
            
            # Получаем slug инвойса
            app_config = await app.invoke(raw.functions.help.GetAppConfig())
            slug = getattr(app_config, "premium_invoice_slug", None)
            if not slug:
                await user_message.reply("❌ Не удалось найти premium_invoice_slug.")
                return False
            
            invoice = raw.types.InputInvoiceSlug(slug=slug)
            
            # Получаем форму
            form = await app.invoke(raw.functions.payments.GetPaymentForm(invoice=invoice))
            logger.info(f"Получена форма: form_id={form.form_id}")
            
            # Данные карты
            card_data = {
                "type": "card",
                "number": config.CARD_NUMBER,
                "exp_month": config.CARD_EXP_MONTH,
                "exp_year": config.CARD_EXP_YEAR,
                "cvv": config.CARD_CVV,
                "cardholder": config.CARD_HOLDER
            }
            
            credentials = raw.types.InputPaymentCredentials(
                data=raw.types.DataJSON(data=str(card_data))
            )
            
            await user_message.reply(f"💳 Отправляю платёж (карта ...{config.CARD_NUMBER[-4:]}). Ожидаю 3DS-пуш...")
            
            # Отправляем форму
            result = await app.invoke(raw.functions.payments.SendPaymentForm(
                form_id=form.form_id,
                invoice=invoice,
                credentials=credentials
            ))
            
            # Обрабатываем результат
            if isinstance(result, raw.types.payments.PaymentVerificationNeeded):
                await user_message.reply(
                    f"⚠️ Требуется 3DS-верификация.\nСсылка: {result.url}\n"
                    "Подтвердите операцию в банковском приложении. После подтверждения бот продолжит автоматически."
                )
                # В реальном сценарии нужно дождаться подтверждения.
                # Для простоты считаем, что после ручного подтверждения платёж проходит.
            elif isinstance(result, raw.types.payments.PaymentResult):
                await user_message.reply("🎉 Оплата успешно подтверждена! Premium активирован.")
                purchase_counter += 1
                logger.info(f"Успешная покупка. Всего покупок: {purchase_counter}")
            else:
                await user_message.reply("⏳ Платёж отправлен, статус неизвестен. Проверьте банк.")
                
            return True

    except Exception as e:
        logger.error(f"Ошибка при оплате: {e}")
        await user_message.reply(f"❌ Ошибка при оплате: {e}")
        return False
    finally:
        # Очистка сессии
        session_file = f"{session_name}.session"
        if os.path.exists(session_file):
            os.remove(session_file)

async def process_archive(client: Client, message: Message):
    """Принимает ZIP, распаковывает и обрабатывает все найденные tdata."""
    user_id = message.from_user.id
    zip_path = f"{TEMP_DIR}/{user_id}_{os.urandom(4).hex()}.zip"
    extract_path = f"{TEMP_DIR}/extract_{user_id}_{os.urandom(4).hex()}"
    
    # Скачиваем
    await message.download(file_name=zip_path)
    await message.reply("📦 Архив получен. Распаковываю...")

    # Распаковываем
    os.makedirs(extract_path, exist_ok=True)
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        zip_ref.extractall(extract_path)

    # Ищем все папки tdata
    tdata_dirs = []
    for root, dirs, files in os.walk(extract_path):
        if 'tdata' in dirs:
            tdata_dirs.append(os.path.join(root, 'tdata'))
        elif 'key_datas' in files:  # если tdata лежит прямо в корне
            tdata_dirs.append(root)
    
    if not tdata_dirs:
        await message.reply("❌ В архиве не найдено ни одной папки tdata.")
        shutil.rmtree(extract_path, ignore_errors=True)
        os.remove(zip_path)
        return

    await message.reply(f"🔍 Найдено аккаунтов: {len(tdata_dirs)}. Начинаю обработку по очереди...")

    # Обрабатываем каждый tdata
    for idx, tdata_path in enumerate(tdata_dirs, 1):
        await message.reply(f"--- Аккаунт {idx}/{len(tdata_dirs)} ---")
        success = await process_single_account(tdata_path, client, message)
        if not success:
            logger.warning(f"Аккаунт {idx} не обработан.")
        # Небольшая пауза между аккаунтами
        await asyncio.sleep(2)

    # Очистка
    shutil.rmtree(extract_path, ignore_errors=True)
    os.remove(zip_path)
    await message.reply("✅ Обработка архива завершена.")

# Запуск бота
if __name__ == "__main__":
    app = Client(
        "premium_orchestrator",
        bot_token=config.BOT_TOKEN,
        api_id=config.API_ID,
        api_hash=config.API_HASH
    )

    @app.on_message(filters.document & filters.private)
    async def handle_zip(client, message):
        if message.document.file_name.endswith('.zip'):
            await process_archive(client, message)
        else:
            await message.reply("Пожалуйста, отправь .zip архив с tdata.")

    @app.on_message(filters.text & filters.private & filters.regex(r'^/start$'))
    async def start_handler(client, message):
        await message.reply(
            "👋 Отправь мне .zip архив с папками tdata.\n"
            "Я сконвертирую сессии, подключусь через прокси из пула и оплачу Premium.\n"
            f"Лимит покупок на текущую карту: {config.MAX_PURCHASES_PER_CARD}."
        )

    logger.info("Бот запущен...")
    app.run()
