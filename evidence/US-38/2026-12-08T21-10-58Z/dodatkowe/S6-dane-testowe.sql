-- Dane syntetyczne do przebiegu S6 z 08.12.2026 (tylko laboratorium; tymczasowo, do czasu make seed z US-13):
-- 2000 zamówień po 3 pozycje. Wymaga tabel z db/init/20-schema.sql (US-10, PR #59) w bazie orders.
SELECT setseed(0.38);
INSERT INTO customers (name) SELECT 'Klient testowy ' || g FROM generate_series(1, 200) g;
INSERT INTO products (sku, name, unit_price)
  SELECT 'SKU-' || lpad(g::text, 3, '0'), 'Produkt ' || g, round((1 + random() * 99)::numeric, 2)
  FROM generate_series(1, 50) g;
INSERT INTO orders (customer_id, status, total, created_at, updated_at)
  SELECT 1 + (g % 200), (ARRAY['new', 'confirmed', 'shipped'])[1 + g % 3], 0,
         now() - (2000 - g) * interval '1 minute', now() - (2000 - g) * interval '1 minute'
  FROM generate_series(1, 2000) g;
INSERT INTO order_items (order_id, line_no, sku, quantity, unit_price)
  SELECT o.id, l, p.sku, 1 + (o.id + l) % 5, p.unit_price
  FROM orders o CROSS JOIN generate_series(1, 3) l
  JOIN products p ON p.sku = 'SKU-' || lpad((1 + (o.id * 7 + l * 13) % 50)::text, 3, '0');
UPDATE orders o SET total = s.t
  FROM (SELECT order_id, sum(quantity * unit_price) AS t FROM order_items GROUP BY order_id) s
 WHERE s.order_id = o.id;
SELECT count(*) AS zamowienia, (SELECT count(*) FROM order_items) AS pozycje FROM orders;
