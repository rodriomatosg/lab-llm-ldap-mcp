-- =====================================================================
-- Base de datos "olist" del laboratorio
-- =====================================================================
-- Se ejecuta en tres partes, con usuarios distintos:
--   Parte 1, como postgres:     sudo -u postgres psql
--   (entre la 1 y la 2, carga los CSV con datos/cargar_olist.py)
--   Parte 2, como olist_admin:  psql -h localhost -U olist_admin -d olist
--   Parte 3, como postgres:     sudo -u postgres psql -d olist
-- Antes de ejecutarlo, cambia las dos contraseñas 'CAMBIAR'.
-- =====================================================================


-- ---------------------------------------------------------------------
-- Parte 1. Base de datos y su dueño
-- ---------------------------------------------------------------------
CREATE ROLE olist_admin LOGIN PASSWORD 'CAMBIAR';
CREATE DATABASE olist OWNER olist_admin;


-- ---------------------------------------------------------------------
-- Parte 2. Claves, relaciones y tabla de códigos postales
-- ---------------------------------------------------------------------
BEGIN;

-- Claves primarias
ALTER TABLE orders         ADD PRIMARY KEY (order_id);
ALTER TABLE customers      ADD PRIMARY KEY (customer_id);
ALTER TABLE products       ADD PRIMARY KEY (product_id);
ALTER TABLE sellers        ADD PRIMARY KEY (seller_id);
ALTER TABLE order_items    ADD PRIMARY KEY (order_id, order_item_id);
ALTER TABLE order_payments ADD PRIMARY KEY (order_id, payment_sequential);
ALTER TABLE product_category_name_translation ADD PRIMARY KEY (product_category_name);

-- Categorías de products que no tienen traducción: se añaden con su
-- nombre en portugués para poder crear la relación con products
INSERT INTO product_category_name_translation (product_category_name, product_category_name_english)
SELECT DISTINCT p.product_category_name, p.product_category_name
FROM products p
LEFT JOIN product_category_name_translation t USING (product_category_name)
WHERE p.product_category_name IS NOT NULL
  AND t.product_category_name IS NULL;

-- Claves foráneas
ALTER TABLE orders         ADD FOREIGN KEY (customer_id) REFERENCES customers;
ALTER TABLE order_items    ADD FOREIGN KEY (order_id)    REFERENCES orders;
ALTER TABLE order_items    ADD FOREIGN KEY (product_id)  REFERENCES products;
ALTER TABLE order_items    ADD FOREIGN KEY (seller_id)   REFERENCES sellers;
ALTER TABLE order_payments ADD FOREIGN KEY (order_id)    REFERENCES orders;
ALTER TABLE order_reviews  ADD FOREIGN KEY (order_id)    REFERENCES orders;
ALTER TABLE products       ADD FOREIGN KEY (product_category_name)
  REFERENCES product_category_name_translation;

-- Relaciones obligatorias
ALTER TABLE orders      ALTER COLUMN customer_id SET NOT NULL;
ALTER TABLE order_items ALTER COLUMN product_id  SET NOT NULL;
ALTER TABLE order_items ALTER COLUMN seller_id   SET NOT NULL;

-- Una fila por código postal, con las coordenadas medias.
-- geolocation tiene varias filas por código y no puede tener clave
-- primaria. No se declaran claves foráneas hacia zip_codes porque hay
-- clientes y vendedores con códigos que no aparecen en geolocation.
CREATE TABLE zip_codes AS
SELECT geolocation_zip_code_prefix AS zip_code_prefix,
       AVG(geolocation_lat)   AS lat,
       AVG(geolocation_lng)   AS lng,
       MIN(geolocation_city)  AS city,
       MIN(geolocation_state) AS state
FROM geolocation
GROUP BY geolocation_zip_code_prefix;

ALTER TABLE zip_codes ADD PRIMARY KEY (zip_code_prefix);

COMMIT;


-- ---------------------------------------------------------------------
-- Parte 3. Usuario de solo lectura para el servidor MCP
-- ---------------------------------------------------------------------
CREATE ROLE lector LOGIN PASSWORD 'CAMBIAR';
GRANT CONNECT ON DATABASE olist TO lector;
GRANT USAGE ON SCHEMA public TO lector;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO lector;
ALTER DEFAULT PRIVILEGES FOR ROLE olist_admin IN SCHEMA public
  GRANT SELECT ON TABLES TO lector;
ALTER ROLE lector SET default_transaction_read_only = on;
ALTER ROLE lector SET statement_timeout = '10s';
