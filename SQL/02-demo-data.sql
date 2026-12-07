BEGIN;

INSERT INTO pvz.storage_cell (cell_code) VALUES ('A-01'), ('A-02'), ('A-03');

SELECT pvz.register_receipt('PVZ-1001', '', '2026-01-01 10:00+03');
SELECT pvz.register_receipt('PVZ-1002', '', '2026-01-01 10:00+03');
SELECT pvz.register_receipt('PVZ-1003', '', '2026-01-01 10:00+03');
SELECT pvz.register_receipt('PVZ-1004', 'Повреждена упаковка', '2026-01-01 10:00+03');

SELECT pvz.place_in_cell('PVZ-1001', 'A-01', '0101', '2026-01-01 12:30+03', '2026-01-01 10:10+03');
SELECT pvz.place_in_cell('PVZ-1002', 'A-01', '0102', '2026-01-01 12:00+03', '2026-01-01 10:10+03');

COMMIT;
