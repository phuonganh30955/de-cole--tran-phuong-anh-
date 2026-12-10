-- =============================================================================
-- GlobalMart - Bảng tổng hợp DOANH THU THUẦN theo NGÀY x DANH MỤC SẢN PHẨM
-- Dialect : DuckDB (đọc thẳng CSV trong raw_data/). Chạy từ thư mục ab_test_baseline:
--           duckdb globalmart.duckdb < sql/agg_daily_category_net_revenue.sql
-- Grain   : 1 dòng = 1 ngày đặt hàng (giờ VN) x 1 danh mục đã chuẩn hoá
-- Nguồn   : orders_raw.csv, products.csv (+ customers.csv, blacklist_customers.txt
--           để kiểm định theo quy tắc nghiệp vụ mục 3 của đặc tả Module 01)
--
-- Quy tắc áp dụng (MO_TA_NGHIEP_VU_MODULE_01.md):
--   R1  Chuẩn hoá: unit_price "99,000" / " 49000 " / "99000 VND" -> BIGINT VND;
--       category trim + Title Case ("  ELECTRONICS " -> "Electronics").
--   R2  Khử trùng lặp Last-Write-Wins: mỗi order_id giữ bản ghi order_timestamp mới nhất.
--   R3  Hợp lệ: quantity > 0; discount_pct trong [0, 1]; order_timestamp parse được
--       và <= 2026-12-31; customer_id có trong customers.csv và không thuộc blacklist;
--       product_id có trong products.csv; unit_price đọc được và > 0.
--       Đơn lỗi KHÔNG bị xoá âm thầm: nằm trong bảng quarantine_orders kèm lý do.
--   R4  Chỉ đơn hợp lệ có trạng thái cuối = PAID;
--       net_amount = round(quantity * unit_price * (1 - discount_pct)).
--   Ngày doanh thu = ngày TẠO đơn (timestamp sớm nhất của order_id), không phải ngày
--   của bản ghi cập nhật trạng thái cuối cùng.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 1. STAGING: đọc toàn bộ dạng VARCHAR rồi tự ép kiểu có kiểm soát
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TEMP VIEW stg_orders AS
SELECT
    upper(trim(order_id))                                        AS order_id,
    upper(trim(customer_id))                                     AS customer_id,
    upper(trim(product_id))                                      AS product_id,
    TRY_CAST(trim(quantity) AS INTEGER)                          AS quantity,
    -- "2,490,000" | " 49000 " | "99000 VND" -> 2490000 / 49000 / 99000
    TRY_CAST(
        regexp_replace(upper(unit_price), '(VND|,|\s)', '', 'g') AS BIGINT
    )                                                            AS unit_price,
    -- DECIMAL để tránh sai số float khi cộng dồn doanh thu lớn
    TRY_CAST(trim(discount_pct) AS DECIMAL(9, 4))                AS discount_pct,
    TRY_STRPTIME(trim(order_timestamp), '%Y-%m-%d %H:%M:%S')     AS order_ts,   -- giờ VN (UTC+7), không kèm múi giờ
    upper(trim(status))                                          AS status,
    upper(trim(channel))                                         AS channel,
    nullif(upper(trim(coupon_code)), '')                         AS coupon_code,
    order_timestamp                                              AS order_timestamp_raw,
    unit_price                                                   AS unit_price_raw
FROM read_csv('raw_data/orders_raw.csv', header = true, all_varchar = true);

CREATE OR REPLACE TEMP VIEW stg_products AS
SELECT
    upper(trim(product_id))                                      AS product_id,
    -- Title Case: viết hoa chữ cái đầu mỗi từ
    list_aggregate(
        list_transform(
            string_split(lower(regexp_replace(trim(category), '\s+', ' ', 'g')), ' '),
            lambda w: upper(left(w, 1)) || substr(w, 2)      -- cú pháp lambda DuckDB >= 1.3
        ),
        'string_agg', ' '
    )                                                            AS category,
    TRY_CAST(cost_price_vnd AS BIGINT)                           AS cost_price_vnd,
    lower(trim(is_active)) = 'true'                              AS is_active
FROM read_csv('raw_data/products.csv', header = true, all_varchar = true);

CREATE OR REPLACE TEMP VIEW stg_customers AS
SELECT DISTINCT upper(trim(customer_id)) AS customer_id
FROM read_csv('raw_data/customers.csv', header = true, all_varchar = true);

CREATE OR REPLACE TEMP VIEW stg_blacklist AS
SELECT DISTINCT upper(trim(customer_id, E' \t\r\n')) AS customer_id     -- file có CRLF
FROM read_csv('raw_data/blacklist_customers.txt', header = false,
              columns = {'customer_id': 'VARCHAR'})
WHERE trim(customer_id, E' \t\r\n') <> '';

