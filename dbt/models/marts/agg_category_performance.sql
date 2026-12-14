-- One row per product category, which is the only one of these four models that cannot
-- be built from fct_orders. A category belongs to a product, a product belongs to an
-- item, and an order may hold items from several categories; asking this question at
-- order grain would mean choosing one category per order and calling it the order's.
-- So it is built at item grain, and the consequence is stated rather than hidden:
-- order_count here counts distinct orders that touched the category, and the same order
-- appears in several rows. Those counts do not sum to 99,441 and are not supposed to.
--
-- The category stays null for products that have none. dim_products already falls back
-- to the Portuguese name where only the translation is missing, so a null here means the
-- source itself had no category for that product - 610 of 32,951 of them. Labelling that
-- row "uncategorised" would invent a category that nobody sells anything in.
--
-- Money is delivered-only, as everywhere in these four, so the figures agree with
-- agg_orders_monthly when summed across every category and month.

with items as (

    select * from {{ ref('fct_order_items') }}

),

products as (

    select
        product_id,
        product_category

    from {{ ref('dim_products') }}

)

select
    products.product_category,

    count(*) as item_count,
    count(distinct items.order_id) as order_count,
    count(distinct items.product_id) as product_count,
    count(distinct items.seller_id) as seller_count,

    countif(items.order_status = 'delivered') as delivered_item_count,
    sum(if(items.order_status = 'delivered', items.price, null)) as delivered_items_price,
    sum(if(items.order_status = 'delivered', items.freight_value, null))
        as delivered_freight_value,
    avg(if(items.order_status = 'delivered', items.price, null)) as average_item_price

from items
inner join products on items.product_id = products.product_id
group by products.product_category
