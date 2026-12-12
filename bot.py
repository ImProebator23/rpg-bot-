import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from flask import Flask
import threading
import os

# ==========================================
# ВСТАВЬ СЮДА СВОИ ДАННЫЕ:
BOT_TOKEN = '8936539212:AAGs4zv1y3nHrywWJBP5_-dyqcnm71M8pdc' # Например: 1234567890:ABCdefGhIJKlmNoPQRsTUVwxyZ
WEB_APP_URL = 'https://earnest-malasada-84b5b5.netlify.app/' # Ссылка от Netlify (с https://)
# ==========================================

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

@bot.message_handler(commands=['start', 'play'])
def send_welcome(message):
    # Создаем кнопку, которая открывает Mini App
    web_app = WebAppInfo(url=WEB_APP_URL)
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton(text="🎮 Открыть игру", web_app=web_app))
    
    # Отправляем сообщение с кнопкой
    bot.send_message(
        message.chat.id, 
        "Добро пожаловать в **Путь RPG**!\n\nНажми на кнопку ниже, чтобы начать бесконечное приключение.", 
        reply_markup=markup,
        parse_mode='Markdown'
    )

# Этот блок нужен, чтобы бесплатный сервер Render не засыпал и считал, что сайт работает
@app.route('/')
def home():
    return "Bot is running!"

if __name__ == '__main__':
    # Запускаем Flask в отдельном потоке
    threading.Thread(target=lambda: app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 8080)))).start()
    # Запускаем бота
    print("Бот запущен и слушает сообщения...")
    bot.infinity_polling()
