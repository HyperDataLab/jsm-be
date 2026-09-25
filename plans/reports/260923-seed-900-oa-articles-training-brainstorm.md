# Brainstorm: Seed 900 Open Access Articles for Model Training

**Date:** 2026-09-23

## Ideas Explored
- **Nguồn dữ liệu tạp chí (Journal Selection):**
  - *Tạp chí ngẫu nhiên bất kỳ*: Dễ vướng paywall/tường phí (Elsevier, Springer truyền thống, IEEE gated) khiến pipeline bị chặn IP, tỷ lệ tải thất bại cao.
  - *Tạp chí thuần Open Access (100% Gold OA)*: Bản quyền tự do CC-BY, hỗ trợ tải trực tiếp không giới hạn, XML JATS chuẩn (PLOS ONE, PeerJ, BMC, Frontiers, Nature Portfolio Open).
- **Phương thức thực thi (Execution Mode):**
  - *Thao tác thủ công trên Web UI*: Tạo từng cấu hình rồi bấm kích hoạt (mất thời gian, khó giám sát hàng loạt).
  - *Script tự động hóa CLI (Script Automation)*: Script Python chuyên dụng tự động liên kết OpenAlex -> cấu hình 180 bài/tạp chí -> kích hoạt pipeline xử lý và báo cáo kết quả chi tiết.
- **Lưu trữ tệp thô (Storage Policy):**
  - *Zero-disk cleanup (Mặc định)*: Tự động xóa file raw sau khi parse xong.
  - *Retain raw files (Lưu vĩnh viễn)*: Tắt `AUTO_CLEANUP_RAW_FILES=false` để MinIO giữ trọn vẹn toàn bộ 900 file `.xml`/`.pdf` phục vụ train model trực tiếp.
- **Xử lý định dạng PDF (GROBID Engine):**
  - Kích hoạt container `grobid/grobid:0.8.1` trong docker-compose để chuyển đổi PDF sang TEI-XML, đảm bảo không bị lỗi hostname khi gặp bài chỉ có PDF.

## User's Direction
- Chọn **Thuần Open Access (Pure Gold OA)** cho 5 tạp chí.
- Lựa chọn 5 tạp chí tiêu biểu đa dạng ngành: PLOS ONE, PeerJ Computer Science, BMC Bioinformatics, Frontiers in Artificial Intelligence, Scientific Reports.
- Mục tiêu tổng số lượng: **900 bài báo** (180 bài / tạp chí).
- Thực thi theo **Cách B**: Viết script tự động hóa CLI.
- Lưu trữ: Người dùng đã tắt cờ `AUTO_CLEANUP_RAW_FILES=false` để giữ nguyên toàn bộ file trong MinIO.
- Kích hoạt dịch vụ **GROBID** để xử lý toàn diện cả PDF lẫn XML.

## Open Questions
- Không còn mục cần làm rõ. Các quyết định đã được phê duyệt đầy đủ.

## Risks
- Image `grobid/grobid:0.8.1` có dung lượng tương đối lớn (~1GB - 2GB): Cần đảm bảo container tải xong và sẵn sàng trước khi nạp batch PDF.
- Tốc độ mạng khi tải đồng thời nhiều bài: Cần điều chỉnh rate limit và timeout hợp lý trong Fetcher.
