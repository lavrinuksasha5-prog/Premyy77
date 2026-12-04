import os
import asyncio
import zipfile
import shutil
from pyrogram import Client, filters, raw
from pyrogram.types import Message
from tgconvert import SessionConverter
import config

# Папка для временных файлов
TEMP_DIR = "temp_sessions"
os.makedirs(TEMP_DIR, exist_ok=True)

async def process_archive(client: Client, message: Message):
    """Обрабатывает ZIP-архив с tdata и запускает покупку."""
    user_id = message.from_user.id
    zip_path = f"{TEMP_DIR}/{user_id}.zip"
    extract_path = f"{TEMP_DIR}/{user_id}"
    
    # 1. Скачиваем архив
    await message.download(file_name=zip_path)
    await message.reply("📦 Архив получен. Распаковываю...")

    # 2. Распаковываем
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        zip_ref.extractall(extract_path)

    # Ищем папку tdata внутри (может быть в корне или во вложенной папке)
    tdata_path = None
    for root, dirs, files in os.walk(extract_path):
        if 'tdata' in dirs:
            tdata_path = os.path.join(root, 'tdata')
            break
        elif 'key_datas' in files: # Если распаковалось прямо в корень
            tdata_path = root
            break
            
    if not tdata_path:
        await message.reply("❌ Ошибка: папка tdata не найдена в архиве.")
        return

    # 3. Конвертация tdata в сессию Pyrogram
    session_name = f"{TEMP_DIR}/session_{user_id}"
    try:
        converter = SessionConverter()
        converter.convert(input_path=tdata_path, output_path=f"{session_name}.session", output_format="pyrogram")
        await message.reply("✅ Сессия tdata сконвертирована. Подключаюсь к Telegram...")
    except Exception as e:
        await message.reply(f"❌ Ошибка конвертации: {e}")
        return

    # 4. Настройка прокси (если ты передал его текстом перед архивом)
    # В реальном боте прокси нужно сохранять в БД или временный файл. 
    # Для примера берем прокси из текста сообщения (упрощенно).
    proxy_dict = None
    # Здесь должна быть логика получения прокси. Пока используем заглушку.
    # proxy_dict = {"scheme": "socks5", "hostname": "...", "port": 1080, "username": "...", "password": "..."}

    # 5. Подключение через API и оплата
    try:
        async with Client(session_name, api_id=config.API_ID, api_hash=config.API_HASH, proxy=proxy_dict) as app:
            await message.reply("🔗 Подключено. Получаю счет Premium...")
            
            # Получаем slug инвойса
            app_config = await app.invoke(raw.functions.help.GetAppConfig())
            slug = getattr(app_config, "premium_invoice_slug", None)
            if not slug:
                await message.reply("❌ Не удалось найти инвойс Premium.")
                return
            
            invoice = raw.types.InputInvoiceSlug(slug=slug)
            
            # Получаем форму
            form = await app.invoke(raw.functions.payments.GetPaymentForm(invoice=invoice))
            
            # Подготавливаем данные карты
            credentials = raw.types.InputPaymentCredentials(
                data=raw.types.DataJSON(data=str({
                    "type": "card",
                    "number": config.CARD_NUMBER,
                    "exp_month": config.CARD_EXP_MONTH,
                    "exp_year": config.CARD_EXP_YEAR,
                    "cvv": config.CARD_CVV,
                    "cardholder": config.CARD_HOLDER
                }))
            )
            
            await message.reply("💳 Отправляю платежные данные. Ожидаю подтверждение пуша...")
            
            # Отправляем форму оплаты
            result = await app.invoke(raw.functions.payments.SendPaymentForm(
                form_id=form.form_id,
                invoice=invoice,
                credentials=credentials
            ))
            
            # Обрабатываем результат
            if isinstance(result, raw.types.payments.PaymentVerificationNeeded):
                await message.reply(f"⚠️ Требуется 3DS верификация. Ссылка: {result.url}\nОжидаю подтверждения...")
            elif isinstance(result, raw.types.payments.PaymentResult):
                await message.reply("🎉 Оплата успешно подтверждена! Premium активирован.")
            else:
                await message.reply("⏳ Платеж отправлен, но статус неизвестен. Проверь банк.")
                
    except Exception as e:
        await message.reply(f"❌ Ошибка при оплате: {e}")
    finally:
        # Очистка
        shutil.rmtree(extract_path, ignore_errors=True)
        if os.path.exists(zip_path): os.remove(zip_path)
        if os.path.exists(f"{session_name}.session"): os.remove(f"{session_name}.session")


# Точка входа
if __name__ == "__main__":
    app = Client("orchestrator_bot", bot_token=config.BOT_TOKEN, api_id=config.API_ID, api_hash=config.API_HASH)
    
    @app.on_message(filters.document & filters.private)
    async def handle_zip(client, message):
        if message.document.file_name.endswith('.zip'):
            await process_archive(client, message)
        else:
            await message.reply("Пожалуйста, отправь .zip архив с tdata.")
            
    print("Бот запущен...")
    app.run()
