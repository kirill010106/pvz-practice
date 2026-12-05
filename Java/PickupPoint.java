import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

final class PickupPoint {
    enum Status {
        ACCEPTED("Принято"),
        REJECTED("Приёмка отклонена"),
        WAITING("Ожидает выдачи"),
        ISSUED("Выдано"),
        RETURN_PENDING("К возврату"),
        RETURNED("Возвращено");

        private final String label;

        Status(String label) {
            this.label = label;
        }

        String label() {
            return label;
        }
    }

    record ShipmentView(String number, Status status, String cell, LocalDateTime deadline) {}

    record JournalEntry(int id, String number, String kind, LocalDateTime time, Status status, String note) {}

    private final Map<String, Shipment> shipments = new LinkedHashMap<>();
    private final Set<String> cells;
    private final List<JournalEntry> operations = new ArrayList<>();

    PickupPoint(Collection<String> cells) {
        this.cells = Set.copyOf(cells);
    }

    Status registerReceipt(String number, LocalDateTime now, String discrepancy) {
        if (number.isEmpty()) {
            throw new IllegalArgumentException("Укажите номер отправления.");
        }
        if (shipments.containsKey(number)) {
            throw new IllegalArgumentException("Отправление с таким номером уже зарегистрировано.");
        }

        Status status = discrepancy.isEmpty() ? Status.ACCEPTED : Status.REJECTED;
        Shipment shipment = new Shipment(number, status);
        shipments.put(number, shipment);
        recordOperation(shipment, "Приёмка", now, discrepancy);
        return status;
    }

    ShipmentView placeInCell(String number, String cell, String code, LocalDateTime deadline, LocalDateTime now) {
        Shipment shipment = getShipment(number);
        if (shipment.status != Status.ACCEPTED) {
            throw new IllegalArgumentException("Разместить можно только принятое отправление.");
        }
        if (!cells.contains(cell)) {
            throw new IllegalArgumentException("Такой ячейки нет в пункте выдачи.");
        }
        if (code.isEmpty()) {
            throw new IllegalArgumentException("Укажите код получения.");
        }
        if (findWaitingByCode(code) != null) {
            throw new IllegalArgumentException("Этот код уже назначен отправлению, ожидающему выдачи.");
        }
        if (!now.isBefore(deadline)) {
            throw new IllegalArgumentException("Срок хранения должен оканчиваться в будущем.");
        }

        shipment.place(cell, code, deadline);
        recordOperation(shipment, "Размещение", now, "Ячейка " + cell);
        return shipment.view();
    }

    ShipmentView findForIssue(String code, LocalDateTime now) {
        Shipment shipment = findWaitingByCode(code);
        if (shipment == null) {
            throw new IllegalArgumentException("По этому коду нет отправления, ожидающего выдачи.");
        }
        shipment.checkStorageTime(now);
        return shipment.view();
    }

    ShipmentView confirmIssue(String number, String code, LocalDateTime now) {
        return execute(number, new IssueHandover(code), now);
    }

    List<ShipmentView> listExpiredShipments(LocalDateTime now) {
        List<ShipmentView> expired = new ArrayList<>();
        for (Shipment shipment : shipments.values()) {
            if (shipment.isExpiredWhileWaiting(now)) {
                expired.add(shipment.view());
            }
        }
        return expired;
    }

    ShipmentView prepareReturn(String number, LocalDateTime now) {
        return execute(number, new PrepareReturn(), now);
    }

    ShipmentView confirmReturn(String number, LocalDateTime now) {
        return execute(number, new CarrierHandover(), now);
    }

    List<JournalEntry> journal() {
        return List.copyOf(operations);
    }

    private Shipment getShipment(String number) {
        Shipment shipment = shipments.get(number);
        if (shipment == null) {
            throw new IllegalArgumentException("Отправление с таким номером не найдено.");
        }
        return shipment;
    }

    private Shipment findWaitingByCode(String code) {
        for (Shipment shipment : shipments.values()) {
            if (shipment.isWaitingWithCode(code)) {
                return shipment;
            }
        }
        return null;
    }

    private ShipmentView execute(String number, Transition transition, LocalDateTime now) {
        Shipment shipment = getShipment(number);
        transition.apply(shipment, now);
        recordOperation(shipment, transition.kind(), now, "");
        return shipment.view();
    }

    private void recordOperation(Shipment shipment, String kind, LocalDateTime now, String note) {
        operations.add(new JournalEntry(operations.size() + 1, shipment.number, kind, now, shipment.status, note));
    }

    private static final class Shipment {
        private final String number;
        private Status status;
        private String cell;
        private String code;
        private LocalDateTime deadline;

        private Shipment(String number, Status status) {
            this.number = number;
            this.status = status;
        }

        private void place(String cell, String code, LocalDateTime deadline) {
            this.cell = cell;
            this.code = code;
            this.deadline = deadline;
            status = Status.WAITING;
        }

        private boolean isWaitingWithCode(String presentedCode) {
            return status == Status.WAITING && code.equals(presentedCode);
        }

        private boolean isExpiredWhileWaiting(LocalDateTime now) {
            return status == Status.WAITING && !now.isBefore(deadline);
        }

        private void checkStorageTime(LocalDateTime now) {
            if (!now.isBefore(deadline)) {
                throw new IllegalArgumentException("Срок хранения истёк. Выдача недоступна.");
            }
        }

        private ShipmentView view() {
            return new ShipmentView(number, status, cell, deadline);
        }
    }

    private interface Transition {
        String kind();

        void apply(Shipment shipment, LocalDateTime now);
    }

    private abstract static class Handover implements Transition {
        private final String kind;
        private final Status finalStatus;

        private Handover(String kind, Status finalStatus) {
            this.kind = kind;
            this.finalStatus = finalStatus;
        }

        @Override
        public final String kind() {
            return kind;
        }

        @Override
        public final void apply(Shipment shipment, LocalDateTime now) {
            check(shipment, now);
            shipment.status = finalStatus;
            shipment.cell = null;
        }

        abstract void check(Shipment shipment, LocalDateTime now);
    }

    private static final class IssueHandover extends Handover {
        private final String code;

        private IssueHandover(String code) {
            super("Выдача", Status.ISSUED);
            this.code = code;
        }

        @Override
        void check(Shipment shipment, LocalDateTime now) {
            if (!shipment.isWaitingWithCode(code)) {
                throw new IllegalArgumentException("Статус отправления или код не допускает выдачу.");
            }
            shipment.checkStorageTime(now);
        }
    }

    private static final class CarrierHandover extends Handover {
        private CarrierHandover() {
            super("Возврат", Status.RETURNED);
        }

        @Override
        void check(Shipment shipment, LocalDateTime now) {
            if (shipment.status != Status.RETURN_PENDING) {
                throw new IllegalArgumentException("Сначала подготовьте отправление к возврату.");
            }
        }
    }

    private static final class PrepareReturn implements Transition {
        @Override
        public String kind() {
            return "Подготовка к возврату";
        }

        @Override
        public void apply(Shipment shipment, LocalDateTime now) {
            if (!shipment.isExpiredWhileWaiting(now)) {
                throw new IllegalArgumentException(
                        "К возврату можно подготовить только невостребованное отправление с истёкшим сроком хранения.");
            }
            shipment.status = Status.RETURN_PENDING;
        }
    }
}
