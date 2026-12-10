-- Khử trùng lặp order_id. Grain: 1 dòng = 1 order_id.
--   * Trạng thái, số lượng, giá: lấy bản ghi có order_ts mới nhất (trạng thái cuối cùng), như ETL Python.
--   * Ngày đặt hàng: lấy order_ts sớm nhất, để đơn đổi trạng thái sau nửa đêm vẫn thuộc ngày đặt.
-- Chỉ quét raw trong [start_date, end_date + lookback) để cắt tỉa phân vùng
-- mà vẫn bắt được bản ghi đổi trạng thái đến muộn.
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
