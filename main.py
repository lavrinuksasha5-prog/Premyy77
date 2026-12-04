import os
import asyncio
import zipfile
import shutil
import logging
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram import Client, raw
from tgconvert import SessionConverter
import config

# Настройка логов
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

bot = Bot(token=config.BOT_TOKEN)
dp = Dispatcher()

TEMP_DIR = "temp_sessions"
os.makedirs(TEMP_DIR, exist_ok=True)

# Состояния диалога
class PaymentFlow(StatesGroup):
    waiting_zip = State()
    waiting_proxies = State()
    waiting_card_num = State()
    waiting_card_exp = State()
    waiting_card_cvv = State()
    waiting_card_holder = State()
    waiting_limit = State()
    waiting_push_confirm = State()

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("👋 Отправь мне .zip архив с папками tdata для оплаты Premium.")
    await state.set_state(PaymentFlow.waiting_zip)

@dp.message(PaymentFlow.waiting_zip, F.document)
async def process_zip(message: types.Message, state: FSMContext):
    if not message.document.file_name.endswith('.zip'):
        return await message.answer("❌ Нужен именно .zip архив.")
    
    zip_path = f"{TEMP_DIR}/{message.from_user.id}_{os.urandom(4).hex()}.zip"
    await bot.download(message.document, destination=zip_path)
    
    await state.update_data(zip_path=zip_path)
    await message.answer("📦 Архив получен. Теперь скинь прокси (каждый с новой строки, формат `socks5://user:pass@host:port`). Если без прокси — напиши `нет`.")
    await state.set_state(PaymentFlow.waiting_proxies)

@dp.message(PaymentFlow.waiting_proxies, F.text)
async def process_proxies(message: types.Message, state: FSMContext):
    proxies = []
    if message.text.lower() != "нет":
        for line in message.text.split("\n"):
            line = line.strip()
            if line:
                # Парсим строку в словарь для Pyrogram
                try:
                    scheme, addr = line.split("://") if "://" in line else ("socks5", line)
                    if "@" in addr:
                        auth, host_port = addr.split("@")
                        user, pwd = auth.split(":")
                        host, port = host_port.split(":")
                        proxies.append({"scheme": scheme, "hostname": host, "port": int(port), "username": user, "password": pwd})
                    else:
                        host, port = addr.split(":")
                        proxies.append({"scheme": scheme, "hostname": host, "port": int(port)})
                except Exception:
                    return await message.answer(f"❌ Ошибка в формате прокси: `{line}`. Попробуй еще раз.")
    
    await state.update_data(proxies=proxies)
    await message.answer("💳 Введи **номер карты** (без пробелов, 16 цифр):")
    await state.set_state(PaymentFlow.waiting_card_num)

@dp.message(PaymentFlow.waiting_card_num, F.text)
async def process_card_num(message: types.Message, state: FSMContext):
    card = message.text.replace(" ", "")
    if not card.isdigit() or len(card) < 15:
        return await message.answer("❌ Неверный формат. Введи номер карты цифрами:")
    
    await state.update_data(card_num=card)
    await message.answer("📅 Введи **срок действия** (формат ММ/ГГ, например `12/29`):")
    await state.set_state(PaymentFlow.waiting_card_exp)

@dp.message(PaymentFlow.waiting_card_exp, F.text)
async def process_card_exp(message: types.Message, state: FSMContext):
    try:
        exp = message.text.strip().split("/")
        month, year = exp[0], exp[1]
        if len(month) != 2 or len(year) != 2:
            raise ValueError
    except:
        return await message.answer("❌ Неверный формат. Введи как `12/29`:")
        
    await state.update_data(exp_month=month, exp_year=year)
    await message.answer("🔒 Введи **CVV/CVC** код (3 цифры):")
    await state.set_state(PaymentFlow.waiting_card_cvv)

@dp.message(PaymentFlow.waiting_card_cvv, F.text)
async def process_card_cvv(message: types.Message, state: FSMContext):
    cvv = message.text.strip()
    if not cvv.isdigit() or len(cvv) != 3:
        return await message.answer("❌ Неверный CVV. Введи 3 цифры:")
        
    await state.update_data(cvv=cvv)
    await message.answer("👤 Введи **Имя и Фамилию** владельца (латиницей, как на карте, например `IVAN IVANOV`):")
    await state.set_state(PaymentFlow.waiting_card_holder)

@dp.message(PaymentFlow.waiting_card_holder, F.text)
async def process_card_holder(message: types.Message, state: FSMContext):
    await state.update_data(holder=message.text.strip().upper())
    await message.answer("🔢 Сколько аккаунтов из архива нужно оплатить этой картой? (Введи число, например `20`):")
    await state.set_state(PaymentFlow.waiting_limit)

