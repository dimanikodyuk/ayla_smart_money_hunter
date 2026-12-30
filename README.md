# Ayla Smart Money Hunter v1.0 — Research & Paper

Веблабораторія для Raspberry Pi 4 / Windows / Linux. Джерело: публічні mainnet API Hyperliquid. **Не торгує реальними коштами: ключі гаманця не потрібні, підписів/ордерів немає.**

## Запуск

Розпакуй архів у `~/ayla_smart_money_hunter` (у Windows — `C:\GIT\ayla_smart_money_hunter`).
Python 3.10+.

Linux/Raspberry Pi:
```bash
cd ~/ayla_smart_money_hunter
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run_server.py
```

Windows PowerShell:
```powershell
cd C:\GIT\ayla_smart_money_hunter
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_server.py
```

Відкрий `http://IP_ТВОГО_RPI:8104` або `http://127.0.0.1:8104`. Порт 8104 вибрано умовно: якщо він зайнятий, встанови змінну `AYLA_PORT`. Web UI доступний у локальній мережі без авторизації; **не відкривай порт в інтернет**.

## Що вже є

- Backtest: реальні fill, 5m-свічки та funding Hyperliquid; 21 день навчання, наступні 7 днів тесту. Усі матеріали є в `reports/`.
- Wallet discovery: автоматично вибирає випадкову вибірку з публічного лідерборду, з поточним балансом $1 000–$1 000 000. Не використовує поточні PnL, ROI чи обсяг для рейтингу. Кандидати мають зміщення (поточний склад/баланс лідерборду).
- Wallet ranking: цикли від нульової позиції до нульової, PF, win rate, середня безплечова відносна дохідність і тривалість; мін. 4 завершені цикли, типова тривалість >=10 хв.
- Вісім окремих Paper-стратегій: direct, elite, consensus2, consensus3, reverse, whale, smart_exit, long_only.
- Сканер: нові відкриття/закриття/реверси BTC, ETH, SOL, HYPE, XRP, DOGE. Не копіює вже відкриті позиції; ігнорує доливи та часткові виходи.
- Віртуальні $200 кожній стратегії; $25 номінал угоди, до 4 одночасних позицій, максимум 65% equity номінальної експозиції при відкритті; мінімум $10. Реальне плече не використовується.
- Paper: поточні allMids, комісія 0.045% за виконання, модель прослизання 0.05% за виконання. Історичний funding; у live funding оцінка з API, можливі пропуски при відключеннях/API-помилках.
- SQLite WAL + атомарний стан, курсори та відкриті позиції зберігаються. Після перезапуску відновлює Paper-сесію; не копіює запізнілі відкриття (понад 10 хв).
- Адаптивний український UI, діагностика JSON, endpoint health для Ayla Hub. Інтеграцію шляхом зміни самого Ayla Hub не виконано.
- Зберігає 3 000 останніх equity points, 2 000 останніх угод/стратегію (по всій сесії зберігаються підсумкові лічильники), 200 останніх сигналів, 90 днів сканів.
- Немає API-ключів, Telegram-сповіщень, реальної торгівлі або автоматичного щоденного переранжування. Для нового дослідження є CLI нижче.

## Бек-тест

Відтворити зафіксований результат без мережі:
```bash
python -m ayla.backtest
```
Сценарій: 15 bps прослизання за одну сторону + мінімальна 5-хв затримка.
```bash
python -m ayla.backtest --delay 300 --slippage-bps 15 --output reports/stress.json
```
Зібрати нову (більшу) вибірку і прогнати бек-тест:
```bash
python -m ayla.backtest --collect --wallets 150 --snapshot data/new_snapshot.json.gz --output data/new_backtest.json
```
Збір публічних даних може зайняти кілька хвилин або довше залежно від API. Кап на відповідь 2000 fill: такі гаманці виключаємо, не підміняємо неповну історію.
Не запускай збір одночасно з іншими великими задачами Hyperliquid через спільні ліміти IP.

Нову Paper-сесію з новими рейтингами можна запустити зі свіжим snapshot, report та **новою папкою даних**, зберігши старий Paper-стан:
```bash
AYLA_SNAPSHOT=data/new_snapshot.json.gz AYLA_REPORT=data/new_backtest.json AYLA_DATA_DIR=data/session2 python run_server.py
```
У Paper рейтинг заморожується під час створення сесії на історії до кінця snapshot. На відміну від бек-тесту, тут можна використовувати вже минулий тестовий період як дані для навчання.

## systemd (Raspberry Pi)

Шаблон передбачає користувача `pi` та розташування `/home/pi/ayla_smart_money_hunter`. Якщо інше — відредагуй User / WorkingDirectory / ExecStart.
```bash
sudo cp ayla-smart-money-hunter.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ayla-smart-money-hunter
sudo systemctl status ayla-smart-money-hunter
sudo journalctl -u ayla-smart-money-hunter -n 40 --no-pager
```

Ayla Hub: URL `http://IP_RPI:8104`, health `/api/health`, diagnostics `/api/diagnostics/download`.

## Налаштування

`AYLA_CAPITAL=200`, `AYLA_ORDER=25`, `AYLA_SCAN_INTERVAL=90` (мінімум 60 с), `AYLA_HOST=0.0.0.0`, `AYLA_PORT=8104`, `AYLA_DATA_DIR=data`, `AYLA_SNAPSHOT=reports/hyperliquid_snapshot.json.gz`, `AYLA_REPORT=reports/backtest.json`. Для зміни стартового банку/розміру угоди потрібна нова папка стану.

## Як читати результати

- Усі стратегії мають незалежні, НЕ сумарні $200. Прибутки 8 стратегій не складаються.
- Рейтинг сформовано тільки до початку тесту. Проте джерело кандидатів — нинішній лідерборд, тому вибірка не повністю unbiased.
- Результат використовує 5-хв. open після угоди та затримки; комісія + фіксоване прослизання + фактичний історичний funding. Окремого стакана, тикових цін, розмірів лота/точності, ліквідації, альтернативної ліквідності та реальних ордерів немає; закриття на останньому доступному open при завершенні тесту.
- Метрика просадки обчислена за 5-хв. спостереженнями equity, а не за внутрішньосвічковим мінімумом. SL/TP перевіряються на доступних open/quote, не гарантують ціну виконання.
- Рейтинг лідера не враховує його funding, інших бірж, хеджів та повного капіталу, тому це статистика його відомих циклів, а не підтверджена дохідність гаманця.
- Консенсус: 2/3 різні гаманці відкрили однаковий напрям протягом 30 хв; вихід при першому закритті одного з голосів. Whale: стартова позиція лідера $10k+.
- У бек-тесті сигнал не виконується, якщо лідер уже встиг закрити її в тому ж часовому бакеті. Прослизання є моделлю, а не оцінкою за глибиною стакана.
- Для будь-якого реального запуску потрібні довгий forward test, контроль затримки, більше гаманців, точна симуляція order precision та ризиків. П'ять-сім угод — не статистичний доказ. Навіть позитивний 7-денний тест не дає очікуваної місячної дохідності.

## Тести

```bash
python -m unittest discover -s tests -v
```

Документація джерел:
- https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint
- https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/rate-limits-and-user-limits
- https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees
- https://stats-data.hyperliquid.xyz/Mainnet/leaderboard (public, undocumented; формат може змінитися)

Повний sensitivity-аналіз: `python -m ayla.sensitivity`.
