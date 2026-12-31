# Vitrina

**Open-source Telegram bot: a paid storefront and classifieds board powered by Telegram Stars.**

Vitrina is an open-source Telegram bot that lets sellers sell digital files and texts for Telegram Stars and post classified ads on a public board.
I am the sole maintainer: I triage issues, review pull requests and cut releases.
Latest release: v1.0.0, December 2026.
With Codex I want to write the first automated tests for the payment and delivery flows and speed up releases.

## Features

- **Storefront.** The owner adds a digital good (a file or a text) and its price in Telegram Stars. A buyer pays in Stars and immediately receives the file or the text in the chat.
- **Board.** Anyone can post a classified ad for Stars (default 15 Stars for 14 days). Reading the board is free; pinning an ad to the top is paid (default 30 Stars for 7 days).
- **Leads for physical goods.** Ads for ordinary goods (clothes, pickup) do not take Stars: the person leaves a phone number or @username and the seller gets the message.
- **Admin panel right in the bot.** City and contacts, prices, starter goods, statistics, broadcast texts for local chats.
- Private chat only, SQLite storage (`aiosqlite`), Telegram Bot API via `aiogram` 3.22.

## Run

1. In Telegram open @BotFather, command `/newbot`. Pick a name and a username ending in `bot`.
2. Copy the token. Rename `.env.example` to `.env` and put the token into `BOT_TOKEN=`.
3. Press `/start` in your bot first, before you share the link. The first person becomes the owner.
4. Start: double-click `start.bat` on Windows or run `sh start.sh` on Linux. Keep the window open while the bot has to work.

Your numeric id can be added to `ADMIN_IDS=` (comma-separated) if there are several owners. Find it with @userinfobot.

## How the money flows

In the bot's admin panel:

- City and contacts.
- Starter goods: three ready-made texts that can be sold right away.
- Sample lead: "Одежда на заказ", for taking orders without prepayment.
- Your own ad: free, so the board is not empty.
- Texts for chats: ready messages with the link. You send them to local chats yourself. Without this nobody knows about the bot.

Default prices: an ad is 15 Stars for 14 days, a pin to the top is 30 Stars for 7 days. Both are changed in the admin panel.

The bot runs 24/7 only while the computer or server is on.

---

# Витрина

Бот, на котором можно зарабатывать. Две кассы:

1. Витрина. Вы кладёте файл или текст, человек платит звёздами Telegram, файл сразу приходит ему в чат.
2. Доска. Человек платит звёздами, чтобы его объявление висело на доске. Смотреть объявления бесплатно. Поднятие в топ тоже платное.

Заявки на обычный товар (одежда, самовывоз) звёздами не берутся: так требуют правила магазинов приложений. Человек оставляет телефон, вам приходит сообщение, деньги вы получаете при встрече.

Звёзды копятся на балансе бота. На карту напрямую Telegram их не выводит. Вывод: Fragment (fragment.com) в TON, дальше TON меняете на рубли. Курс плавает, смотрите его на Fragment.

## Запуск

1. В Telegram откройте @BotFather, команда /newbot. Имя, например: Витрина. Юзернейм должен кончаться на bot.
2. Скопируйте токен. Файл `.env.example` переименуйте в `.env` и вставьте токен в `BOT_TOKEN=`.
3. Сами нажмите /start у бота первым, до того как дадите ссылку кому-то. Первый человек становится владельцем.
4. Запуск: дважды `start.bat` на Windows или `sh start.sh` на Linux. Окно не закрывайте, пока бот должен работать.

Свой числовой id можно дописать в `ADMIN_IDS=`, через запятую, если владельцев несколько. Узнать id: @userinfobot.

## Как пойдут деньги

В кабинете бота:

- Город и контакты.
- Стартовые товары: три готовых текста, их уже можно продавать.
- Заявка-пример: «Одежда на заказ», если хотите принимать заказы без предоплаты.
- Своё объявление: бесплатно, чтобы доска не была пустой.
- Текст для чатов: готовые сообщения со ссылкой. Их надо отправить самим в местные чаты. Без этого бот никому не известен и денег не будет.

Цены по умолчанию: объявление 15 звёзд на 14 дней, поднятие 30 звёзд на 7 дней. Меняются в кабинете.

Круглосуточно бот работает, только если компьютер или сервер не выключен. Этот чат его круглосуточно не держит.
