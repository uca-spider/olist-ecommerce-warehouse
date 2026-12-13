-- The one model in this layer that removes rows, and the only one that needed a
-- decision rather than a column list.
--
-- The raw table holds 1,000,163 coordinate observations, of which 261,831 are exact
-- duplicates of an earlier row. The raw layer keeps them because the pipeline loads
-- what arrived; the profile records them and says deduplicating belongs here. So this
-- model is `select distinct`, and it should come to 738,332 rows.
--
-- Two things it deliberately does not do:
--
-- It does not collapse to one row per zip prefix. There are 19,015 distinct prefixes
-- behind those rows, so a lookup table would have to pick or average coordinates, and
-- that is an aggregation with a defensible answer either way. It belongs in a model
-- that says which it chose, not in a view named `stg_`.
--
-- It does not drop the 42 rows whose coordinates fall outside Brazil, one of them at
-- latitude 45.07 and longitude 121.105, which is in China. They are wrong, but they are
-- 42 of 738,332, and clipping them here would make them invisible to the model that
-- ought to decide what to do about them.

select distinct
    geolocation_zip_code_prefix,
    geolocation_lat,
    geolocation_lng,
    geolocation_city,
    geolocation_state

from {{ source('raw', 'geolocation') }}
