\set ON_ERROR_STOP on

BEGIN;
SET LOCAL plpgsql.check_asserts = on;

-- DB-01: ошибка записи в журнал откатывает изменение статуса
ALTER TABLE pvz.shipment_operation
    ADD CONSTRAINT test_reject_issue CHECK (kind <> 'issue') NOT VALID;

DO $$
DECLARE
    failed_constraint text;
BEGIN
    BEGIN
        PERFORM pvz.confirm_issue('PVZ-1001', '0101', '2026-01-01 12:00+03');
        RAISE EXCEPTION 'Issuance must fail when the operation cannot be written to the journal';
    EXCEPTION WHEN check_violation THEN
        GET STACKED DIAGNOSTICS failed_constraint = CONSTRAINT_NAME;
        ASSERT failed_constraint = 'test_reject_issue';
    END;

    ASSERT EXISTS (
        SELECT 1 FROM pvz.shipment
        WHERE shipment_number = 'PVZ-1001' AND status = 'waiting' AND cell_code = 'A-01'
    ), 'A journal error must preserve the earlier status and cell';
    ASSERT (SELECT count(*) FROM pvz.shipment_operation) = 6;
END;
$$;

ALTER TABLE pvz.shipment_operation DROP CONSTRAINT test_reject_issue;

DO $$
DECLARE
    check_time CONSTANT timestamptz := '2026-01-01 12:00+03';
BEGIN
    -- DB-02: повторная приёмка, размещение отклонённого, срок в прошлом
    ASSERT (SELECT count(*) FROM pvz.shipment WHERE cell_code = 'A-01') = 2;
    ASSERT NOT pvz.register_receipt('PVZ-1001', '', check_time), 'Duplicate receipt';
    ASSERT NOT pvz.place_in_cell('PVZ-1004', 'A-02', '0499', check_time + interval '1 hour', check_time);
    ASSERT NOT pvz.place_in_cell('PVZ-1003', 'A-02', '0499', check_time, check_time);
    ASSERT EXISTS (
        SELECT 1 FROM pvz.shipment_operation
        WHERE shipment_number = 'PVZ-1004' AND kind = 'receipt' AND status_after = 'rejected' AND note <> ''
    );

    -- DB-03: внешний ключ ячейки и частичный уникальный индекс кода
    BEGIN
        PERFORM pvz.place_in_cell('PVZ-1003', 'B-01', '0499', check_time + interval '1 hour', check_time);
        RAISE EXCEPTION 'Placement in an unknown cell must fail';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    BEGIN
        PERFORM pvz.place_in_cell('PVZ-1003', 'A-02', '0101', check_time + interval '1 hour', check_time);
        RAISE EXCEPTION 'Waiting shipments cannot share a pickup code';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    ASSERT (SELECT count(*) FROM pvz.shipment_operation) = 6;

    -- DB-04: неверный код, выдача, повторная выдача, переиспользование кода
    ASSERT NOT EXISTS (SELECT 1 FROM pvz.find_for_issue('101', check_time));
    ASSERT NOT pvz.confirm_issue('PVZ-1001', '101', check_time);
    ASSERT EXISTS (
        SELECT 1 FROM pvz.find_for_issue('0101', check_time)
        WHERE shipment_number = 'PVZ-1001' AND cell_code = 'A-01'
    );
    ASSERT pvz.confirm_issue('PVZ-1001', '0101', check_time);
    ASSERT NOT pvz.confirm_issue('PVZ-1001', '0101', check_time);
    ASSERT EXISTS (
        SELECT 1 FROM pvz.shipment WHERE shipment_number = 'PVZ-1001' AND status = 'issued' AND cell_code IS NULL
    );
    ASSERT (SELECT count(*) FROM pvz.shipment WHERE cell_code = 'A-01') = 1;
    ASSERT pvz.place_in_cell('PVZ-1003', 'A-02', '0101', check_time + interval '1 hour', check_time);

    -- DB-05: граница срока хранения (11:59:59 vs 12:00:00) и двухэтапный возврат
    ASSERT NOT EXISTS (SELECT 1 FROM pvz.list_expired_shipments(check_time - interval '1 second'));
    ASSERT EXISTS (SELECT 1 FROM pvz.find_for_issue('0102', check_time - interval '1 second'));
    ASSERT NOT EXISTS (SELECT 1 FROM pvz.find_for_issue('0102', check_time));
    ASSERT NOT pvz.confirm_issue('PVZ-1002', '0102', check_time), 'Issuance at the deadline';
    ASSERT EXISTS (
        SELECT 1 FROM pvz.list_expired_shipments(check_time) WHERE shipment_number = 'PVZ-1002'
    );
    ASSERT NOT pvz.prepare_return('PVZ-1002', check_time - interval '1 second');
    ASSERT NOT pvz.confirm_return('PVZ-1002', check_time);
    ASSERT pvz.prepare_return('PVZ-1002', check_time);
    ASSERT NOT pvz.prepare_return('PVZ-1002', check_time);
    ASSERT EXISTS (
        SELECT 1 FROM pvz.shipment
        WHERE shipment_number = 'PVZ-1002' AND status = 'return_pending' AND cell_code = 'A-01'
    );
    ASSERT NOT EXISTS (SELECT 1 FROM pvz.list_expired_shipments(check_time));
    ASSERT pvz.confirm_return('PVZ-1002', check_time + interval '5 minutes');
    ASSERT NOT pvz.confirm_return('PVZ-1002', check_time + interval '5 minutes');
    ASSERT EXISTS (
        SELECT 1 FROM pvz.shipment WHERE shipment_number = 'PVZ-1002' AND status = 'returned' AND cell_code IS NULL
    );
    ASSERT (SELECT count(*) FROM pvz.shipment_operation WHERE kind IN ('issue', 'prepare_return', 'return')) = 3;
    ASSERT (SELECT count(*) FROM pvz.shipment_operation) = 10;
END;
$$;

ROLLBACK;
\echo DB-01 [OK]: A journal write failure preserves the shipment status and cell.
\echo DB-02 [OK]: Duplicate receipt, placement of a rejected shipment, and an invalid deadline are rejected.
\echo DB-03 [OK]: The cell foreign key and the partial unique index on pickup codes are enforced.
\echo DB-04 [OK]: Issuing a shipment succeeds once and releases its pickup code for reuse.
\echo DB-05 [OK]: Pickup is blocked at the deadline and the two-step return succeeds.
SELECT 'All PVZ SQL checks passed.' AS result;