# Quy chuẩn điều hướng Skill và an toàn cho dự án DE

## 1. Bảng định tuyến Skill (bắt buộc)

Trước khi sinh mã cho các nhóm tác vụ dưới đây, agent PHẢI mở đọc tệp SKILL.md tương ứng và tuân thủ đầy đủ, kể cả khi người dùng không nhắc tên Skill.

| Nhóm tác vụ | Tệp phải đọc |
|---|---|
| Truy vấn SQL, dbt model, tổng hợp doanh thu, staging | `.agents/skills/de-sql-warehouse/SKILL.md` |
| Python ETL, làm sạch CSV hoặc JSON, gọi API | `.agents/skills/python-etl/SKILL.md` |
| Thiết kế Airflow DAG, lập lịch, backfill dữ liệu | `.agents/skills/airflow-dag/SKILL.md` |

Quy tắc áp dụng:

- Tác vụ thuộc nhiều nhóm thì đọc tất cả tệp liên quan.
- Với việc chuyên sâu về dbt (test, tài liệu, nâng cấp, semantic layer), đọc thêm skill dbt phù hợp trong `.agents/skills/`.
- Đầu câu trả lời, ghi rõ đã đọc tệp SKILL.md nào.
- Không tìm thấy tệp thì báo cho người dùng, không tự đoán nội dung.

## 2. Ràng buộc bảo mật và kiểm định

- Tuyệt đối không ghi cứng khóa bí mật, mật khẩu, token vào mã nguồn. Đọc từ biến môi trường.
- Không commit tệp `.env`.
- Không chạy lệnh xóa hoặc ghi đè dữ liệu (`DROP`, `TRUNCATE`, `DELETE`) khi chưa được người dùng đồng ý.
- Không tự đặt tên bảng, tên cột. Thiếu thông tin thì hỏi lại.
