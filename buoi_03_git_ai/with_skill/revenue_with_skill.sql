-- ===== models\staging\stg_orders.sql =====
-- Chuáº©n hoÃ¡ kiá»ƒu dá»¯ liá»‡u Ä‘Æ¡n hÃ ng vÃ  gáº¯n cá» dÃ²ng lá»—i.
-- Grain: 1 dÃ²ng = 1 báº£n ghi trong orders_raw.csv (order_id cÃ²n trÃ¹ng, khá»­ á»Ÿ int_orders_deduped).
with source as (
    select
        order_id,
        customer_id,
        product_id,
        quantity,
        unit_price,
        discount_pct,
        order_timestamp,
        status,
        channel,
        coupon_code
    from {{ source('raw', 'orders_raw') }}
),

typed as (
    select
        upper(trim(order_id))                                              as order_id,
        upper(trim(customer_id))                                           as customer_id,
        upper(trim(product_id))                                            as product_id,
        try_cast(trim(quantity) as integer)                                as quantity,
        -- "199,000" / " 49000 " / "2490000 VND" -> 199000 / 49000 / 2490000
        try_cast(regexp_replace(unit_price, '[^0-9]', '', 'g') as bigint)  as unit_price_vnd,
        try_cast(trim(discount_pct) as decimal(9, 4))                      as discount_rate,
        try_cast(order_timestamp as timestamp)                             as order_ts,  -- giá» VN
        upper(trim(status))                                                as order_status,
        upper(trim(channel))                                               as channel,
        nullif(upper(trim(coupon_code)), '')                               as coupon_code
    from source
)

select
    order_id,
    customer_id,
    product_id,
    quantity,
    unit_price_vnd,
    discount_rate,
    order_ts,
    order_status,
    channel,
    coupon_code,
    coalesce(order_id, '') <> ''
        and coalesce(customer_id, '') <> ''
        and quantity > 0
        and unit_price_vnd > 0
        and discount_rate between 0 and 1          -- 1.5 / 15 / 20 bá»‹ loáº¡i, khÃ´ng tá»± Ä‘oÃ¡n lÃ  %
        and order_ts is not null
        and order_ts < timestamp '{{ var("end_date") }}' + interval '{{ var("status_lookback_days") }} days'
                                                    -- cháº·n timestamp tÆ°Æ¡ng lai (vd 2027-05-15)
        as is_valid
from typed

-- ===== models\staging\stg_products.sql =====
-- Danh má»¥c sáº£n pháº©m. Grain: 1 dÃ²ng = 1 product_id (Ä‘Ã£ test unique á»Ÿ source).
-- category thÃ´ láº«n hoa/thÆ°á»ng vÃ  khoáº£ng tráº¯ng ("  ELECTRONICS ", "sports"), chuáº©n hoÃ¡ vá» 7 nhÃ³m.
with source as (
    select
        product_id,
        category,
        cost_price_vnd,
        tax_rate
    from {{ source('raw', 'products') }}
)

select
    upper(trim(product_id))                                  as product_id,
    case lower(trim(category))
        when 'electronics'   then 'Electronics'
        when 'groceries'     then 'Groceries'
        when 'home & living' then 'Home & Living'
        when 'books'         then 'Books'
        when 'beauty'        then 'Beauty'
        when 'fashion'       then 'Fashion'
        when 'sports'        then 'Sports'
        else 'Unknown'
    end                                                      as product_category,
    try_cast(cost_price_vnd as bigint)                       as cost_price_vnd,
    try_cast(tax_rate as decimal(9, 4))                      as tax_rate
from source

-- ===== models\staging\stg_blacklist_customers.sql =====
-- KhÃ¡ch hÃ ng bá»‹ cháº·n; Ä‘Æ¡n cá»§a há» khÃ´ng tÃ­nh doanh thu. Grain: 1 dÃ²ng = 1 customer_id.
select customer_id
from (
    select upper(trim(customer_id)) as customer_id
    from {{ source('raw', 'blacklist_customers') }}
) as normalized
where coalesce(customer_id, '') <> ''
group by customer_id

-- ===== models\intermediate\int_orders_deduped.sql =====
-- Khá»­ trÃ¹ng láº·p order_id. Grain: 1 dÃ²ng = 1 order_id.
--   * Tráº¡ng thÃ¡i, sá»‘ lÆ°á»£ng, giÃ¡: láº¥y báº£n ghi cÃ³ order_ts má»›i nháº¥t (tráº¡ng thÃ¡i cuá»‘i cÃ¹ng), nhÆ° ETL Python.
--   * NgÃ y Ä‘áº·t hÃ ng: láº¥y order_ts sá»›m nháº¥t, Ä‘á»ƒ Ä‘Æ¡n Ä‘á»•i tráº¡ng thÃ¡i sau ná»­a Ä‘Ãªm váº«n thuá»™c ngÃ y Ä‘áº·t.
-- Chá»‰ quÃ©t raw trong [start_date, end_date + lookback) Ä‘á»ƒ cáº¯t tá»‰a phÃ¢n vÃ¹ng
-- mÃ  váº«n báº¯t Ä‘Æ°á»£c báº£n ghi Ä‘á»•i tráº¡ng thÃ¡i Ä‘áº¿n muá»™n.
with valid_orders as (
    select
        order_id,
        customer_id,
        product_id,
        quantity,
        unit_price_vnd,
        discount_rate,
        order_ts,
        order_status,
        channel
    from {{ ref('stg_orders') }}
    where order_ts >= timestamp '{{ var("start_date") }}'
      and order_ts <  timestamp '{{ var("end_date") }}' + interval '{{ var("status_lookback_days") }} days'
      and is_valid
),

