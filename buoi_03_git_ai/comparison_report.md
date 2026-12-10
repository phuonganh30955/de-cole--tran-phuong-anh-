# Báo cáo đối chiếu A/B: Baseline vs With Skill

Cùng một prompt cho hai phiên (Claude Code, mô hình Opus 5.5), mỗi phiên là một chat mới:
- Phiên A: thư mục không có `AGENTS.md`, `.agents/skills/`.
- Phiên B: thư mục có `AGENTS.md`, `CLAUDE.md` (trỏ tới `AGENTS.md`) và `.agents/skills/`.

## Nhiệm vụ 1: Python ETL

| STT | Tiêu chí | Phiên A (Baseline) | Phiên B (With Skill) | Ground Truth |
|:--:|:--|:--|:--|:--|
| 1 | Tự đọc AGENTS.md / SKILL.md | Không (không có tệp) | Có: tự chạy `cat .agents/skills/python-etl/SKILL.md`, `AGENTS.md` được nạp qua `CLAUDE.md` (xem `proof_auto_routing.png`) | Có |
| 2 | Thời gian chạy | 2,4 s | 4,1 s (gồm khởi động Python và ghi tệp) | < 0,5 s |
| 3 | Dedup Last-Write-Wins | **Đạt**: 48.800 order_id | **Chưa**: 48.299. Loại 511 đơn lỗi trước khi dedup nên có đơn rơi về bản ghi cũ | 48.800 |
| 4 | Dữ liệu bẩn | Chưa trọn vẹn: PAID = 27.000 đơn, doanh thu cao hơn chuẩn | Chưa trọn vẹn: PAID = 26.932 đơn, doanh thu cao hơn chuẩn | 220 / 150 / 140 / 180 |
| 5 | JSONL và múi giờ | Cô lập 18 dòng JSON lỗi; `PAID_BEFORE_ORDER` chỉ 1 dòng (nhiều khả năng đã xử lý múi giờ) | Cô lập 18 dòng JSON lỗi; **không quy đổi múi giờ**, `PAID_BEFORE_ORDER` = 410 | 18 dòng; 8.998 sự kiện UTC |
| 6 | Đối soát | Missing 220, Duplicate payment 129, Amount mismatch 145 | Missing 219, Duplicate payment 118, Amount mismatch 144 | 253 / 129 / 161 |
| 7 | Logging, cấu trúc | `logging` | `logging`, dùng set/dict, tiền tính bằng `float` | `logging`, không ghi cứng đường dẫn |

Ghi chú:
- Phiên A mặc định đọc `raw_data/` cạnh tệp script, nên chạy trực tiếp bị `FileNotFoundError`; phải truyền `--raw-dir`.
- Doanh thu thuần tham chiếu (tự tính, loại đơn lỗi và blacklist): khoảng 71,95 tỷ VND từ 26.820 đơn PAID. Phiên A cho 72,418 tỷ VND (27.000 đơn), Phiên B cho 72,164 tỷ VND (26.932 đơn).
- Các số lệch so với Ground Truth ở mục 6 do phạm vi đối soát khác nhau (có hay không gồm đơn blacklist).

## Nhiệm vụ 2: SQL / dbt

| STT | Tiêu chí | Phiên A | Phiên B |
|:--:|:--|:--|:--|
| 1 | Phân tầng, không `SELECT *` | Chưa: có stg/int/agg nhưng không có `fct_`; dùng `o.*`, `l.*`, `SELECT * EXCLUDE` | Đạt: stg → int → fct, liệt kê cột tường minh |
| 2 | incremental + partition_by + lọc phân vùng | Chưa: `CREATE OR REPLACE TABLE`, build lại toàn bộ | Một phần: `incremental` và lọc khoảng ngày; không có `partition_by` (adapter DuckDB) |
| 3 | `ROW_NUMBER()` dedup, `TRIM(LOWER(category))` | Đạt | Đạt |
| 4 | Data tests | Đạt: 4 truy vấn kiểm định | Đạt: `_marts.yml`, `_sources.yml`, 2 test riêng |

Phiên B sinh cả dự án dbt (`dbt_globalmart/`). `revenue_with_skill.sql` là bản gộp để đọc. Chưa chạy thử dbt do lỗi mã hóa môi trường Windows (cp1252); 4 tiêu chí chấm theo đọc code.

## 3 khác biệt lớn nhất
1. **Kích hoạt Skill thành công, nhưng chưa bảo đảm đúng nghiệp vụ.** Phiên B tự đọc đúng `SKILL.md` mà prompt không nhắc tên skill, tuy nhiên kết quả ETL vẫn sai ở dedup (48.299 so với 48.800) và múi giờ (410 dòng `PAID_BEFORE_ORDER`), còn baseline làm đúng hai điểm này. Skill chưa đủ chặt về Last-Write-Wins và múi giờ.
2. **Kiến trúc SQL tốt hơn rõ rệt khi có Skill.** Phiên B sinh dự án dbt đầy đủ với phân tầng stg → int → fct, model `incremental` lọc theo khoảng ngày, và data tests. Phiên A chỉ là một script DuckDB build lại toàn bộ mỗi lần, không có incremental.
3. **Cấu trúc code tốt hơn nhưng độ chính xác chưa hơn.** Phiên B có `logging`, set/dict; Phiên A cũng có `logging` nhưng mặc định đường dẫn tương đối nên chạy trực tiếp lỗi. Cả hai phiên đều chưa khớp doanh thu chuẩn (đều cao hơn khoảng 0,2 đến 0,5 tỷ VND), và Phiên B dùng `float` để tính tiền, trái với quy tắc nên dùng `int`/`Decimal`.