@dp.message(PaymentFlow.waiting_limit, F.text)
async def process_limit(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        return await message.answer("❌ Введи число:")
    
    limit = int(message.text)
    data = await state.get_data()
    
    # Запускаем обработку
    await state.clear() # Очищаем состояние, чтобы не мешало
    await message.answer(f"🚀 Начинаю работу. Лимит: {limit} аккаунтов. Распаковываю архив...")
    
    # Запускаем асинхронную задачу, чтобы бот не завис на одном сообщении
    asyncio.create_task(run_payment_task(message, data, limit))

async def run_payment_task(message: types.Message, data: dict, limit: int):
    zip_path = data['zip_path']
    proxies = data['proxies']
    card_info = {
        "number": data['card_num'],
        "exp_month": data['exp_month'],
        "exp_year": data['exp_year'],
        "cvv": data['cvv'],
        "cardholder": data['holder']
    }
    
    extract_path = f"{TEMP_DIR}/extract_{message.from_user.id}"
    os.makedirs(extract_path, exist_ok=True)
    
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        zip_ref.extractall(extract_path)
        
    # Ищем tdata
    tdata_dirs = []
    for root, dirs, files in os.walk(extract_path):
        if 'tdata' in dirs:
            tdata_dirs.append(os.path.join(root, 'tdata'))
        elif 'key_datas' in files:
            tdata_dirs.append(root)
            
    if not tdata_dirs:
        return await message.answer("❌ В архиве не найдено tdata.")
        
    tdata_dirs = tdata_dirs[:limit] # Берем только нужное количество
    await message.answer(f"🔍 Найдено {len(tdata_dirs)} аккаунтов для обработки.")
    
    proxy_idx = 0
    for idx, tdata_path in enumerate(tdata_dirs, 1):
        proxy = proxies[proxy_idx % len(proxies)] if proxies else None
        proxy_idx += 1
        proxy_str = f"через прокси" if proxy else "напрямую"
        
        await message.answer(f"--- Аккаунт {idx}/{len(tdata_dirs)} ({proxy_str}) ---")
        
        session_name = f"{TEMP_DIR}/session_{os.urandom(4).hex()}"
        try:
            # Конвертация
            converter = SessionConverter()
            converter.convert(input_path=tdata_path, output_path=f"{session_name}.session", output_format="pyrogram")
            
            # Подключение и оплата
            async with Client(session_name, api_id=config.API_ID, api_hash=config.API_HASH, proxy=proxy) as app:
                await message.answer("🔗 Подключено. Запрашиваю счет Premium...")
                
                app_config = await app.invoke(raw.functions.help.GetAppConfig())
                slug = getattr(app_config, "premium_invoice_slug", None)
                if not slug:
                    await message.answer("❌ Не удалось найти инвойс.")
                    continue
                    
                invoice = raw.types.InputInvoiceSlug(slug=slug)
                form = await app.invoke(raw.functions.payments.GetPaymentForm(invoice=invoice))
                
                credentials = raw.types.InputPaymentCredentials(
                    data=raw.types.DataJSON(data=str(card_info))
                )
                
                await message.answer("💳 Отправляю данные карты. Ожидаю 3DS-пуш...")
                
                result = await app.invoke(raw.functions.payments.SendPaymentForm(
                    form_id=form.form_id,
                    invoice=invoice,
                    credentials=credentials
                ))
                
                if isinstance(result, raw.types.payments.PaymentVerificationNeeded):
                    # Создаем кнопку для подтверждения
                    kb = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="✅ Я подтвердил пуш в банке", callback_data=f"confirm_push_{idx}")]
                    ])
                    await message.answer(
                        f"⚠️ Требуется подтверждение в банке.\n"
                        f"Открой приложение банка и подтверди операцию на {card_info['number'][-4:]}.\n"
                        f"После подтверждения нажми кнопку ниже.", 
                        reply_markup=kb
                    )
                    # Ждем нажатия кнопки (упрощенная логика ожидания через while)
                    # В реальном проекте лучше использовать CallbackQuery
                    await asyncio.sleep(15) # Ждем 15 секунд на подтверждение
                    await message.answer("⏳ Проверяю статус... (Если не оплатилось, значит пуш не прошел)")
                elif isinstance(result, raw.types.payments.PaymentResult):
                    await message.answer("🎉 Оплата прошла успешно! Premium активирован.")
                else:
                    await message.answer("⏳ Статус неизвестен. Проверь банк.")
                    
        except Exception as e:
            logger.error(f"Ошибка: {e}")
            await message.answer(f"❌ Ошибка на аккаунте {idx}: {e}")
        finally:
            if os.path.exists(f"{session_name}.session"):
                os.remove(f"{session_name}.session")
            await asyncio.sleep(2) # Пауза между аккаунтами
            
    # Очистка файлов
    shutil.rmtree(extract_path, ignore_errors=True)
    os.remove(zip_path)
    await message.answer("✅ Все аккаунты из лимита обработаны. Можешь кидать новый архив.")

# Обработчик кнопки подтверждения (опционально)
@dp.callback_query(F.data.startswith("confirm_push_"))
async def confirm_push(callback: types.CallbackQuery):
    await callback.message.answer("✅ Принято. Жду завершения запроса...")
    await callback.answer()

if __name__ == "__main__":
    logger.info("Бот запущен...")
    asyncio.run(dp.start_polling(bot))
