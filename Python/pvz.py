from datetime import datetime


ACCEPTED = "Принято"
REJECTED = "Приёмка отклонена"
WAITING = "Ожидает выдачи"
ISSUED = "Выдано"
RETURN_PENDING = "К возврату"
RETURNED = "Возвращено"


def create_state(cells):
    return {"shipments": {}, "cells": set(cells), "operations": []}


def record_operation(state, shipment, kind, now, note=""):
    operations = state["operations"]
    operations.append({
        "id": len(operations) + 1,
        "number": shipment["number"],
        "kind": kind,
        "time": now,
        "status": shipment["status"],
        "note": note,
    })


def get_shipment(state, number):
    shipment = state["shipments"].get(number)
    if shipment is None:
        raise ValueError("Отправление с таким номером не найдено.")
    return shipment


def register_receipt(state, number, now, discrepancy=""):
    if not number:
        raise ValueError("Укажите номер отправления.")
    if number in state["shipments"]:
        raise ValueError("Отправление с таким номером уже зарегистрировано.")
    status = REJECTED if discrepancy else ACCEPTED
    shipment = {
        "number": number,
        "status": status,
        "cell": None,
        "code": None,
        "deadline": None,
    }
    state["shipments"][number] = shipment
    record_operation(state, shipment, "Приёмка", now, discrepancy)
    return status


def find_waiting_by_code(state, code):
    for shipment in state["shipments"].values():
        if shipment["status"] == WAITING and shipment["code"] == code:
            return shipment
    return None


def place_in_cell(state, number, cell, code, deadline, now):
    shipment = get_shipment(state, number)
    if shipment["status"] != ACCEPTED:
        raise ValueError("Разместить можно только принятое отправление.")
    if cell not in state["cells"]:
        raise ValueError("Такой ячейки нет в пункте выдачи.")
    if not code:
        raise ValueError("Укажите код получения.")
    if find_waiting_by_code(state, code) is not None:
        raise ValueError("Этот код уже назначен отправлению, ожидающему выдачи.")
    if deadline <= now:
        raise ValueError("Срок хранения должен оканчиваться в будущем.")

    shipment.update(status=WAITING, cell=cell, code=code, deadline=deadline)
    record_operation(state, shipment, "Размещение", now, f"Ячейка {cell}")


def find_for_issue(state, code, now):
    shipment = find_waiting_by_code(state, code)
    if shipment is None:
        raise ValueError("По этому коду нет отправления, ожидающего выдачи.")
    if now >= shipment["deadline"]:
        raise ValueError("Срок хранения истёк. Выдача недоступна.")
    return shipment


def confirm_issue(state, number, code, now):
    shipment = get_shipment(state, number)
    if shipment["status"] != WAITING or shipment["code"] != code:
        raise ValueError("Статус отправления или код не допускает выдачу.")
    if now >= shipment["deadline"]:
        raise ValueError("Срок хранения истёк. Выдача недоступна.")

    shipment.update(status=ISSUED, cell=None)
    record_operation(state, shipment, "Выдача", now)


def list_expired_shipments(state, now):
    expired = []
    for shipment in state["shipments"].values():
        if shipment["status"] == WAITING and now >= shipment["deadline"]:
            expired.append(shipment)
    return expired


def prepare_return(state, number, now):
    shipment = get_shipment(state, number)
    if shipment["status"] != WAITING or now < shipment["deadline"]:
        raise ValueError("К возврату можно подготовить только невостребованное отправление с истёкшим сроком хранения.")

    shipment["status"] = RETURN_PENDING
    record_operation(state, shipment, "Подготовка к возврату", now)


def confirm_return(state, number, now):
    shipment = get_shipment(state, number)
    if shipment["status"] != RETURN_PENDING:
        raise ValueError("Сначала подготовьте отправление к возврату.")

    shipment.update(status=RETURNED, cell=None)
    record_operation(state, shipment, "Возврат", now)


def main(now=datetime.now):
    state = create_state(("A-01", "A-02", "A-03"))
    print("Пункт выдачи заказов. Доступные ячейки:", ", ".join(sorted(state["cells"])))
    menu = (
        "\n1. Приёмка\n2. Размещение\n3. Выдача\n4. Список невостребованных\n"
        "5. Подготовка к возврату\n6. Подтверждение возврата\n7. Журнал\n0. Выход"
    )
    while True:
        print(menu)
        try:
            command = input("Действие: ").strip()
            match command:
                case "0":
                    return
                case "1":
                    number = input("Номер отправления: ").strip()
                    discrepancy = input("Причина отклонения (Enter, если принято): ").strip()
                    print(register_receipt(state, number, now(), discrepancy))
                case "2":
                    number = input("Номер отправления: ").strip()
                    cell = input("Ячейка: ").strip().upper()
                    code = input("Код получения: ").strip()
                    raw_deadline = input("Срок выдачи (ГГГГ-ММ-ДД ЧЧ:ММ): ").strip()
                    try:
                        deadline = datetime.strptime(raw_deadline, "%Y-%m-%d %H:%M")
                    except ValueError:
                        raise ValueError("Введите срок выдачи в формате ГГГГ-ММ-ДД ЧЧ:ММ.") from None
                    place_in_cell(state, number, cell, code, deadline, now())
                    print(WAITING)
                case "3":
                    code = input("Код получения: ").strip()
                    shipment = find_for_issue(state, code, now())
                    print(f"Отправление {shipment['number']}, ячейка {shipment['cell']}.")
                    if input("Подтвердить выдачу в системе до передачи посылки? (д/н): ").strip().lower() == "д":
                        confirm_issue(state, shipment["number"], code, now())
                        print("Выдача зарегистрирована. Передайте посылку покупателю.")
                case "4":
                    shipments = list_expired_shipments(state, now())
                    if not shipments:
                        print("Невостребованных отправлений нет.")
                    for shipment in shipments:
                        print(f"{shipment['number']}, ячейка {shipment['cell']}, срок {shipment['deadline']:%d.%m.%Y %H:%M}.")
                case "5":
                    number = input("Номер отправления: ").strip()
                    prepare_return(state, number, now())
                    print(RETURN_PENDING)
                case "6":
                    number = input("Номер отправления, переданного перевозчику: ").strip()
                    confirm_return(state, number, now())
                    print(RETURNED)
                case "7":
                    for operation in state["operations"]:
                        row = "{id}. {time:%d.%m.%Y %H:%M:%S} | {number} | {kind} | {status}".format(**operation)
                        print(f"{row} | {operation['note']}" if operation["note"] else row)
                case _:
                    print("Выберите действие из меню.")
        except ValueError as error:
            print(error)
        except (EOFError, KeyboardInterrupt):
            print()
            return


if __name__ == "__main__":
    main()
