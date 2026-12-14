-- The same reconciliation as agg_orders_monthly_reconciles, and here it guards
-- something that model does not have: a join. agg_orders_by_state inner joins
-- dim_customers to find the state, and an inner join is how rows disappear quietly. If
-- a customer_id ever fails to match, the totals stop adding up and this test says so,
-- in the same breath and with the same numbers as the relationships test on
-- fct_orders.customer_id but from the other direction - that test asks whether every
-- order has a customer, this one asks whether every order survived the join to one.

with aggregated as (

    select
        sum(order_count) as order_count,
        sum(delivered_order_count) as delivered_order_count,
        sum(comparable_order_count) as comparable_order_count,
        sum(late_order_count) as late_order_count,
        sum(delivered_items_price) as delivered_items_price

    from {{ ref('agg_orders_by_state') }}

),

direct as (

    select
        count(*) as order_count,
        countif(order_status = 'delivered') as delivered_order_count,
        countif(days_late is not null) as comparable_order_count,
        countif(is_late) as late_order_count,
        sum(if(order_status = 'delivered', items_price, null)) as delivered_items_price

    from {{ ref('fct_orders') }}

)

select
    aggregated.order_count as aggregated_order_count,
    direct.order_count as direct_order_count,
    aggregated.delivered_order_count as aggregated_delivered_order_count,
    direct.delivered_order_count as direct_delivered_order_count,
    aggregated.comparable_order_count as aggregated_comparable_order_count,
    direct.comparable_order_count as direct_comparable_order_count,
    aggregated.late_order_count as aggregated_late_order_count,
    direct.late_order_count as direct_late_order_count,
    aggregated.delivered_items_price as aggregated_delivered_items_price,
    direct.delivered_items_price as direct_delivered_items_price

from aggregated
cross join direct
where aggregated.order_count is distinct from direct.order_count
    or aggregated.delivered_order_count is distinct from direct.delivered_order_count
    or aggregated.comparable_order_count is distinct from direct.comparable_order_count
    or aggregated.late_order_count is distinct from direct.late_order_count
    or aggregated.delivered_items_price is distinct from direct.delivered_items_price
