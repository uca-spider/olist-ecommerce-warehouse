-- One row per review. The grain is review_id with order_id: review_id alone repeats
-- across 789 values, accounting for 814 rows beyond the first.
--
-- This is the one model in the layer that changes a value rather than only selecting
-- it. 9,451 review messages and 1,998 titles carry leading or trailing whitespace. The
-- raw tables keep bytes as they arrived, which is the right rule for a raw layer, and
-- trimming is a transformation, which makes it this layer's job.
--
-- What is not done here is turning an empty comment into a null. A title that is only
-- whitespace becomes an empty string after trimming, and how many rows that affects was
-- never profiled, so the question of whether absent and empty should look the same is
-- left to whoever measures it.

select
    review_id,
    order_id,
    review_score,
    trim(review_comment_title) as review_comment_title,
    trim(review_comment_message) as review_comment_message,
    review_creation_date,
    review_answer_timestamp,
    order_purchase_date

from {{ source('raw', 'order_reviews') }}
