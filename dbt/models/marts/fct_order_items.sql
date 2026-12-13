-- One row per item within an order, which is the finest grain this warehouse has:
-- 112,650 rows against fct_orders' 99,441. Any question about products or sellers has
-- to be asked here, because an order that bought three products from two sellers
-- cannot answer it.
--
-- The order's own columns are carried alongside the item's. That is denormalisation and
-- it is the usual trade in a fact table at this grain: a question about items sold per
-- day should not need a join to find out which day, and order_purchase_date is one
-- column against the cost of every such query joining.
--
-- Only four of the order's columns come along, not all of them. The rest are one join
-- away in fct_orders, and copying the delivery timestamps onto 112,650 rows would
-- invite someone to average them.
--
-- The join is an inner join, which normally deserves suspicion in a fact table because
-- it subtracts rows without saying so. It is safe here for a reason that is checked
-- rather than assumed: stg_order_items carries a relationships test on order_id, and
-- `dbt build` runs a model's tests before anything downstream of it is built. An item
-- whose order went missing fails that test and this model never runs. With `dbt run`
-- followed by `dbt test` the same loss would be sitting in a table before anyone asked.

with items as (

    select * from {{ ref('stg_order_items') }}

),

orders as (

    select
        order_id,
        customer_id,
        order_status,
        order_purchase_date

    from {{ ref('stg_orders') }}

)

select
    items.order_id,
    items.order_item_id,

    items.product_id,
    items.seller_id,
    orders.customer_id,

    orders.order_status,
    orders.order_purchase_date,
    items.shipping_limit_date,

    items.price,
    items.freight_value,
    items.price + items.freight_value as item_total

from items
inner join orders on items.order_id = orders.order_id
