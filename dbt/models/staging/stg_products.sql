-- One row per product. Two gaps in here are distinct and worth not conflating: 610 rows
-- have no category, and the same 610 lack product_name_length, product_description_length
-- and product_photos_qty; a separate 2 rows lack weight and all three dimensions.
--
-- The two misspelled source columns, `product_name_lenght` and
-- `product_description_lenght`, were corrected on the way in. schemas.py holds the
-- source spelling next to the corrected name, so the fix happens once, at the edge,
-- rather than being carried through every layer.

select
    product_id,
    product_category_name,
    product_name_length,
    product_description_length,
    product_photos_qty,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm

from {{ source('raw', 'products') }}
