# Sổ tay dầu khí Nga · Нефтегазовый дневник России

Trang web tĩnh theo dõi ngành dầu khí Nga (M&A, phát hiện mới, dự án, chính sách) và giấy phép, đấu giá, thu hồi lô mỏ. Giao diện song ngữ Việt / Nga (nút chuyển ở thanh mục).

## Cách hoạt động
- `index.html`: trang web, đọc dữ liệu từ `data/entries.json`.
- `scripts/update.py`: mỗi sáng 7:43 giờ Moskva, GitHub Actions chạy script này. Script đọc Google News tiếng Nga theo 18 truy vấn chủ đề, lọc tin dầu khí, phân loại bằng từ khóa, dịch máy tiêu đề sang tiếng Việt và thêm vào `data/entries.json`. Không cần Claude hay khóa API nào.
- Chạy tay: tab **Actions** → *Cập nhật sổ tay hàng ngày* → **Run workflow**.

## Thêm hoặc sửa tin bằng tay
Mở `data/entries.json` trên GitHub, bấm biểu tượng bút chì, thêm một mục theo mẫu:
```json
{"id":"2026-12-05-vi-du","d":"2026-12-05","cat":"auction_result","t":"Tiêu đề tiếng Việt","ru":"Заголовок на русском","s":"Tóm tắt tiếng Việt","sr":"Кратко на русском","co":["Rosneft"],"reg":"KhMAO","src":"Interfax","url":"https://...","ev":"2027-01-15"}
```
Mục (`cat`): ma, discovery, project, policy, market, sanctions, auction_notice, auction_result, license, revoke, law.

## Đổi truy vấn theo dõi
Sửa danh sách `QUERIES` trong `scripts/update.py` (mỗi dòng: mục gợi ý, câu tìm kiếm tiếng Nga).
