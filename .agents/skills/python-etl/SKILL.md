---
name: python-etl
description: Xây dựng và rà soát pipeline ETL bằng Python, đọc và làm sạch CSV hoặc JSON, gọi API, nạp dữ liệu an toàn khi chạy lại. Use when writing Python ETL or ingestion scripts, cleaning CSV or JSON files, or extracting data from APIs. Từ khóa tiếng Việt - viết ETL Python, làm sạch dữ liệu, đọc file CSV, xử lý JSON, gọi API, nạp dữ liệu.
license: Apache-2.0
metadata:
  adapted-from: Unknown-333/awesome-data-engineering-skills (building-ingestion-pipelines, writing-idempotent-transformations)
  version: "1.0"
---

# Python ETL

## Khi nào dùng

- Viết script Python để lấy, làm sạch và nạp dữ liệu.
- Làm việc với file CSV, JSON hoặc dữ liệu từ API.

## Trước khi viết

Tìm trong workspace trước, nếu không có thì hỏi người dùng: nguồn dữ liệu, các cột và kiểu dữ liệu, khóa duy nhất, đích nạp, tải toàn bộ hay tăng dần.

## Quy tắc bắt buộc

1. Tách thành ba hàm `extract`, `transform`, `load`.
2. Code đơn giản, dễ đọc, dễ gỡ lỗi.
3. Không ghi cứng mật khẩu, token, khóa API. Đọc từ biến môi trường.
4. Giữ nguyên dữ liệu thô, ghi kết quả ra nơi khác.
5. Nạp dữ liệu phải chạy lại được: upsert theo khóa hoặc ghi đè theo phân vùng, không nối thêm mù quáng.
6. Gọi API phải có `timeout`, xử lý phân trang, thử lại có giãn cách khi gặp lỗi 429 hoặc 5xx.
7. Dòng dữ liệu lỗi phải được ghi log hoặc tách riêng, không bỏ qua âm thầm.

## Mẫu

Tên cột chỉ là ví dụ.

```python
import pandas as pd


def extract(path):
    return pd.read_csv(path)


def transform(raw):
    data = raw.copy()
    data["order_date"]   = pd.to_datetime(data["order_date"], errors="coerce")
    data["total_amount"] = pd.to_numeric(data["total_amount"], errors="coerce")

    is_bad = data[["order_id", "order_date", "total_amount"]].isna().any(axis=1)
    bad    = data[is_bad]
    good   = data[~is_bad].drop_duplicates(subset="order_id", keep="last")
    return good, bad


def load(good, bad, good_path, bad_path):
    good.to_csv(good_path, index=False)
    bad.to_csv(bad_path, index=False)
```

## Tự kiểm trước khi trả lời

- [ ] Không có khóa bí mật trong code
- [ ] Chạy lại hai lần cho cùng kết quả
- [ ] Dòng lỗi được giữ lại để kiểm tra
- [ ] Có đối chiếu số dòng đầu vào và đầu ra
