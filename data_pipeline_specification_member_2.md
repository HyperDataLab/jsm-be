# Member 2 — Data Pipeline Specification

## 1. Mục tiêu (Objective)

Xây dựng hệ thống pipeline xử lý dữ liệu bài báo khoa học tự động: từ khâu thu thập metadata thông qua định danh (ISSN, khoảng năm) đến khi hoàn tất làm sạch, chuẩn hóa cấu trúc dữ liệu (`NormalizedArticle`) để chuyển giao cho **Member 3 (NLP / Feature Extraction)**.

### Sơ đồ tổng quan luồng dữ liệu (High-Level Architecture)

```
Input: ISSN + Year Range
       ↓
[ 1. Harvester ]  ──> Lấy danh sách metadata từ OpenAlex / Crossref
       ↓
[ 2. Fetcher ]    ──> Tải JATS XML / PDF bản Open Access hoặc Library
       ↓
[ 3. Parser ]     ──> Bóc tách cấu trúc (JATS XML Parser / GROBID Fallback)
       ↓
[ 4. Normalizer ] ──> Chuẩn hóa section, Sentence Splitting, Tokenization
       ↓
Output: NormalizedArticle
       ↓
Chuyển giao cho Member 3 (NLP Feature Extractor)

```

## 2. Chi Tiết Các Module Thành Phần

### 2.1. Harvester Module

* **Đầu vào (Input):**

  * `ISSN` (Print hoặc Electronic).

  * Khoảng năm xuất bản (`from_year` – `to_year`).

* **Nguồn dữ liệu:** OpenAlex API, Crossref API.

* **Metadata cần trích xuất:**

  * `doi`: DOI duy nhất của bài báo.

  * `title`: Tiêu đề bài báo.

  * `year`, `volume`, `issue`.

  * `article_type`: Loại ấn phẩm.

  * `license`: Thông tin bản quyền / Creative Commons.

  * `oa_url`: Đường dẫn tải bản mở (nếu có).

* **Quy tắc lọc dữ liệu (Filter Rules):**

  * **Chỉ lấy:** `article` (Research Articles).

  * **Loại bỏ:** `Editorial`, `Erratum`, `Corrigendum`, `Short Review`, `Book Review`, `Correspondence`.

  * **Deduplication:** Kiểm tra trùng lặp DOI trước khi đưa vào hàng đợi.

#### Schema Output Metadata Mẫu:

```
{
  "doi": "10.xxxx/example.doi",
  "title": "A Systematic Study on Data Pipelines for NLP",
  "year": 2025,
  "volume": "10",
  "issue": "2",
  "article_type": "article",
  "license": "CC-BY-4.0",
  "oa_url": "https://example.org/article.pdf"
}

```

### 2.2. Fetcher Module

* **Nhiệm vụ:** Thu thập tệp nội dung toàn văn (full-text) dựa vào metadata/DOI.

* **Chiến lược ưu tiên tải (Resolution Priority):**

  1. **JATS XML** (Ưu tiên cao nhất do cấu trúc rõ ràng).

  2. **PDF** (Phương án dự phòng nếu không có XML):

     * Tải từ nguồn Open Access (`oa_url`).

     * Import từ kho PDF nội bộ do lab cung cấp.

* **Yêu cầu kỹ thuật:**

  * **Download & Storage:** Lưu trữ tệp raw (`.xml` hoặc `.pdf`) vào Object Storage (MinIO, S3 hoặc tương đương).

  * **Network Resilience:** Cơ chế Retry (Exponential Backoff), tôn trọng Rate Limit của API nguồn.

  * **Tính toàn vẹn & Bản quyền:** Tính mã kiểm tra Checksum (MD5/SHA256), kiểm tra điều kiện bản quyền (License Check), ngăn chặn tải trùng lặp.

### 2.3. Parser Module

* **Nhiệm vụ:** Trích xuất nội dung văn bản và cấu trúc bài báo từ tệp thô.

* **Quy tắc xử lý:**

  * **Nếu có JATS XML:** Dùng parser native (JATS parser) để bóc tách cấu trúc trực tiếp.

  * **Nếu chỉ có PDF:** Đẩy qua GROBID server $\rightarrow$ Trích xuất TEI XML $\rightarrow$ Parse sang cấu trúc thống nhất.

```
Tệp thô ──┬──> [JATS XML] ───────> JATS Parser ───┐
          │                                        ├──> Parsed Article
          └──> [Raw PDF]  ──> GROBID ──> TEI XML ──┘

```

* **Trường dữ liệu cần lấy:**

  * `title`, `authors`, `abstract`.

  * `sections`, `paragraphs`, raw text.

* **Nội dung cần làm sạch và loại bỏ:**

  * Tài liệu tham khảo (References / Bibliography).

  * Công thức toán học (Formulas / MathML / LaTeX blocks).

  * Chú thích hình ảnh (Figure captions).

  * Chú thích bảng biểu (Table captions).

### 2.4. Normalizer Module

* **Nhiệm vụ:** Tiêu chuẩn hóa dữ liệu sau khi parse để Member 3 có thể dùng ngay cho các mô hình NLP.

* **Pipeline xử lý nội bộ:**

```
Parsed Article ──> Normalize Section ──> Sentence Splitting ──> Tokenization ──> NormalizedArticle

```

