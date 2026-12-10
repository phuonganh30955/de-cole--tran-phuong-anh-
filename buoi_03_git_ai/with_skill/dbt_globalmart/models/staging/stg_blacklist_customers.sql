-- Khách hàng bị chặn; đơn của họ không tính doanh thu. Grain: 1 dòng = 1 customer_id.
select customer_id
from (
    select upper(trim(customer_id)) as customer_id
    from {{ source('raw', 'blacklist_customers') }}
) as normalized
where coalesce(customer_id, '') <> ''
group by customer_id
