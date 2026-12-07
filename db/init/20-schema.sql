-- Schemat bazy usługi zamówień (US-10). Uruchamiany po 10-roles.sql jako superużytkownik
-- na bazie `orders`. Uprawnienia roli app_rw (SELECT, INSERT, UPDATE; bez DELETE, TRUNCATE
-- i DDL) nadają ALTER DEFAULT PRIVILEGES z 10-roles.sql (dokument 05, rozdział 4).
-- Usuwanie zamówień nie istnieje ani w API, ani w uprawnieniach bazy (anulowanie = status).

CREATE TABLE customers (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE products (
    sku        text PRIMARY KEY CHECK (sku ~ '^[A-Za-z0-9._-]{1,40}$'),
    name       text          NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price >= 0),
    active     boolean       NOT NULL DEFAULT true
);

CREATE TABLE orders (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint        NOT NULL REFERENCES customers (id),
    status      text          NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'confirmed', 'shipped', 'cancelled')),
    total       numeric(14,2) NOT NULL CHECK (total >= 0),
    created_at  timestamptz   NOT NULL DEFAULT now(),
    updated_at  timestamptz   NOT NULL DEFAULT now()
);
CREATE INDEX orders_customer_idx ON orders (customer_id, id DESC);
CREATE INDEX orders_status_idx   ON orders (status, id DESC);

CREATE TABLE order_items (
    order_id   bigint        NOT NULL REFERENCES orders (id),
    line_no    integer       NOT NULL CHECK (line_no > 0),
    sku        text          NOT NULL REFERENCES products (sku),
    quantity   integer       NOT NULL CHECK (quantity BETWEEN 1 AND 1000),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price >= 0),
    PRIMARY KEY (order_id, line_no)
);
