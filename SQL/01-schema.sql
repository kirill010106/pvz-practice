BEGIN;

CREATE SCHEMA pvz;

CREATE TYPE pvz.shipment_status AS ENUM (
    'accepted', 'rejected', 'waiting', 'issued', 'return_pending', 'returned'
);

CREATE TYPE pvz.operation_kind AS ENUM (
    'receipt', 'placement', 'issue', 'prepare_return', 'return'
);

CREATE TABLE pvz.storage_cell (
    cell_code text PRIMARY KEY,
    CONSTRAINT storage_cell_code_valid CHECK (cell_code <> '' AND cell_code = btrim(cell_code))
);

CREATE TABLE pvz.shipment (
    shipment_number text PRIMARY KEY,
    status pvz.shipment_status NOT NULL,
    pickup_code text,
    storage_deadline timestamptz,
    cell_code text REFERENCES pvz.storage_cell (cell_code),
    CONSTRAINT shipment_number_valid CHECK (shipment_number <> '' AND shipment_number = btrim(shipment_number)),
    CONSTRAINT shipment_code_valid CHECK (pickup_code <> '' AND pickup_code = btrim(pickup_code)),
    CONSTRAINT shipment_deadline_finite CHECK (isfinite(storage_deadline)),
    CONSTRAINT shipment_pickup_details CHECK (
        (status IN ('accepted', 'rejected')) = (pickup_code IS NULL)
        AND (pickup_code IS NULL) = (storage_deadline IS NULL)
    ),
    CONSTRAINT shipment_cell_required CHECK (
        (status IN ('waiting', 'return_pending')) = (cell_code IS NOT NULL)
    )
);

CREATE TABLE pvz.shipment_operation (
    operation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shipment_number text NOT NULL REFERENCES pvz.shipment (shipment_number),
    kind pvz.operation_kind NOT NULL,
    occurred_at timestamptz NOT NULL CHECK (isfinite(occurred_at)),
    status_after pvz.shipment_status NOT NULL,
    note text NOT NULL DEFAULT '',
    CONSTRAINT operation_status_matches_kind CHECK (
        CASE kind
            WHEN 'receipt' THEN status_after IN ('accepted', 'rejected')
            WHEN 'placement' THEN status_after = 'waiting'
            WHEN 'issue' THEN status_after = 'issued'
            WHEN 'prepare_return' THEN status_after = 'return_pending'
            WHEN 'return' THEN status_after = 'returned'
        END
    ),
    CONSTRAINT operation_rejection_reason_required CHECK (status_after <> 'rejected' OR btrim(note) <> '')
);

CREATE UNIQUE INDEX shipment_waiting_code_unique ON pvz.shipment (pickup_code)
    WHERE status = 'waiting';
CREATE INDEX shipment_waiting_deadline_idx ON pvz.shipment (storage_deadline, shipment_number)
    WHERE status = 'waiting';
CREATE INDEX shipment_cell_idx ON pvz.shipment (cell_code);
CREATE INDEX shipment_operation_history_idx ON pvz.shipment_operation (shipment_number, operation_id);

CREATE FUNCTION pvz.register_receipt(
    p_number text, p_discrepancy text DEFAULT '', p_at timestamptz DEFAULT clock_timestamp()
)
RETURNS boolean
LANGUAGE sql
AS $$
    WITH changed AS (
        INSERT INTO pvz.shipment (shipment_number, status)
        VALUES (p_number, CASE WHEN btrim(coalesce(p_discrepancy, '')) = ''
                        THEN 'accepted'::pvz.shipment_status ELSE 'rejected'::pvz.shipment_status END)
        ON CONFLICT (shipment_number) DO NOTHING
        RETURNING shipment_number, status
    ), logged AS (
        INSERT INTO pvz.shipment_operation (shipment_number, kind, occurred_at, status_after, note)
        SELECT shipment_number, 'receipt', p_at, status, btrim(coalesce(p_discrepancy, '')) FROM changed
        RETURNING operation_id
    )
    SELECT EXISTS (SELECT 1 FROM logged);
$$;

