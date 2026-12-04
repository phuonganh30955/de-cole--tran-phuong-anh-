---
name: de-sql-warehouse
description: Viết và rà soát truy vấn SQL cho data warehouse, bắt buộc lọc phân vùng và không dùng SELECT *. Use when writing or reviewing warehouse SQL, ETL or ELT queries, daily revenue aggregation, reports on large fact tables such as orders. Từ khóa tiếng Việt - viết truy vấn, tổng hợp doanh thu theo ngày, lọc phân vùng, tối ưu SQL, kho dữ liệu.
license: Apache-2.0
metadata:
  adapted-from: Unknown-333/awesome-data-engineering-skills (optimizing-sql-queries)
  version: "1.0"
---

# DE SQL Warehouse

## Khi nào dùng

- Viết mới hoặc rà soát truy vấn SQL phân tích, ETL, ELT trên data warehouse.
- Tổng hợp số liệu (ví dụ doanh thu theo ngày) từ bảng lớn như `orders`.

## Trước khi viết

Cần biết các thông tin sau. Tìm trong workspace trước, nếu không có thì hỏi người dùng, không tự đặt tên cột.

- Loại warehouse (BigQuery, Snowflake, Databricks, Redshift, Postgres).
- Tên bảng, các cột và kiểu dữ liệu.
- Cột phân vùng và kiểu của nó (DATE hay TIMESTAMP).
- Khoảng thời gian cần lấy và múi giờ.
- Định nghĩa doanh thu: cột số tiền, trạng thái đơn được tính, cách xử lý hoàn tiền.

## Quy tắc bắt buộc

1. Không dùng `SELECT *`. Liệt kê rõ từng cột cần dùng.
2. Luôn lọc trên cột phân vùng bằng khoảng nửa mở: `>= ngày bắt đầu` và `< ngày kết thúc`.
3. Không bọc cột phân vùng trong hàm ở mệnh đề `WHERE` (ví dụ `DATE(created_at) = ...`).
4. Lọc dữ liệu trước khi join.
5. Khi join, kiểm tra độ mịn (grain) để không nhân dòng làm sai doanh thu. Không dùng `DISTINCT` để che lỗi này.
6. Đặt tên rõ nghĩa cho mọi cột tính toán.

## Mẫu: doanh thu theo ngày

Tên cột dưới đây là ví dụ, phải thay bằng cột thật. `order_date` là cột phân vùng kiểu DATE.

```sql
SELECT
    order_date,
    COUNT(order_id)   AS total_orders,
    SUM(total_amount) AS daily_revenue
FROM orders
WHERE order_date >= DATE '2026-11-01'
  AND order_date <  DATE '2026-12-01'
  AND status = 'completed'
GROUP BY order_date
ORDER BY order_date;
```

## Định dạng câu trả lời

1. Giả định đã dùng (warehouse, cột, định nghĩa doanh thu).
2. Câu truy vấn.
3. Cách kiểm tra: xem EXPLAIN hoặc dry run để xác nhận phân vùng được cắt tỉa.

## Tự kiểm trước khi trả lời

- [ ] Không có `SELECT *`
- [ ] Có lọc trên cột phân vùng bằng khoảng nửa mở
- [ ] Không có hàm bọc cột phân vùng trong `WHERE`
- [ ] Join không làm nhân dòng
