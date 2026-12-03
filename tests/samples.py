"""Small source files, written from the schema's own column order.

A header built from `table.csv_columns` means adding a column to a table cannot leave
these tests quietly reading the wrong file shape.
"""

from olist_pipeline import schemas

GOOD_ORDER = {
    "order_id": "a" * 32,
    "customer_id": "b" * 32,
    "order_status": "delivered",
    "order_purchase_timestamp": "2017-05-16 15:05:35",
    "order_approved_at": "2017-05-16 15:22:12",
    "order_delivered_carrier_date": "2017-05-17 11:05:00",
    "order_delivered_customer_date": "2017-05-22 18:21:10",
    "order_estimated_delivery_date": "2017-06-06 00:00:00",
}
GOOD_ITEM = {
    "order_id": "a" * 32,
    "order_item_id": "1",
    "product_id": "c" * 32,
    "seller_id": "d" * 32,
    "shipping_limit_date": "2017-05-23 15:05:35",
    "price": "58.90",
    "freight_value": "13.29",
}
GOOD_SELLER = {
    "seller_id": "d" * 32,
    "seller_zip_code_prefix": "01003",
    "seller_city": "sao paulo",
    "seller_state": "SP",
}
EXAMPLES = {"orders": GOOD_ORDER, "order_items": GOOD_ITEM, "sellers": GOOD_SELLER}


def write_table(data_dir, table_name, *rows):
    """Write one source file, taking its header from the schema itself."""
    table = schemas.table(table_name)
    example = EXAMPLES[table_name]
    lines = [",".join(table.csv_columns)]
    for overrides in rows:
        row = {**example, **overrides}
        lines.append(",".join(row[column] for column in table.csv_columns))
    path = data_dir / table.source_file
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def order(order_id, purchased):
    """An order whose other timestamps move with its purchase, so no rule refuses it.

    The validator rejects an order approved or delivered before it was purchased, so
    an example row with fixed dates would be quarantined the moment the purchase
    moves to another day — and the tests would be counting the wrong thing.
    """
    return {
        "order_id": order_id,
        "order_purchase_timestamp": purchased,
        "order_approved_at": purchased,
        "order_delivered_carrier_date": purchased,
        "order_delivered_customer_date": purchased,
        "order_estimated_delivery_date": f"{purchased[:10]} 00:00:00",
    }


def item(order_id, item_id="1"):
    return {"order_id": order_id, "order_item_id": item_id}
