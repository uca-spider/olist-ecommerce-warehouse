-- One row per month of purchase, from 2016-09 to 2018-10. This is the first model in
-- the project built for a reader rather than for a question, and that changes what
-- belongs in it: every figure a tile or a line needs, already aggregated, so that
-- nothing is computed inside Looker Studio where it would carry no test and no history.
--
-- Three populations live in each row and they are named rather than mixed. order_count
-- is every order placed. The delivered_ columns count only orders that reached the
-- customer, because the 625 canceled and 609 unavailable orders carry R$97,243 between
-- them, and money that may yet be refunded is not revenue. comparable_order_count is
-- the orders that can be judged late at all: the ones holding both a delivery and an
-- estimate. Dividing by the wrong one of those three is the easiest wrong number to
-- publish, so each is its own column and nothing here hides which it used.
--
-- average_review_score is an average of per-order averages, which weights a one-review
-- order the same as a three-review one. That is the right weighting for "how did
-- customers feel about their orders" and the wrong one for "how were reviews scored".
-- agg_review_by_lateness answers the second, over reviews, and the two will not agree.
--
-- late_rate is correct at this grain and meaningless away from it. Summed or averaged
-- across months it answers nothing, because a month with 200 orders would count as much
-- as a month with 7,000. A total across months divides the summed counts instead.

select
    date_trunc(order_purchase_date, month) as order_month,

    count(*) as order_count,
    countif(order_status = 'delivered') as delivered_order_count,

    sum(if(order_status = 'delivered', items_price, null)) as delivered_items_price,
    sum(if(order_status = 'delivered', freight_value, null)) as delivered_freight_value,

    countif(days_late is not null) as comparable_order_count,
    countif(is_late) as late_order_count,
    safe_divide(countif(is_late), countif(days_late is not null)) as late_rate,

    countif(review_count > 0) as reviewed_order_count,
    avg(average_review_score) as average_review_score

from {{ ref('fct_orders') }}
group by order_month