CREATE FUNCTION pvz.place_in_cell(
    p_number text, p_cell text, p_code text, p_deadline timestamptz,
    p_at timestamptz DEFAULT clock_timestamp()
)
RETURNS boolean
LANGUAGE sql
AS $$
    WITH changed AS (
        UPDATE pvz.shipment
        SET status = 'waiting', cell_code = p_cell, pickup_code = p_code, storage_deadline = p_deadline
        WHERE shipment_number = p_number AND status = 'accepted' AND p_deadline > p_at
        RETURNING shipment_number, status, cell_code
    ), logged AS (
        INSERT INTO pvz.shipment_operation (shipment_number, kind, occurred_at, status_after, note)
        SELECT shipment_number, 'placement', p_at, status, cell_code FROM changed
        RETURNING operation_id
    )
    SELECT EXISTS (SELECT 1 FROM logged);
$$;

CREATE FUNCTION pvz.find_for_issue(p_code text, p_at timestamptz DEFAULT clock_timestamp())
RETURNS TABLE (shipment_number text, cell_code text, storage_deadline timestamptz)
LANGUAGE sql STABLE
AS $$
    SELECT s.shipment_number, s.cell_code, s.storage_deadline
    FROM pvz.shipment s
    WHERE s.status = 'waiting' AND s.pickup_code = p_code AND s.storage_deadline > p_at;
$$;

CREATE FUNCTION pvz.confirm_issue(
    p_number text, p_code text, p_at timestamptz DEFAULT NULL
)
RETURNS boolean
LANGUAGE plpgsql
AS $$
DECLARE
    checked_at timestamptz;
BEGIN
    PERFORM 1 FROM pvz.shipment
    WHERE shipment_number = p_number AND status = 'waiting'
      AND pickup_code = p_code FOR UPDATE;
    IF NOT FOUND THEN RETURN false; END IF;

    checked_at := coalesce(p_at, clock_timestamp());
    UPDATE pvz.shipment SET status = 'issued', cell_code = NULL
    WHERE shipment_number = p_number AND storage_deadline > checked_at;
    IF NOT FOUND THEN RETURN false; END IF;

    INSERT INTO pvz.shipment_operation
        (shipment_number, kind, occurred_at, status_after)
    VALUES (p_number, 'issue', checked_at, 'issued');
    RETURN true;
END;
$$;

CREATE FUNCTION pvz.list_expired_shipments(p_at timestamptz DEFAULT clock_timestamp())
RETURNS TABLE (shipment_number text, cell_code text, storage_deadline timestamptz)
LANGUAGE sql STABLE
AS $$
    SELECT s.shipment_number, s.cell_code, s.storage_deadline
    FROM pvz.shipment s
    WHERE s.status = 'waiting' AND s.storage_deadline <= p_at
    ORDER BY s.storage_deadline, s.shipment_number;
$$;

CREATE FUNCTION pvz.prepare_return(p_number text, p_at timestamptz DEFAULT clock_timestamp())
RETURNS boolean
LANGUAGE sql
AS $$
    WITH changed AS (
        UPDATE pvz.shipment
        SET status = 'return_pending'
        WHERE shipment_number = p_number AND status = 'waiting' AND storage_deadline <= p_at
        RETURNING shipment_number, status
    ), logged AS (
        INSERT INTO pvz.shipment_operation (shipment_number, kind, occurred_at, status_after)
        SELECT shipment_number, 'prepare_return', p_at, status FROM changed
        RETURNING operation_id
    )
    SELECT EXISTS (SELECT 1 FROM logged);
$$;

CREATE FUNCTION pvz.confirm_return(p_number text, p_at timestamptz DEFAULT clock_timestamp())
RETURNS boolean
LANGUAGE sql
AS $$
    WITH changed AS (
        UPDATE pvz.shipment
        SET status = 'returned', cell_code = NULL
        WHERE shipment_number = p_number AND status = 'return_pending'
        RETURNING shipment_number, status
    ), logged AS (
        INSERT INTO pvz.shipment_operation (shipment_number, kind, occurred_at, status_after)
        SELECT shipment_number, 'return', p_at, status FROM changed
        RETURNING operation_id
    )
    SELECT EXISTS (SELECT 1 FROM logged);
$$;

COMMIT;
