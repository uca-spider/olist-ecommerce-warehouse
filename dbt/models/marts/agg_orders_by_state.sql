-- One row per customer state. The same measures as agg_orders_monthly, cut by place
-- instead of by time, and the two are deliberately not one model: a table at month and
-- state together would be a fact table with 26 times 27 rows that a reader has to
-- aggregate before any of it means anything, which is the thing these models exist to
-- avoid.
--
-- The state is the customer's, not the seller's. An order has exactly one customer and
-- may have several sellers, so seller state is a question for fct_order_items and
-- dim_sellers, not for a model at order grain.
--
-- The join to dim_customers is an inner join, and it is safe for the reason the one in
-- fct_order_items is: fct_orders carries a relationships test on customer_id, and
-- `dbt build` runs it before this model is built. It is also, unusually, a join whose
-- key is unique on both sides - one customer_id is one order - so it cannot fan out.
--
-- Reading this table, expect SP to dominate everything by volume and to be among the
-- best on lateness, because it is where the sellers are. The interesting rows are the
-- small ones, and they are the reason order_count sits beside late_rate: a state with
-- 50 orders and a terrible rate is 50 orders.

with orders as (

    select * from {{ ref('fct_orders') }}

),

customers as (

    select
        customer_id,
        customer_state

    from {{ ref('dim_customers') }}

)

select
    customers.customer_state,

    count(*) as order_count,
    countif(orders.order_status = 'delivered') as delivered_order_count,

    sum(if(orders.order_status = 'delivered', orders.items_price, null))
        as delivered_items_price,
    sum(if(orders.order_status = 'delivered', orders.freight_value, null))
        as delivered_freight_value,

    countif(orders.days_late is not null) as comparable_order_count,
    countif(orders.is_late) as late_order_count,
    safe_divide(countif(orders.is_late), countif(orders.days_late is not null))
        as late_rate,

    avg(orders.days_to_deliver) as average_days_to_deliver,
    avg(orders.days_promised) as average_days_promised,

    countif(orders.review_count > 0) as reviewed_order_count,
    avg(orders.average_review_score) as average_review_score

from orders
inner join customers on orders.customer_id = customers.customer_id
group by customers.customer_state
