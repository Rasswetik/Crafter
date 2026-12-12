# API Goshan Store: вывод подарка по @username

Одна функция: отправить подарок с аккаунта Goshan Store в Crafter любому пользователю Telegram по его `@username`.
Получателю **не нужно** быть зарегистрированным в Crafter.

- **Адрес:** `https://craftertg.site/api/goshan/v1`
- **Ключ:** `GSH/…` (выдаётся отдельно). Заголовок: `Authorization: Bearer GSH/…`
- Только с сервера. Ключ нельзя вставлять в сайт, мини-приложение или бота на стороне клиента.
- Не больше 30 запросов за 10 секунд.

## 1. Список подарков аккаунта

```
GET /gifts
```

```json
{"ok": true, "count": 1, "gifts": [{"gift_id": "…", "name": "Lol Pop", "number": 168447, "model": "…", "slug": "LolPop-168447"}]}
```

## 2. Вывести подарок человеку

```
POST /withdraw
Idempotency-Key: order-000000000001
Content-Type: application/json

{"gift_id": "…", "username": "durov"}
```

```json
{"ok": true, "withdrawal_id": "gw-…", "status": "queued", "username": "durov", "telegram_id": "…", "fee": "0.55", "repeat": false}
```

- `Idempotency-Key` — ваш номер заказа: 16–80 символов `A–Z a–z 0–9 _ -`. Один заказ — один ключ.
- Нет ответа (обрыв, таймаут) — повторите **тот же** запрос с **тем же** ключом: второй отправки не будет, придёт `repeat: true`.
- Комиссия **0,55 GRAM** списывается с баланса аккаунта Goshan Store в Crafter. Баланс держите пополненным.
- Подарок отправляет релеер Crafter в Telegram.

## 3. Статус выводов

```
GET /withdrawals
```

`status`: `queued` — в очереди, `confirmed` — отправлен, `failed` — не отправлен (подарок вернулся на аккаунт, комиссия возвращена). `text` и `reason` — пояснение по-русски.

## Пример

```bash
curl -X POST https://craftertg.site/api/goshan/v1/withdraw \
  -H "Authorization: Bearer $GOSHAN_KEY" \
  -H "Idempotency-Key: order-000000000001" \
  -H "Content-Type: application/json" \
  -d '{"gift_id":"ID_ИЗ_GIFTS","username":"durov"}'
```

## Ошибки

Формат: `{"ok": false, "error": "текст", "code": "код"}`.

| HTTP | code | Что делать |
|---|---|---|
| 400 | `bad_request`, `idempotency_required` | Исправьте запрос |
| 401 | `unauthorized` | Неверный или заменённый ключ |
| 404 | `gift_not_found` | Подарка нет или он уже выводится: `GET /gifts` |
| 404 | `username_not_found` | Такого @username нет (каналы и боты не подходят) |
| 409 | `conflict` | Этот Idempotency-Key уже использован для другого вывода |
| 409 | `rejected` | Причина в `error` (например, не хватает 0,55 GRAM на комиссию) |
| 409 | `not_configured` | Аккаунт магазина не задан — напишите администратору Crafter |
| 429 | `rate_limited` | Подождите 10 секунд |
| 503 | `telegram_unavailable`, `failed` | Повторите позже с тем же Idempotency-Key |
