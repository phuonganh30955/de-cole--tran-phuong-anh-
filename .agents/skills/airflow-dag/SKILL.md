---
name: airflow-dag
description: Thiết kế và rà soát Apache Airflow DAG, lập lịch, retry và backfill an toàn. Use when creating or reviewing Airflow DAGs, scheduling pipelines, wiring task dependencies, configuring retries or catchup, or backfilling historical data. Từ khóa tiếng Việt - thiết kế DAG, lập lịch chạy pipeline, chạy lại dữ liệu cũ, backfill, thử lại khi lỗi.
license: Apache-2.0
metadata:
  adapted-from: Unknown-333/awesome-data-engineering-skills (authoring-airflow-dags, designing-backfills-and-replays)
  version: "1.0"
---

# Airflow DAG

## Khi nào dùng

- Tạo mới hoặc rà soát DAG và task.
- Cấu hình lịch chạy, retry, catchup, backfill.

## Trước khi viết

Tìm trong workspace trước, nếu không có thì hỏi người dùng: phiên bản Airflow, lịch chạy, ngày bắt đầu, nguồn và đích, có cần chạy bù dữ liệu cũ không.

## Quy tắc bắt buộc

1. Task chạy lại phải cho cùng kết quả: ghi đè phân vùng hoặc MERGE theo khóa.
2. Dùng khoảng dữ liệu của lần chạy (`data_interval_start`), không dùng `datetime.now()`.
3. `start_date` là ngày cố định. Đặt `catchup` rõ ràng, mặc định `False`.
4. Có `retries` và `retry_delay`.
5. Không gọi database hoặc API ở cấp ngoài cùng của file DAG.
6. Mật khẩu và token lấy từ Airflow Connections hoặc secrets backend.
7. XCom chỉ truyền dữ liệu nhỏ, dữ liệu lớn thì truyền đường dẫn.

## Mẫu

Cú pháp import dưới đây cho Airflow 2.x. Airflow 3.x dùng `from airflow.sdk import dag, task`.

```python
import pendulum
from airflow.decorators import dag, task


@dag(
    schedule     = "@daily",
    start_date   = pendulum.datetime(2026, 1, 1, tz="UTC"),
    catchup      = False,
    default_args = {"retries": 3, "retry_delay": pendulum.duration(minutes=5)},
)
def orders_pipeline():

    @task
    def extract(data_interval_start=None):
        return data_interval_start.to_date_string()

    @task
    def load(run_date):
        print(f"Overwrite partition {run_date}")

    load(extract())


orders_pipeline()
```

## Backfill

1. Xác nhận task chạy lại an toàn.
2. Chốt ngày bắt đầu và kết thúc.
3. Chạy thử một phân vùng, đối chiếu số dòng và tổng với nguồn.
4. Chạy theo từng đợt, giới hạn số lần chạy song song.
5. Đối chiếu lại toàn bộ khoảng thời gian và các bảng phụ thuộc.
