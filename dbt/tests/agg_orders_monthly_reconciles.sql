-- An aggregate must add up to the thing it aggregated. This is the same rule the loader
-- applies to a file and BigQuery, applied one layer higher: every order in fct_orders
-- lands in exactly one month here, and the money follows it.
--
-- It is the only test on this model that can fail. The `unique` on order_month is
-- guaranteed by the GROUP BY that produced it, so it documents the grain and tests
-- nothing. This one catches a GROUP BY that drops rows, a date_trunc over a nullable
-- column, and an `if` whose condition drifts away from the one the model intended.
--
-- The money comparison is exact rather than approximate because price and freight are
-- NUMERIC in the raw tables. Reconciling two sums of FLOAT64 would need a tolerance, and
-- a tolerance is a place for a real discrepancy to hide.
--
-- `is distinct from` rather than `!=`, and that is the difference between a test and a
-- test that works. `!=` returns null when either side is null, WHERE discards a null,
-- and a discarded row is a passing test: an aggregate that produced no revenue at all
-- while the fact table held millions would slip through silently. `is distinct from`
-- returns true there, which is the answer the test was asking for.
--
-- agg_review_by_lateness has no test of this kind, deliberately. Reconciling it means
-- recomputing the join it is built from, and a test that repeats the model's own
-- arithmetic agrees with it by construction. Its buckets come from a CASE with an ELSE,
-- so every row lands in exactly one of them and there is nothing left to check.

with aggregated as (

    select
        sum(order_count) as order_count,
        sum(delivered_order_count) as delivered_order_count,
        sum(comparable_order_count) as comparable_order_count,
        sum(late_order_count) as late_order_count,
        sum(delivered_items_price) as delivered_items_price

    from {{ ref('agg_orders_monthly') }}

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
