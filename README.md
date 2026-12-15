# Работа пункта выдачи заказов

Учебный проект моделирует приёмку, размещение, выдачу и возврат отправлений. Две консольные программы хранят данные в памяти. Схема PostgreSQL реализует те же операции отдельно.

## Запуск из корня проекта в PowerShell

Нужны Python 3.10+ и JDK 17+. Сторонние библиотеки не требуются.

```powershell
python .\Python\pvz.py
```

```powershell
$jdk = Split-Path (Get-Command javac).Source
New-Item -ItemType Directory -Force .\Java\out | Out-Null
& "$jdk\javac.exe" --release 17 -encoding UTF-8 -d .\Java\out .\Java\Main.java .\Java\PickupPoint.java
& "$jdk\java.exe" -cp .\Java\out Main
```

## Проверки

```powershell
python -m unittest discover -s checks -p test_pvz.py -v
python .\checks\compare.py
```

Общий сценарий сравнивает вывод на 27 командах и проверяет восемь записей журнала. В одном из тестов оператор находит отправление за секунду до истечения срока хранения. При подтверждении ровно в срок программа блокирует выдачу.

## PostgreSQL 18

Для первого запуска нужна новая учебная база. Добавьте каталог bin PostgreSQL в PATH и укажите своего пользователя.

```powershell
$env:PGHOST = '127.0.0.1'
$env:PGUSER = 'postgres'
$env:PGCLIENTENCODING = 'UTF8'
createdb pvz_practice
psql -X -v ON_ERROR_STOP=1 -d pvz_practice -f SQL/01-schema.sql -f SQL/02-demo-data.sql -f SQL/03-checks.sql
python checks/concurrency.py pvz_practice
```

Для повторной проверки на исходных демонстрационных данных достаточно запустить SQL/03-checks.sql и checks/concurrency.py. SQL-проверки завершаются откатом транзакции.

Для этой версии создайте новую базу по схеме из комплекта. В рабочем вызове `pvz.confirm_issue(номер, код)` время проверяется после получения блокировки строки. Третий аргумент задаёт фиксированный момент для воспроизводимых тестов.

В дополнение к трём сочетаниям операций скрипт concurrency.py выполняет DB-08. Один сеанс удерживает строку до истечения пятисекундного срока хранения. Второй сеанс должен получить отказ и сохранить статус waiting, ячейку A-01 и две исходные записи журнала. Проверка занимает несколько секунд.

[Процесс обработки отправления](diagrams/pvz-process.png) · [Классы Java](diagrams/java-classes.png) · [Схема базы данных](diagrams/pvz-postgresql.png)
