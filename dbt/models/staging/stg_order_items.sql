-- One row per item within an order. The grain is order_id with order_item_id; neither
-- column is unique on its own, which is why the test for it is a query in dbt/tests/
-- rather than a `unique` on a column.
--
-- shipping_limit_date keeps its value and deserves a warning rather than a
-- transformation: it reaches 2020-04-09, eighteen months past the last order in the
-- data. No model downstream may assume it falls inside the order window.
--
-- It becomes a DATETIME for the reason stg_orders.sql sets out at length: the source
-- carries no timezone, so a type that names one is a claim the files do not support.

select
    order_id,
    order_item_id,
    product_id,
    seller_id,
    datetime(shipping_limit_date) as shipping_limit_date,
    price,
    freight_value,
    order_purchase_date

from {{ source('raw', 'order_items') }}