* **Chuẩn hóa Section Types:**
  Map tất cả tiêu đề gốc về các nhãn chuẩn:

  * `ABS`: Abstract

  * `INTRO`: Introduction

  * `BG`: Background / Related Work

  * `METHOD`: Methodology / Materials and Methods

  * `RESULT`: Results / Findings

  * `DISC`: Discussion

  * `CONCL`: Conclusion

  * *(Lưu ý: Luôn giữ cả `original_section_title` và `normalized_section_type`).*

#### Cấu trúc dữ liệu đầu ra chuẩn (`NormalizedArticle`):

```
{
  "article_id": "article-001",
  "doi": "10.xxxx/example",
  "title": "A Systematic Study on Data Pipelines for NLP",
  "year": 2025,
  "sections": [
    {
      "type": "INTRO",
      "original_title": "1. Introduction and Background",
      "sentences": [
        {
          "sentence_id": "s001",
          "text": "This study investigates modern data normalization pipelines.",
          "tokens": ["This", "study", "investigates", "modern", "data", "normalization", "pipelines", "."]
        }
      ]
    }
  ]
}

```

## 3. Quản Lý Pipeline & Vận Hành Hệ Thống

Member 2 chịu trách nhiệm đảm bảo tính ổn định, chịu lỗi và khả năng mở rộng của pipeline:

* **State Tracking:** Mỗi bài báo phải được theo dõi trạng thái qua máy trạng thái (State Machine):
  

  $$
  \text{harvested} \longrightarrow \text{fetched} \longrightarrow \text{parsed} \longrightarrow \text{normalized} \longrightarrow \text{featurized (Member 3)}
  $$

  
  *(Member 2 phụ trách và cam kết tới trạng thái `normalized`).*

* **Idempotency (Tính bất biến):** Chạy lại một tiến trình với cùng một input không làm nhân bản dữ liệu hay sinh lỗi phụ.

* **Resilience:** Cơ chế tự động thử lại (Retry) khi gặp sự cố mạng/dịch vụ, khả năng phục hồi (Resume) từ điểm dừng mà không cần chạy lại từ đầu.

* **Concurrency:** Sử dụng Message/Job Queue (Celery, RQ, RabbitMQ hoặc Redis Queue) cho phép xử lý song song (parallel) theo từng bài báo.

## 4. API & Tích Hợp

### 4.1. RESTful API Endpoints (Đề xuất)

Member 2 cung cấp hệ thống backend API để phục vụ quản lý và dashboard:

| **Method** | **Endpoint** | **Mô tả** | 
| `POST` | `/api/v1/analysis` | Tạo một job crawl/xử lý mới theo ISSN và năm | 
| `GET` | `/api/v1/analysis/{job_id}` | Xem tiến độ tổng quan của job | 
| `GET` | `/api/v1/analysis/{job_id}/articles` | Xem danh sách và trạng thái chi tiết của từng bài | 
| `POST` | `/api/v1/analysis/{job_id}/retry` | Kích hoạt chạy lại cho các bài báo bị lỗi (`failed`) | 

### 4.2. Hỗ Trợ UI Monitoring (Member 4)

* Member 2 **không phụ trách làm UI**, chỉ cung cấp API/data metrics để **Member 4** xây dựng dashboard giám sát.

* Số liệu cần cung cấp theo thời gian thực (ví dụ):

  * **Total Articles:** $300$

  * **Harvested:** $300$ | **Fetched:** $298$ | **Parsed:** $296$ | **Normalized:** $294$ | **Failed:** $6$

### 4.3. Cam Kết Đầu Ra với Member 3

* **Hợp đồng dữ liệu (Data Contract):** `NormalizedArticle`.

* **Phân định trách nhiệm:** Member 3 hoàn toàn không cần quan tâm dữ liệu ban đầu đến từ nguồn nào (OpenAlex, Crossref, JATS XML hay PDF scan) và được parse qua engine nào (GROBID hay native XML parser).

## 5. Tiêu Chuẩn Hoàn Thành (Definition of Done - DoD)

* \[ \] **Harvester:** Lọc đúng ISSN, khoảng năm; lấy đầy đủ metadata; deduplicate và lọc bỏ bài phi nghiên cứu.

* \[ \] **Fetcher:** Download ổn định JATS XML/PDF; lưu trữ Object Storage; có checksum, retry và kiểm tra license.

* \[ \] **Parser:** Tích hợp JATS XML parser và GROBID fallback; loại bỏ triệt để reference, formula, caption.

* \[ \] **Normalizer:** Chuẩn hóa section type về 7 nhóm chuẩn; tách câu (sentence splitting); tokenization chuẩn xác.

* \[ \] **Pipeline Core:** Tích hợp Job Queue; quản lý state rõ ràng; đảm bảo tính Idempotency, Retry, Resume; hỗ trợ chạy song song.

* \[ \] **Integration & Docs:** Member 3 xác nhận đọc tốt schema `NormalizedArticle`; API theo dõi hoạt động; có bộ unit/integration test và tài liệu hướng dẫn vận hành (`README.md`).

## 6. Mục Tiêu Hiệu Năng & Kết Quả Bàn Giao

* **Hiệu năng kỳ vọng:** Đạt tối thiểu $\ge 100\text{ articles/giờ}$ trên cấu hình máy chủ **VPS 4 vCPU / 8GB RAM**.

* **Kịch bản nghiệm thu (End-to-End Test):**

```
Input: ISSN + Year Range (300 Articles)
  ──> Harvester (OpenAlex/Crossref)
  ──> Fetcher (JATS/PDF Object Storage)
  ──> Parser (XML/GROBID)
  ──> Normalizer
  ──> Output: 300 NormalizedArticle (Bàn giao thành công cho Member 3)

```