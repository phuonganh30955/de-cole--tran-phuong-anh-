-- Chuẩn hoá kiểu dữ liệu đơn hàng và gắn cờ dòng lỗi.
-- Grain: 1 dòng = 1 bản ghi trong orders_raw.csv (order_id còn trùng, khử ở int_orders_deduped).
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
        try_cast(order_timestamp as timestamp)                             as order_ts,  -- giờ VN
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
        and discount_rate between 0 and 1          -- 1.5 / 15 / 20 bị loại, không tự đoán là %
        and order_ts is not null
        and order_ts < timestamp '{{ var("end_date") }}' + interval '{{ var("status_lookback_days") }} days'
                                                    -- chặn timestamp tương lai (vd 2027-05-15)
        as is_valid
from typed
