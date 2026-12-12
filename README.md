# Panda Macro

Ứng dụng ghi và phát lại thao tác chuột – bàn phím tự động cho **Windows 10 / 11 (64-bit)**, giao diện 100% tiếng Việt, nhẹ (~34 MB file `.exe` độc lập), hỗ trợ tìm kiếm hình ảnh chính xác và tự động cập nhật 1 chạm từ GitHub Releases.

## Tải về & Sử dụng ngay

1. Vào mục **[Releases](https://github.com/thuatnguyen13201/PandaMacro/releases/latest)** và tải file `PandaMacro.exe`.
2. Mở trực tiếp `PandaMacro.exe` (không cần cài Python hay thư viện phụ).
3. Mỗi khi có phiên bản mới, chỉ cần bấm nút **Cập nhật** trên thanh tiêu đề → **Tải và cập nhật ngay** — phần mềm sẽ tự tải, kiểm tra SHA-256 và khởi động lại vào bản mới nhất.

## Tính năng nổi bật

- **Ghi & phát lại chính xác**:
  - Ghi chuột, bàn phím, con lăn, nút chuột phụ và tự nhận diện ứng dụng đang thao tác (hỗ trợ phát lại đúng cửa sổ đích và dịch tọa độ tương đối).
  - Hỗ trợ ghi cả thao tác điều khiển từ xa (AnyDesk / UltraViewer) và tự bỏ qua mật khẩu trong ô password.
  - Chọn tạo macro mới hoặc **quay tiếp / chèn thêm** vào macro có sẵn.
- **Tìm kiếm & chờ hình ảnh (Image Search)**:
  - Chụp trực tiếp vùng mẫu trên màn hình bằng công cụ cắt vùng (hỗ trợ đa màn hình DPI cao).
  - Thuật toán **Image Pyramid + 3-channel RGB FFT ZNCC** nhanh (~140 ms trên 1080p) và phân biệt màu chính xác.
  - Chế độ **Chờ hình ảnh xuất hiện** (đợi đến khi ảnh xuất hiện rồi mới thao tác bước tiếp theo) và giới hạn vùng tìm kiếm.
  - **Rẽ nhánh điều kiện Nếu thấy / Không thấy & Đợi sau khi thấy**: khi tìm thấy ảnh có thể đợi thêm một khoảng thời gian tùy chỉnh (giây) rồi mới bấm chuột / chạy bước tiếp theo, nhảy tới bước chỉ định hoặc chạy macro con A; khi không thấy sẽ nhảy tới bước khác, chạy macro con B hoặc kết thúc vòng lặp. Kèm bước **Chuyển bước** (`goto`) linh hoạt.
- **Tiện ích chỉnh sửa mạnh mẽ**:
  - **Hoàn tác / Làm lại (`Ctrl+Z` / `Ctrl+Y`)** tới 30 bước.
  - **Chọn tọa độ trực quan** bằng kính lúp phóng đại 4× (nhấp trực tiếp vào cột X/Y để sửa tọa độ).
  - **Gõ văn bản Unicode tiếng Việt** hỗ trợ biến động `{NGAY}`, `{GIO}`.
  - **Sao chép / Dán / Nhân bản / Kéo thả sắp xếp** các bước thao tác, **Dọn di chuyển chuột thừa**, **Phát thử từ dòng đang chọn**.
- **Điều khiển linh hoạt**:
  - **Thanh điều khiển mini nổi** (luôn hiển thị góc màn hình, không cướp tiêu điểm, hiện số bước / số lần lặp, bấm Tạm dừng / Dừng nhanh).
  - **Phím tắt riêng cho từng macro** (ví dụ `Ctrl+Alt+1`) để gọi phát ngay lập tức từ bất kỳ ứng dụng nào.
  - **Dừng khẩn cấp bằng phím `Esc`** và tự động nhả toàn bộ phím/nút chuột bị giữ.
- **Cập nhật 1 chạm không phụ thuộc OpenSSL**:
  - Dùng trực tiếp `WinINet` của Windows, tự kiểm tra bản mới trên GitHub Releases, xác thực chữ ký `.exe` (`MZ`) + `SHA-256` trước khi thay thế.

## Phím tắt mặc định

| Lệnh | Phím tắt |
| --- | --- |
| Bắt đầu ghi | `F6` |
| Tạm dừng / Tiếp tục | `F7` |
| Dừng ghi | `F8` |
| Phát lại macro đang chọn | `F9` |
| Dừng phát lại | `F10` |
| Dừng khẩn cấp khi đang phát | `Esc` |
| Hoàn tác / Làm lại trong bảng | `Ctrl+Z` / `Ctrl+Y` |

*(Có thể đổi phím tắt trong **Cài đặt › Phím tắt**, hoặc gán phím tắt riêng cho từng macro trong danh sách bên trái.)*

## Chạy từ mã nguồn & Đóng gói `.exe`

Yêu cầu: **Windows 10/11 64-bit** và **Python 3.11+**.

```powershell
# Cài thư viện
pip install -r requirements.txt

# Chạy trực tiếp
python main.py

# Đóng gói thành file độc lập dist\PandaMacro.exe (~34 MB)
.\build.bat
```

## Chạy kiểm thử tự động

```powershell
python -X utf8 -W error::RuntimeWarning tests/test_v12_features.py
python -X utf8 -W error::RuntimeWarning tests/test_updater.py
python -X utf8 -W error::RuntimeWarning tests/test_panda_features.py
python -X utf8 -W error::RuntimeWarning tests/test_image_search.py
python -X utf8 -W error::RuntimeWarning tests/test_edit_and_record.py
python -X utf8 -W error::RuntimeWarning tests/test_app_tracking.py
python -X utf8 -W error::RuntimeWarning tests/test_logic.py
```

## Phát hành bản cập nhật mới

Khi đẩy một Git tag dạng `v*` (ví dụ `git tag v1.3.0 && git push origin v1.3.0`), GitHub Actions (`.github/workflows/release.yml`) sẽ tự động build `PandaMacro.exe` và tạo GitHub Release mới. Người dùng mở Panda Macro sẽ nhận thông báo và cập nhật chỉ với 1 nút bấm.
