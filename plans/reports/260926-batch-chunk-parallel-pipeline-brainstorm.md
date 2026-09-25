# Brainstorm Report: Tối Ưu Tốc Độ Phân Tích Bằng Batch/Chunk & Concurrency (Hybrid Architecture)

**Date:** 2026-09-26  
**Module:** `jsm-be` (FastAPI + Celery + GROBID Data Pipeline)  
**Slug:** `batch-chunk-parallel-pipeline`

---

## 1. Vấn Đề Hiện Tại (Bottlenecks)

Trong quy trình hiện tại của `app/pipeline/runner.py`:
1. **Tuần tự nguyên khối (Monolithic Sequential Loop)**:
   - Toàn bộ 300 bài báo được thực thi qua từng stage một:
     - `HarvesterStage`: 300 bài metadata.
     - `FetcherStage`: 300 bài PDF/XML tải từng file một trong vòng lặp đơn luồng `for article in articles:`.
     - `ParserStage`: 300 bài parse tuần tự.
     - `NormalizerStage`: 300 bài lưu DB tuần tự.
2. **Thời gian chờ đợi cực kỳ lâu (15 - 25 phút)**:
   - Với trung bình 3-4 giây cho mỗi bài (kết nối HTTP tải PDF + parse TEI qua GROBID), 300 bài làm nghẽn tiến trình hơn 15 phút.
3. **Không có phản hồi tiến độ lũy tiến (Zero Incremental Feedback)**:
   - Người dùng trên Frontend phải ngồi chờ toàn bộ 300 bài chạy xong thì mới thấy số liệu cập nhật vào cơ sở dữ liệu. Nếu tiến trình bị đứt quãng giữa chừng (ví dụ ở bài 180), các bài trước đó không thể xem hoặc bị gián đoạn.

---

## 2. Giải Pháp Được Chọn: Hướng 3 - Hybrid (Chunking + Concurrency)

Người dùng đã lựa chọn **Phương án 3 (Hybrid)** kết hợp cả hai ưu điểm:
1. **Phân rã thành Micro-batches (Chunking)**:
   - Chia 300 bài thành các chunk nhỏ (mặc định: `CHUNK_SIZE = 30` bài/chunk $\rightarrow$ 10 chunk).
   - Mỗi chunk được xử lý trọn vòng đời: `Fetch` ➔ `Parse` ➔ `Normalize` ➔ `Commit DB`.
   - Cập nhật ngay `job.processed_articles`, `job.progress` sau mỗi chunk.
   - Frontend sẽ thấy tiến độ tăng dần sống động: `30/300 (10%)` ➔ `60/300 (20%)` ➔ `90/300 (30%)`...
2. **Đa nhiệm song song bên trong mỗi Chunk (Parallel Concurrency)**:
   - Trong mỗi chunk 30 bài, sử dụng **ThreadPoolExecutor / Worker Pool (5 luồng đồng thời)** cho `FetcherStage` và `ParserStage`.
   - 30 bài được tải và parse song song trong 5 luồng:
     - Thời gian mỗi chunk giảm từ $\approx 120\text{s}$ xuống còn **$\approx 18 - 25\text{s}$**!
     - Toàn bộ 300 bài chỉ mất khoảng **3 - 4 phút** (thay vì 20 phút).
3. **Cô lập lỗi (Fault Tolerance)**:
   - Một bài báo bị lỗi (HTTP 403, Cloudflare, hoặc file hỏng) sẽ chỉ đánh dấu `FAILED` riêng bài đó và không làm nghẽn các bài khác trong cùng chunk hoặc các chunk tiếp theo.

---

## 3. Kiến Trúc Kỹ Thuật Dự Kiến

```text
┌────────────────────────────────────────────────────────────────────────┐
│ HarvesterStage: Thu thập 300 metadata DOIs từ OpenAlex                 │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   │
                                   ▼
        ┌───────────────────────────────────────────────────────┐
        │ Chia 300 bài thành 10 Chunks (mỗi Chunk 30 bài)       │
        └──────────────────────────┬────────────────────────────┘
                                   │
    ┌──────────────────────────────┴──────────────────────────────┐
    │ Vòng lặp từng Chunk (Chunk 1 ➔ Chunk 10)                     │
    │                                                             │
    │  1. FetcherStage (ThreadPoolExecutor max_workers=5):        │
    │     - Tải 30 PDFs song song 5 luồng                         │
    │     - Gửi GROBID parse TEI-XML song song                    │
    │                                                             │
    │  2. Parser & NormalizerStage:                               │
    │     - Làm sạch, tách câu, chuẩn hóa cấu trúc                │
    │     - Bulk insert vào `NormalizedArticle`                   │
    │                                                             │
    │  3. Cập nhật tiến độ & DB Commit:                           │
    │     - `processed_articles += 30`                             │
    │     - `progress = (chunk_idx + 1) / total_chunks * 100`     │
    │     - Frontend Poller nhận ngay số liệu mới                 │
    └──────────────────────────────┬──────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Hoàn thành 10 chunks: Sinh / Cập nhật tổng thể Member 3 Style Profile   │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Rủi ro & Cách Phòng Tránh

1. **Quá tải GROBID container**:
   - Container GROBID được cấp 2GB RAM. Nếu chạy 20 luồng cùng lúc có thể gây OOM.
   - *Biện pháp:* Khống chế `MAX_WORKERS = 4-5` luồng, đủ để tối ưu băng thông mà không làm tràn RAM của GROBID.
2. **Rate Limit của nhà xuất bản**:
   - Tải quá nhanh từ 1 IP có thể bị tạm khóa (HTTP 429).
   - *Biện pháp:* Trong mỗi luồng tải, áp dụng độ trễ nhỏ (`time.sleep(0.1 - 0.2s)`) và tôn trọng `Retry-After`.
