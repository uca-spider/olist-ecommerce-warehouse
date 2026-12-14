-- One row per lateness bucket: the model the second page of the dashboard exists for.
-- It answers whether a late delivery costs Olist its reviews, and it is the only one of
-- these four measured over reviews rather than over orders.
--
-- That choice matters. fct_orders carries average_review_score, an average per order, so
-- a bucket built from it would weight an order with one review the same as an order with
-- three. Here the grain of the measurement is the review, which is what a question about
-- scoring is actually about, and one_star_count is an exact count rather than something
-- inferred from an average. The join multiplies orders that carry several reviews, and
-- at this grain that is the correct behaviour rather than a fan-out.
--
-- Only orders that can be judged late at all are in scope, which drops every review
-- belonging to an order with no delivery date. review_count will therefore come in under
-- the 99,224 reviews the data holds, and the gap is the undelivered orders.
--
-- The bucket boundaries come from measuring days_late over fct_orders rather than from
-- taste: of the 96,476 comparable orders, 88,649 arrive early, 1,292 arrive during the
-- promised day, and 6,535 arrive after it, split 1,870 at one to three days, 1,802 at
-- four to seven, and 2,863 beyond that. Early is cut at eight days because the median
-- comparable order arrives twelve days early, so a single early bucket would hold nine
-- rows in ten and say nothing. Arriving during the promised day is its own bucket and
-- not a late one: a promise made as a day is kept by arriving inside it, which is the
-- distinction the profiler originally missed.
--
-- bucket_order exists because a chart has to put these in order and the labels sort
-- alphabetically. It is the column the dashboard sorts on; lateness_bucket is the one it
-- shows.

with orders as (

    select
        order_id,
        days_late

    from {{ ref('fct_orders') }}
    where days_late is not null

),

reviews as (

    select
        order_id,
        review_score

    from {{ ref('stg_order_reviews') }}

),

bucketed as (

    select
        case
            when orders.days_late <= -8 then 1
            when orders.days_late < 0 then 2
            when orders.days_late = 0 then 3
            when orders.days_late <= 3 then 4
            when orders.days_late <= 7 then 5
            else 6
        end as bucket_order,

        case
            when orders.days_late <= -8 then 'eight or more days early'
            when orders.days_late < 0 then 'one to seven days early'
            when orders.days_late = 0 then 'on the promised day'
            when orders.days_late <= 3 then 'one to three days late'
            when orders.days_late <= 7 then 'four to seven days late'
            else 'eight or more days late'
        end as lateness_bucket,

        orders.order_id,
        reviews.review_score

    from orders
    inner join reviews on orders.order_id = reviews.order_id

)

select
    bucket_order,
    lateness_bucket,

    count(*) as review_count,
    count(distinct order_id) as order_count,

    avg(review_score) as average_review_score,
    countif(review_score = 1) as one_star_count,
    countif(review_score = 5) as five_star_count,
    safe_divide(countif(review_score = 1), count(*)) as one_star_share

from bucketed
group by bucket_order, lateness_bucket
order by bucket_order