-- ---------------------------------------------------------------------------
-- 2. DEDUP (R2) + KIỂM ĐỊNH (R3)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE int_orders_validated AS
WITH ranked AS (
    SELECT
        o.*,
        min(order_ts) OVER (PARTITION BY order_id)                       AS created_ts,
        count(*)      OVER (PARTITION BY order_id)                       AS n_versions,
        row_number()  OVER (PARTITION BY order_id
                            ORDER BY order_ts DESC NULLS LAST,
                                     status, unit_price_raw)             AS rn   -- tie-break tất định
    FROM stg_orders o
),
latest AS (
    SELECT * EXCLUDE (rn) FROM ranked WHERE rn = 1
)
SELECT
    l.*,
    p.category,
    p.cost_price_vnd,
    concat_ws(';',
        CASE WHEN l.quantity IS NULL OR l.quantity <= 0            THEN 'INVALID_QUANTITY'    END,
        CASE WHEN l.unit_price IS NULL OR l.unit_price <= 0        THEN 'INVALID_UNIT_PRICE'  END,
        CASE WHEN l.discount_pct IS NULL
               OR l.discount_pct NOT BETWEEN 0 AND 1              THEN 'INVALID_DISCOUNT'    END,
        CASE WHEN l.order_ts IS NULL                               THEN 'INVALID_TIMESTAMP'
             WHEN l.order_ts >= TIMESTAMP '2027-01-01 00:00:00'    THEN 'FUTURE_TIMESTAMP'    END,
        CASE WHEN c.customer_id IS NULL                            THEN 'UNKNOWN_CUSTOMER'    END,
        CASE WHEN b.customer_id IS NOT NULL                        THEN 'BLACKLISTED_CUSTOMER' END,
        CASE WHEN p.product_id IS NULL                             THEN 'UNKNOWN_PRODUCT'     END
    )                                                                    AS invalid_reasons
FROM latest l
LEFT JOIN stg_customers c ON c.customer_id = l.customer_id
LEFT JOIN stg_blacklist b ON b.customer_id = l.customer_id
LEFT JOIN stg_products  p ON p.product_id  = l.product_id;

-- Quarantine: đơn lỗi tách riêng kèm lý do, phục vụ kiểm toán dữ liệu
CREATE OR REPLACE TABLE quarantine_orders AS
SELECT order_id, customer_id, product_id, status, order_timestamp_raw, unit_price_raw,
       quantity, discount_pct, invalid_reasons
FROM int_orders_validated
WHERE invalid_reasons <> '';

-- ---------------------------------------------------------------------------
-- 3. MART: doanh thu thuần theo ngày x danh mục (R4)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE agg_daily_category_net_revenue AS
WITH paid_lines AS (
    SELECT
        CAST(created_ts AS DATE)                                         AS order_date,
        category,
        order_id,
        customer_id,
        quantity,
        CAST(quantity * unit_price AS BIGINT)                            AS gross_amount,
        -- round() trên DECIMAL: làm tròn half-up tới đồng, không sai số float
        CAST(round(quantity * unit_price * (1 - discount_pct)) AS BIGINT) AS net_amount,
        CAST(quantity * cost_price_vnd AS BIGINT)                        AS cogs_amount
    FROM int_orders_validated
    WHERE invalid_reasons = ''
      AND status = 'PAID'
)
SELECT
    order_date,
    category,
    count(DISTINCT order_id)                     AS paid_orders,
    count(DISTINCT customer_id)                  AS paying_customers,
    sum(quantity)                                AS units_sold,
    sum(gross_amount)                            AS gross_revenue_vnd,
    sum(gross_amount - net_amount)               AS discount_vnd,
    sum(net_amount)                              AS net_revenue_vnd,
    sum(cogs_amount)                             AS cogs_vnd,
    sum(net_amount - cogs_amount)                AS gross_profit_vnd,
    round(sum(net_amount - cogs_amount) / nullif(sum(net_amount), 0), 4)  AS gross_margin_pct,
    round(sum(net_amount) / count(DISTINCT order_id), 0)                  AS avg_order_value_vnd,
    now()                                        AS _loaded_at
FROM paid_lines
GROUP BY order_date, category
ORDER BY order_date, category;

-- ---------------------------------------------------------------------------
-- 4. KIỂM TRA CHẤT LƯỢNG (mỗi truy vấn phải trả 0 dòng)
-- ---------------------------------------------------------------------------
-- 4.1 Khoá grain duy nhất
SELECT 'dup_grain' AS failed_check, order_date, category, count(*) AS n
FROM agg_daily_category_net_revenue GROUP BY ALL HAVING count(*) > 1;

-- 4.2 Danh mục chỉ thuộc tập chuẩn (7 giá trị)
SELECT 'unexpected_category' AS failed_check, category
FROM agg_daily_category_net_revenue
WHERE category IS NULL
   OR category NOT IN ('Beauty','Books','Electronics','Fashion','Groceries','Home & Living','Sports')
GROUP BY ALL;

-- 4.3 Tổng mart = tổng đơn PAID hợp lệ (không mất / nhân bản dòng khi join)
SELECT 'total_mismatch' AS failed_check, *
FROM (
    SELECT (SELECT sum(net_revenue_vnd) FROM agg_daily_category_net_revenue) AS mart_total,
           (SELECT sum(CAST(round(quantity * unit_price * (1 - discount_pct)) AS BIGINT))
              FROM int_orders_validated WHERE invalid_reasons = '' AND status = 'PAID') AS source_total
) WHERE mart_total IS DISTINCT FROM source_total;

-- 4.4 Không có giá trị âm / doanh thu thuần vượt doanh thu gộp
SELECT 'negative_or_inconsistent' AS failed_check, *
FROM agg_daily_category_net_revenue
WHERE net_revenue_vnd < 0 OR discount_vnd < 0 OR net_revenue_vnd > gross_revenue_vnd;
