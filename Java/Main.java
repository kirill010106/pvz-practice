import java.io.BufferedReader;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.PrintWriter;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;
import java.util.List;
import java.util.Locale;

public final class Main {
    private static final List<String> CELLS = List.of("A-01", "A-02", "A-03");
    private static final DateTimeFormatter DEADLINE_INPUT = DateTimeFormatter
            .ofPattern("uuuu-M-d H:m", Locale.ROOT).withResolverStyle(ResolverStyle.STRICT);
    private static final DateTimeFormatter DEADLINE_OUTPUT = DateTimeFormatter.ofPattern("dd.MM.uuuu HH:mm", Locale.ROOT);
    private static final DateTimeFormatter JOURNAL_TIME = DateTimeFormatter.ofPattern("dd.MM.uuuu HH:mm:ss", Locale.ROOT);
    private static final String MENU = """

            1. Приёмка
            2. Размещение
            3. Выдача
            4. Список невостребованных
            5. Подготовка к возврату
            6. Подтверждение возврата
            7. Журнал
            0. Выход""";

    public static void main(String[] args) throws IOException {
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var output = new PrintWriter(System.out, true, StandardCharsets.UTF_8);
        run(input, output, Clock.systemDefaultZone());
    }

    static void run(BufferedReader input, PrintWriter output, Clock clock) throws IOException {
        PickupPoint point = new PickupPoint(CELLS);
        output.println("Пункт выдачи заказов. Доступные ячейки: " + String.join(", ", CELLS));
        while (true) {
            output.println(MENU);
            try {
                String command = read(input, output, "Действие: ");
                switch (command) {
                    case "0" -> { return; }
                    case "1" -> {
                        String number = read(input, output, "Номер отправления: ");
                        String discrepancy = read(input, output, "Причина отклонения (Enter, если принято): ");
                        output.println(point.registerReceipt(number, LocalDateTime.now(clock), discrepancy).label());
                    }
                    case "2" -> {
                        String number = read(input, output, "Номер отправления: ");
                        String cell = read(input, output, "Ячейка: ").toUpperCase(Locale.ROOT);
                        String code = read(input, output, "Код получения: ");
                        String text = read(input, output, "Срок выдачи (ГГГГ-ММ-ДД ЧЧ:ММ): ");
                        LocalDateTime deadline = parseDeadline(text);
                        output.println(point.placeInCell(number, cell, code, deadline, LocalDateTime.now(clock)).status().label());
                    }
                    case "3" -> {
                        String code = read(input, output, "Код получения: ");
                        PickupPoint.ShipmentView shipment = point.findForIssue(code, LocalDateTime.now(clock));
                        output.println("Отправление " + shipment.number() + ", ячейка " + shipment.cell() + ".");
                        if (read(input, output, "Подтвердить выдачу в системе до передачи посылки? (д/н): ").equalsIgnoreCase("д")) {
                            point.confirmIssue(shipment.number(), code, LocalDateTime.now(clock));
                            output.println("Выдача зарегистрирована. Передайте посылку покупателю.");
                        }
                    }
                    case "4" -> {
                        List<PickupPoint.ShipmentView> expired = point.listExpiredShipments(LocalDateTime.now(clock));
                        if (expired.isEmpty()) {
                            output.println("Невостребованных отправлений нет.");
                        }
                        for (PickupPoint.ShipmentView shipment : expired) {
                            output.println(shipment.number() + ", ячейка " + shipment.cell() + ", срок "
                                    + DEADLINE_OUTPUT.format(shipment.deadline()) + ".");
                        }
                    }
                    case "5" -> {
                        String number = read(input, output, "Номер отправления: ");
                        output.println(point.prepareReturn(number, LocalDateTime.now(clock)).status().label());
                    }
                    case "6" -> {
                        String number = read(input, output, "Номер отправления, переданного перевозчику: ");
                        output.println(point.confirmReturn(number, LocalDateTime.now(clock)).status().label());
                    }
                    case "7" -> {
                        for (PickupPoint.JournalEntry operation : point.journal()) {
                            String row = "%d. %s | %s | %s | %s".formatted(operation.id(),
                                    JOURNAL_TIME.format(operation.time()), operation.number(), operation.kind(),
                                    operation.status().label());
                            output.println(operation.note().isEmpty() ? row : row + " | " + operation.note());
                        }
                    }
                    default -> output.println("Выберите действие из меню.");
                }
            } catch (IllegalArgumentException error) {
                output.println(error.getMessage());
            } catch (EOFException endOfInput) {
                output.println();
                return;
            }
        }
    }

    private static LocalDateTime parseDeadline(String text) {
        try {
            LocalDateTime deadline = LocalDateTime.parse(text, DEADLINE_INPUT);
            if (deadline.getYear() > 0 && deadline.getYear() <= 9999) {
                return deadline;
            }
        } catch (DateTimeParseException ignored) {
            // The console uses the same format message for invalid dates and invalid input.
        }
        throw new IllegalArgumentException("Введите срок выдачи в формате ГГГГ-ММ-ДД ЧЧ:ММ.");
    }

    private static String read(BufferedReader input, PrintWriter output, String prompt) throws IOException {
        output.print(prompt);
        output.flush();
        String line = input.readLine();
        if (line == null) {
            throw new EOFException();
        }
        return line.strip();
    }
}
