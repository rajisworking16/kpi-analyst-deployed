-- order_lines: the one view every catalogue metric reads from.
--
-- Grain: one row per order item. Orders with no items (mostly canceled or
-- unavailable) are kept with NULL item columns, so cancellation rate can be computed
-- from the same view. Order-level values (status, dates, review, payment type) repeat
-- on each item row; metric templates collapse to one row per order before aggregating.
--
-- Choices (kept the same as v1 so the v1 comparison measures the same thing):
--   * payment_type  = the payment type with the largest total value on the order
--   * review_score  = mean of the order's review scores (a few orders have several)
--   * is_late       = delivered calendar date after the estimated calendar date
--   * category      = English category name, else Portuguese name, else 'unknown'

CREATE OR REPLACE VIEW order_lines AS
WITH order_review AS (
    SELECT order_id, AVG(review_score) AS review_score
    FROM reviews
    GROUP BY order_id
),
payment_totals AS (
    SELECT order_id, payment_type, SUM(payment_value) AS total_value
    FROM payments
    GROUP BY order_id, payment_type
),
order_payment AS (
    SELECT order_id,
           arg_max(payment_type, total_value) AS payment_type,
           SUM(total_value) AS payment_value
    FROM payment_totals
    GROUP BY order_id
)
SELECT
    o.order_id,
    o.order_status,
    o.order_purchase_timestamp,
    strftime(o.order_purchase_timestamp, '%Y-%m') AS order_month,
    date_diff('second', o.order_purchase_timestamp, o.order_delivered_customer_date)
        / 86400.0 AS delivery_days,
    CASE
        WHEN o.order_delivered_customer_date IS NULL THEN NULL
        WHEN CAST(o.order_delivered_customer_date AS DATE)
             > CAST(o.order_estimated_delivery_date AS DATE) THEN 1
        ELSE 0
    END AS is_late,
    c.customer_unique_id,
    c.customer_state,
    i.order_item_id,
    i.seller_id,
    s.seller_state,
    COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
    i.price,
    i.freight_value,
    op.payment_type,
    op.payment_value,
    r.review_score
FROM orders o
LEFT JOIN order_items i ON i.order_id = o.order_id
LEFT JOIN customers c ON c.customer_id = o.customer_id
LEFT JOIN sellers s ON s.seller_id = i.seller_id
LEFT JOIN products p ON p.product_id = i.product_id
LEFT JOIN category_translation t ON t.product_category_name = p.product_category_name
LEFT JOIN order_review r ON r.order_id = o.order_id
LEFT JOIN order_payment op ON op.order_id = o.order_id;
