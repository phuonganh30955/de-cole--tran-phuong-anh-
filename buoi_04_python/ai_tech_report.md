# Báo cáo kỹ thuật: AI tự giải thích code ETL GlobalMart

Tệp được kiểm định: `ai_generated_etl.py` (bản AI viết nhanh, chưa kiểm định).
Phần I do AI tự khai. Phần II do sinh viên đối chiếu với code thật và số liệu chạy thật.

## Phần I. AI tự báo cáo

| Công đoạn | Cấu trúc dữ liệu | Độ phức tạp thời gian / RAM | Giả định và xử lý lỗi | Dự đoán nghẽn khi dữ liệu tăng 100 lần |
|---|---|---|---|---|
| Đọc file | `csv.DictReader` đọc từng dòng; `orders` là `list` giữ toàn bộ đơn | O(N) thời gian; RAM O(N) vì giữ hết đơn trong list | Giả định file sạch, đủ cột, đúng UTF-8. Không có xử lý lỗi file | RAM: 100 lần đơn nghĩa là khoảng 5 triệu dict nằm trong bộ nhớ |
| Lọc blacklist | `blacklist` là `list` các chuỗi; kiểm tra bằng `in` | O(N × M) thời gian (N đơn, M khách bị chặn); RAM O(M) | Giả định mỗi dòng là một mã khách hợp lệ, chỉ `strip()` | Nghẽn nặng nhất: M và N cùng tăng nên số phép so sánh tăng khoảng 10.000 lần |
| Join | `customer_city` là `dict` (customer_id → city); `.get(id, "Unknown")` | O(1) mỗi lần tra; RAM O(số khách) | Giả định city trong `customers.csv` đã chuẩn. Khách không tồn tại bị gán "Unknown", không báo | Không nghẽn về tốc độ, nhưng nhóm "Unknown" làm lệch báo cáo |
| Khử trùng lặp | `set` các `order_id` đã gặp; giữ bản ghi gặp đầu tiên | O(N) thời gian; RAM O(N) | Giả định bản đầu tiên là bản đúng | RAM tăng tuyến tính; logic có thể sai nếu bản sau mới hơn |
| Tính doanh thu | `float` và `dict` cộng dồn theo thành phố | O(N) thời gian; RAM O(số thành phố) | `to_float` trả `0.0` khi giá không đọc được; không kiểm tra `quantity` hay `discount_pct`; so sánh trạng thái đúng chuỗi `"PAID"` | Sai số `float` cộng dồn lớn dần; lỗi dữ liệu vẫn chảy thẳng vào doanh thu |
| Đối soát | `dict` order_id → số tiền SUCCESS; `try/except Exception: continue` khi đọc JSON | O(N + P) thời gian; RAM O(P) với P là số sự kiện | Giả định mỗi đơn có tối đa một giao dịch thành công; dòng JSON hỏng bị bỏ qua | Giao dịch ghi đè nhau nên không phát hiện được Double Charge |
| Top 5 | `sorted(...)` trên `dict` thành phố, lấy 5 phần tử đầu | O(K log K) với K là số khoá thành phố | Giả định khoá thành phố đã sạch | Không nghẽn, nhưng sai kết quả vì cùng một thành phố bị tách thành nhiều khoá |

## Phần II. Ghi chú của sinh viên

> Bản nháp do Claude điền từ lần chạy thật trên máy sandbox. Em cần chạy lại trên máy mình, thay số cho đúng (đặc biệt thời gian chạy) và sửa lại bằng lời của em trước khi nộp.

### 1. Kết quả chạy thật của `ai_generated_etl.py`

- Số đơn PAID: 27.326
- Doanh thu thuần: 67.289.440.450 VND
- Top 5 thành phố: Binh Duong, Hai Phong, Can Tho, Dong Nai, Da Nang. TP HCM và Ha Noi không có mặt.
- Đơn thiếu thanh toán: 580; đơn lệch số tiền: 593
- Thời gian chạy: khoảng 0,5 giây (sandbox; cần đo lại trên máy em)

### 2. Đối chiếu lời AI khai với code thật

- AI khai "blacklist dùng cấu trúc tra cứu nhanh". Code thật dùng `list` và toán tử `in`, tức O(M) cho mỗi đơn.
- AI khai "khử trùng lặp đúng". Code thật chỉ giữ bản ghi gặp đầu tiên, không so sánh `order_timestamp`, nên không đúng nghiệp vụ Last-Write-Wins.
- AI khai "lọc sản phẩm đang bán". Code thật dùng `bool(row["is_active"])`. Chuỗi `"false"` không rỗng nên vẫn là `True`, kết quả là 2.000/2.000 sản phẩm active thay vì 1.950.
- AI khai "xử lý lỗi JSON". Code thật chỉ nuốt lỗi bằng `except Exception: continue`, không đếm, không ghi lại.

### 3. Dữ liệu bẩn mà cả code lẫn báo cáo của AI đều bỏ sót

- Giá có dấu phẩy hoặc hậu tố VND (`"1,250,000"`, `"49000 VND"`): `float()` lỗi nên bị đổi thành 0.0.
- `quantity` ≤ 0 và `discount_pct` lớn hơn 1: không có kiểm tra biên.
- Khách hàng không có trong `customers.csv`: bị gom vào "Unknown" mà không báo.
- Tên thành phố viết nhiều kiểu (15 khoá thô cho 7 thành phố): doanh thu bị chia nhỏ, làm TP HCM và Ha Noi rơi khỏi Top 5.
- Ngày không tồn tại (`2026-02-30`) và ngày năm 2027.
- Giao dịch trùng (Double Charge) bị ghi đè nên không phát hiện; mốc giờ có hậu tố `Z` (UTC) không được đổi sang UTC+7.

### 4. Kỹ thuật nghi ngờ không mở rộng được

1. `if customer_id in blacklist` với `blacklist` là `list`: O(N × M). Với 100 lần dữ liệu, số phép so sánh tăng khoảng 10.000 lần. Đã sửa bằng `set`, tra cứu O(1).
2. Nạp toàn bộ đơn vào `list` rồi mới lọc: RAM tăng tuyến tính theo số đơn. Cách bền hơn là đọc streaming từng dòng; riêng bước Last-Write-Wins vẫn cần một `dict` theo `order_id`.

## Phụ lục. Kết quả sau khi sửa (`ai_generated_etl_fixed.py`)

- 11/11 tiêu chí đạt khi chạy `check_11_criteria.py`.
- PAID hợp lệ 26.820; doanh thu thuần 71.950.021.450 VND; Missing 219, Double 118, Mismatch 144; JSON hỏng 18.
- Quarantine: 180 khách không tồn tại, 4.933 blacklist, 117 ngày sai, 196 số lượng sai, 130 chiết khấu sai.