ranked as (
    select
        order_id,
        customer_id,
        product_id,
        quantity,
        unit_price_vnd,
        discount_rate,
        order_ts,
        order_status,
        channel,
        min(order_ts) over (partition by order_id)                              as first_order_ts,
        row_number() over (partition by order_id order by order_ts desc)       as version_rank
    from valid_orders
)

select
    order_id,
    customer_id,
    product_id,
    quantity,
    unit_price_vnd,
    discount_rate,
    order_status,
    channel,
    first_order_ts                    as order_ts,
    cast(first_order_ts as date)      as order_date,
    order_ts                          as last_status_ts
from ranked
where version_rank = 1

-- ===== models\marts\fct_daily_category_net_revenue.sql =====
{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        pre_hook="{% if is_incremental() %}
                    delete from {{ this }}
                    where order_date >= date '{{ var(\"start_date\") }}'
                      and order_date <  date '{{ var(\"end_date\") }}'
                  {% endif %}"
    )
}}
-- Doanh thu thuáº§n theo ngÃ y vÃ  danh má»¥c sáº£n pháº©m cho bÃ¡o cÃ¡o quáº£n trá»‹.
-- Grain: 1 dÃ²ng = (order_date, product_category). Náº¡p láº¡i cáº£ khoáº£ng [start_date, end_date).
--
-- Äá»‹nh nghÄ©a (khá»›p ETL Python buoi_03_git_ai/with_skill/etl_with_skill.py):
--   * Chá»‰ Ä‘Æ¡n cÃ³ tráº¡ng thÃ¡i cuá»‘i = PAID. REFUNDED / CANCELLED / PENDING khÃ´ng tÃ­nh.
--   * Loáº¡i khÃ¡ch trong blacklist_customers.txt.
--   * Doanh thu gá»™p = quantity * unit_price; doanh thu thuáº§n = gá»™p * (1 - discount), chÆ°a gá»“m thuáº¿.
--   * GiÃ¡ vá»‘n theo cost_price_vnd hiá»‡n táº¡i trong products.csv (khÃ´ng cÃ³ lá»‹ch sá»­ giÃ¡ vá»‘n).
--   * order_date theo giá» Viá»‡t Nam (order_timestamp khÃ´ng kÃ¨m mÃºi giá»).

with paid_orders as (
    -- Lá»c trÆ°á»›c khi join: Ä‘Ãºng khoáº£ng ngÃ y, Ä‘Æ¡n PAID, khÃ´ng thuá»™c blacklist.
    select
        orders.order_id,
        orders.order_date,
        orders.product_id,
        orders.quantity,
        orders.unit_price_vnd,
        orders.discount_rate
    from {{ ref('int_orders_deduped') }} as orders
    left join {{ ref('stg_blacklist_customers') }} as blacklist
        on orders.customer_id = blacklist.customer_id
    where orders.order_date >= date '{{ var("start_date") }}'
      and orders.order_date <  date '{{ var("end_date") }}'
      and orders.order_status = 'PAID'
      and blacklist.customer_id is null
),

order_lines as (
    -- products cÃ³ 1 dÃ²ng / product_id nÃªn join khÃ´ng nhÃ¢n dÃ²ng (test unique á»Ÿ source).
    select
        paid_orders.order_id,
        paid_orders.order_date,
        coalesce(products.product_category, 'Unknown')                          as product_category,
        paid_orders.quantity,
        paid_orders.quantity * paid_orders.unit_price_vnd                        as gross_revenue_vnd,
        round(paid_orders.quantity * paid_orders.unit_price_vnd
              * (1 - paid_orders.discount_rate), 0)                              as net_revenue_vnd,
        paid_orders.quantity * products.cost_price_vnd                           as cost_of_goods_vnd
    from paid_orders
    left join {{ ref('stg_products') }} as products
        on paid_orders.product_id = products.product_id
)

select
    order_date,
    product_category,
    count(order_id)                                          as paid_orders,
    sum(quantity)                                            as units_sold,
    sum(gross_revenue_vnd)                                   as gross_revenue_vnd,
    sum(gross_revenue_vnd) - sum(net_revenue_vnd)            as discount_amount_vnd,
    sum(net_revenue_vnd)                                     as net_revenue_vnd,
    sum(cost_of_goods_vnd)                                   as cost_of_goods_vnd,
    sum(net_revenue_vnd) - sum(cost_of_goods_vnd)            as gross_profit_vnd,
    round((sum(net_revenue_vnd) - sum(cost_of_goods_vnd))
          / nullif(sum(net_revenue_vnd), 0), 4)              as gross_margin_rate,
    current_timestamp                                        as loaded_at
from order_lines
group by order_date, product_category

