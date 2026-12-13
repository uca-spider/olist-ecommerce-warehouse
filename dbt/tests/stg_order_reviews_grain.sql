-- Passes when no review_id and order_id pair appears twice. review_id alone does
-- repeat: 789 values account for 814 rows beyond the first, which is why the pair is
-- the key and why there is no `unique` test on review_id anywhere in this project.

select
    review_id,
    order_id,
    count(*) as rows_for_the_pair

from {{ ref('stg_order_reviews') }}
group by review_id, order_id
having count(*) > 1
