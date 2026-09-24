# Journal Style Miner — Tổng hợp Brainstorm & Định hướng hệ thống

> Tài liệu tổng hợp các ý tưởng, quyết định kiến trúc, nghiệp vụ, dữ liệu và hướng triển khai đã brainstorm cho **Journal Style Miner**.  
> Tài liệu kỹ thuật gốc là cơ sở chính; các phần được bổ sung trong quá trình brainstorm được đánh dấu theo ngữ cảnh.

---

# 1. Tổng quan

## 1.1. Journal Style Miner là gì?

**Journal Style Miner** là một hệ thống nội bộ dùng để phân tích phong cách viết học thuật đặc trưng của từng journal.

Hệ thống không cố gắng mô tả journal bằng template cố định như:

> "Journal này thích dùng câu X."

Thay vào đó, hệ thống xây dựng một **Style Profile** dựa trên dữ liệu thực tế của nhiều bài báo và so sánh với **Reference Corpus**.

Ví dụ:

- 78% bài có Research Gap rõ ràng trong Introduction.
- Median sentence length là 24 từ.
- We-subject xuất hiện trong 31% câu phù hợp.
- Passive voice chiếm khoảng 18%.
- Một số lexical bundles xuất hiện nhiều hơn đáng kể so với các journal cùng lĩnh vực.
- Một số rhetorical moves thường xuất hiện theo chuỗi nhất định.

### Nguyên tắc cốt lõi

1. **Đối chiếu, không chỉ mô tả.**
2. **Phân tích theo từng section.**
3. **Mọi đặc trưng quan trọng phải có bằng chứng.**
4. **Style là một distribution, không phải một template cố định.**

---

# 2. Bài toán nghiệp vụ

Một tác giả muốn viết bài cho Journal A nhưng không biết:

- Journal thường viết Introduction như thế nào?
- Research Gap xuất hiện với tần suất bao nhiêu?
- Journal dùng câu dài hay ngắn?
- Mức độ dùng "we" thế nào?
- Passive voice phổ biến ra sao?
- Họ thường hedge/boost claim ở mức nào?
- Những lexical bundles nào đặc trưng?
- Các rhetorical moves thường đi theo thứ tự nào?

Thay vì bắt người dùng đọc hàng trăm bài báo, hệ thống:

```text
Nhiều bài báo
    ↓
NLP + Statistics
    ↓
So sánh Reference Corpus
    ↓
Style Profile
    ↓
Dashboard / API
    ↓
Style Checker
```

---

# 3. Hệ thống không làm gì?

Trong MVP, hệ thống **không**:

- Dự đoán khả năng bài được accept.
- Trả full-text bài báo ra ngoài.
- Sinh toàn bộ manuscript thay tác giả.
- Ép người dùng phải viết theo một template duy nhất.
- Dùng một LLM đọc toàn bộ hàng trăm bài để tự "đoán style".

Style Miner là công cụ **descriptive**, không phải công cụ viết thay tác giả.

---

# 4. Người dùng

| Actor | Mục tiêu |
|---|---|
| Author | Hiểu style journal và kiểm tra manuscript |
| Supervisor | Góp ý manuscript có số liệu |
| Admin | Quản lý journal, corpus và chạy phân tích |
| System Scheduler | Cập nhật dữ liệu journal định kỳ |

Web app là hệ thống nội bộ, sử dụng SSO của lab. Không có kế hoạch public/thu phí trong MVP.

---

# 5. Ý tưởng quan trọng: Journal Configuration

Một ý tưởng đã brainstorm và thống nhất là:

> Admin không trực tiếp thao tác với từng bài báo. Admin trước hết tạo một **Journal Configuration**.

Ví dụ:

```text
Journal: IEEE Software
ISSN: 0740-7459

Domain:
Software Engineering

Year From:
2021

Year To:
2025

Target Articles:
300

Reference Corpus:
Other Software Engineering Journals

Enabled:
Yes
```

Admin có thể bấm:

**Analyze Journal**

Hệ thống tạo một background job.

---

# 6. Luồng Analyze Journal

```text
Admin
  ↓
Journal Configuration
  ↓
Analyze Journal
  ↓
Create Analysis Job
  ↓
Harvest Metadata
  ↓
Find Full Text
  ↓
Parse JATS / GROBID
  ↓
Normalize
  ↓
Feature Extraction
  ↓
Compare Reference Corpus
  ↓
Build Style Profile
  ↓
Save Database
  ↓
Completed
```

Không nên chạy toàn bộ pipeline bên trong HTTP request vì một journal có thể có hàng trăm bài.

Phải dùng:

```text
API
 ↓
Job Queue
 ↓
Worker
 ↓
Pipeline
```

---

# 7. Kiến trúc tổng thể

Hệ thống gồm hai khối chính:

## 7.1. Offline Pipeline

Dùng để xây dựng Style Profile.

```text
Harvester
   ↓
Fetcher
   ↓
Parser
   ↓
Normalizer
   ↓
Feature Extractor
   ↓
Profile Builder
   ↓
Profile Store
```

## 7.2. Online Service

Dùng để phục vụ người dùng.

```text
User Manuscript
      ↓
Normalizer
      ↓
Feature Extractor
      ↓
Style Checker
      ↓
Journal Style Profile
      ↓
Report
```

Hai khối dùng **cùng Feature Extractor**, để manuscript được đo bằng cùng một "thước đo" với corpus.

---

# 8. Pipeline chi tiết

## 8.1. Harvester

Input:

```text
ISSN
Year From
Year To
```

Output:

- DOI
- title
- authors
- volume
- issue
- year
- article type
- license
- OA URL

Nguồn:

- OpenAlex
- Crossref

Lọc:

- Chỉ article phù hợp.
- Loại editorial.
- Loại erratum.
- Loại short review.

---

# 9. Fetcher

Fetcher tìm full-text.

Ưu tiên:

1. JATS XML
2. PDF OA
3. PDF được lab import từ thư viện

Raw file lưu trong:

```text
S3 / MinIO / R2
```

Không nên lưu PDF lớn trực tiếp trong PostgreSQL.

Mỗi Article có:

```text
source
license
checksum
storage_key
```

Checksum dùng để chống duplicate.

---

# 10. Nguồn dữ liệu

Các nguồn được brainstorm:

| Source | Vai trò |
|---|---|
| OpenAlex | Metadata / DOI / OA |
| Crossref | Metadata bổ sung |
| PMC OA | JATS XML |
| arXiv | Preprint cho reference corpus |
| MDPI | OA full-text |
| PLOS | OA full-text |
| Frontiers | OA full-text |
| PeerJ | OA full-text |
| Publisher TDM API | Full-text nếu thư viện có quyền |
| National Library | PDF chính cho subscription journal |
| Lab Inbox | Admin/member upload PDF |

Với bài subscription, cần xác nhận quyền TDM của thư viện.

Không crawl trái phép hoặc tải nguyên volume.

---

# 11. Parser

Ưu tiên:

```text
JATS XML
```

Nếu không có XML:

```text
PDF
 ↓
GROBID
 ↓
TEI XML
```

GROBID dùng để:

- Parse section.
- Tách paragraph.
- Tách sentence.
- Metadata.
- Structure.

Loại bỏ khỏi text phân tích:

- References.
- Formula.
- Caption.
- Nội dung không phù hợp.

---

# 12. Data Hierarchy

Dữ liệu có cấu trúc:

```text
Journal
   ↓
Issue
   ↓
Article
   ↓
Section
   ↓
Sentence
```

Feature có thể được tính ở:

- Sentence level
- Section level
- Article level

Sau đó aggregate thành:

```text
Style Profile
```

---

# 13. Pipeline State

Mỗi article có trạng thái:

```text
HARVESTED
    ↓
FETCHED
    ↓
PARSED
    ↓
NORMALIZED
    ↓
FEATURIZED
```

Mỗi bước phải:

- Idempotent.
- Có status.
- Có log.
- Có error.
- Có thể retry.
- Có thể chạy lại từng bước.

Profile phải gắn:

```text
corpus_snapshot_id
extractor_version
```

để kết quả tái lập được.

---

# 14. Corpus Snapshot

Đây là một khái niệm quan trọng.

Một Style Profile không nên nói đơn giản:

```text
IEEE Software style
```

mà phải biết profile được xây từ corpus nào.

Ví dụ:

```text
Snapshot #12

Journal:
IEEE Software

Period:
2021–2025

Articles:
300

Reference Corpus:
Other Software Engineering Journals

Extractor:
v1.2
```

Nếu chạy lại:

```text
2022–2026
```

thì tạo Snapshot mới.

Không overwrite snapshot cũ.

---

# 15. Reference Corpus

Reference Corpus là tập bài dùng làm baseline để so sánh.

Ví dụ:

```text
Target:
IEEE Software

Reference:
ACM journals
Elsevier Software Engineering journals
Other peer journals
```

Quan trọng:

> Không chỉ đếm journal mục tiêu. Phải biết feature đó có thực sự đặc trưng cho journal hay chỉ phổ biến trong toàn ngành.

Ví dụ:

```text
Target Journal:
"software development" = 31 / 10k words

Reference Corpus:
"software development" = 12 / 10k words
```

Từ đó mới xác định mức độ distinctive.

---

# 16. Feature Extraction

Các nhóm feature chính:

## 16.1. Sentence Length

Lưu distribution:

```text
P10
P25
P50
P75
P90
Mean
```

Ví dụ:

```text
P10 = 14 words
P50 = 24 words
P90 = 42 words
```

Không chỉ lưu average.

---

# 17. Lexical Keyness

So sánh lemma frequency của Target Journal với Reference Corpus.

Dùng:

- Log-likelihood
- Log-ratio
- p-value
- Frequency
- Per 10k words
- Document coverage

Một feature chỉ đưa vào profile nếu:

```text
p < 0.01
AND
|log-ratio| >= 1
```

Sau đó áp dụng multiple-testing correction như Bonferroni.

Nếu reference count = 0 thì dùng smoothing.

---

# 18. Domain Noise

Không phải từ nào journal dùng nhiều cũng là style.

Ví dụ:

```text
software
algorithm
dataset
machine learning
```

có thể chỉ phản ánh topic.

Do đó cần:

- Same peer scope.
- Loại/bớt domain terms.
- Theo dõi document coverage.
- Có thể giới hạn số bài mỗi author.
- Kiểm tra dispersion.

Mục tiêu:

```text
Topic feature
≠
Style feature
```

---

# 19. Lexical Bundles

Tìm cụm:

```text
3–6 grams
```

Ví dụ:

```text
in this paper we
the results show that
```

Threshold ban đầu:

```text
≥ 10 occurrences / million
AND
≥ 5% papers
```

Sau đó tiếp tục keyness test với Reference Corpus.

Lưu:

```text
bundle
length
frequency
per_million
log_ratio
LL
p_value
doc_coverage
section
```

---

# 20. Stance

Đo:

### Hedge

Ví dụ:

```text
may
might
could
suggest
possibly
```

### Booster

Ví dụ:

```text
clearly
significantly
demonstrates
```

Lưu:

```text
count
per_1k_words
doc_coverage
section
```

Có thể dùng:

- Hyland dictionary.
- Cautious language.
- Critical language.
- Reporting verbs.

---

# 21. Voice & Person

Các metric:

```text
we-subject share
passive voice share
active voice share
impersonal constructions
```

Ví dụ:

```text
we-subject = 31%
passive = 18%
```

---

# 22. Section Structure

Các section chính:

```text
Abstract
Introduction
Method
Results
Discussion
Conclusion
```

Có thể lưu:

```text
section presence
section length
section order
word count
sentence count
```

Ví dụ:

```text
Introduction:
median = 820 words

Method:
median = 1450 words

Results:
median = 1200 words

Discussion:
median = 1100 words
```

---

# 23. Rhetorical Moves

Đây là phần dùng để mô tả **cách journal triển khai lập luận**.

Ví dụ Introduction:

```text
BACKGROUND
   ↓
PROBLEM
   ↓
RESEARCH GAP
   ↓
OBJECTIVE
   ↓
CONTRIBUTION
```

Discussion:

```text
RESULT
   ↓
INTERPRETATION
   ↓
COMPARISON
   ↓
LIMITATION
```

---

# 24. Move Labeling

Không dùng LLM để đọc toàn bộ corpus.

Quy trình:

```text
~3,000 câu seed
       ↓
3 LLM
       ↓
Independent labeling
       ↓
2/3 agreement
       ↓
Accept
```

Nếu không đồng thuận:

```text
Judge LLM
    ↓
Resolve
    ↓
Unclear → exclude
```

Input LLM chỉ gồm:

```text
Previous sentence
Current sentence
Next sentence
```

Không gửi toàn bộ article.

Sau đó:

```text
LLM labels
   ↓
Adjudicated dataset
   ↓
Fine-tune SciBERT / DeBERTa
   ↓
Classify toàn corpus
```

LLM chỉ bootstrap.

Hàng tháng có thể lấy mẫu 1–2% câu mới để kiểm tra drift của model.

---

# 25. Move Data

Ví dụ:

```text
move:
RESEARCH_GAP

section:
INTRODUCTION

prevalence:
0.76

avg_position:
0.61

confidence:
0.89
```

Có thể thêm:

```text
gap_type
```

Các loại gap:

- Unexplored
- Underdeveloped
- Uncertain

và các taxonomy mở rộng.

---

# 26. Software Engineering-specific Moves

Taxonomy ban đầu cần bổ sung các move phù hợp CS/SE:

```text
Research Question
Threats to Validity
Contribution
Replication Package
Methodological Justification
```

Không nên lấy taxonomy của Social Science rồi áp nguyên xi cho Software Engineering.

---

# 27. Style Profile

Style Profile là kết quả cuối cùng của pipeline.

Có thể hình dung:

```text
Journal
   ↓
Corpus Snapshot
   ↓
Style Profile
   ├── Sentence Statistics
   ├── Lexical Features
   ├── Lexical Bundles
   ├── Rhetorical Moves
   ├── Stance
   ├── Voice / Person
   ├── Structure
   └── Exemplars
```

---

# 28. Database Design đề xuất

## Journal

```text
journal
---------
id
name
issn
publisher
domain
created_at
updated_at
```

## Journal Configuration

```text
journal_configuration
---------------------
id
journal_id
year_from
year_to
target_article_count
reference_corpus_id
enabled
created_at
updated_at
```

## Analysis Job

```text
analysis_job
------------
id
journal_id
configuration_id
status
progress
current_step
started_at
completed_at
article_total
article_processed
error_message
```

Status:

```text
PENDING
RUNNING
COMPLETED
FAILED
CANCELLED
```

---

# 29. Corpus Snapshot Table

```text
corpus_snapshot
---------------
id
journal_id
year_from
year_to
article_count
reference_corpus_id
created_at
```

---

# 30. Style Profile Table

```text
style_profile
-------------
id
journal_id
corpus_snapshot_id
extractor_version
version
status
created_at
```

Ví dụ:

```text
Style Profile v1
2021–2025

Style Profile v2
2022–2026
```

Không overwrite profile cũ.

---

# 31. Profile Feature

Có thể dùng bảng tổng quát:

```text
profile_feature
---------------
id
profile_id
section
feature_type
metric
value
unit
metadata
```

Ví dụ:

```text
feature_type = SENTENCE_LENGTH
metric       = P50
value        = 24
unit         = words
```

Hoặc:

```text
feature_type = WE_SUBJECT
metric       = SHARE
value        = 0.31
unit         = ratio
```

---

# 32. Lexical Feature

```text
lexical_feature
---------------
id
profile_id
section
term
frequency
per_10k
log_ratio
log_likelihood
p_value
doc_coverage
```

---

# 33. Lexical Bundle

```text
lexical_bundle
--------------
id
profile_id
section
text
n_gram
frequency
per_million
log_ratio
log_likelihood
p_value
doc_coverage
```

---

# 34. Rhetorical Move

```text
rhetorical_move
---------------
id
profile_id
section
move
gap_type
prevalence
avg_position
confidence
```

---

# 35. Exemplar

Exemplar là câu thật lấy từ corpus để chứng minh feature.

```text
exemplar
--------
id
profile_id
article_id
section
feature_id
move
sentence
doi
embedding
```

Chỉ hiển thị câu ngắn, có DOI.

Không trả full-text.

---

# 36. Style Profile JSON

Ví dụ conceptual:

```json
{
  "journal": "IEEE Software",
  "reference_corpus": "Software Engineering Peer Journals",
  "snapshot": "2021-2025",
  "extractor_version": "v1.2",
  "n_articles": 300,

  "sections": {
    "INTRODUCTION": {
      "sentence_length": {
        "p10": 14,
        "p50": 24,
        "p90": 42
      },

      "we_subject_share": 0.31,
      "passive_share": 0.18,

      "hedge_rate": 12.4,
      "booster_rate": 5.7,

      "moves": [
        {
          "move": "BACKGROUND",
          "prevalence": 0.91
        },
        {
          "move": "RESEARCH_GAP",
          "prevalence": 0.76
        },
        {
          "move": "OBJECTIVE",
          "prevalence": 0.84
        }
      ]
    }
  }
}
```

JSON có thể là API representation; database vẫn nên lưu dữ liệu dạng có cấu trúc để query/filter/version.

---

# 37. Style Profile phải trả lời được gì?

## Câu 1 — Journal viết câu như thế nào?

```text
Median = 24 words
P10 = 14
P90 = 42
```

## Câu 2 — Journal dùng từ/cụm gì?

```text
Top distinctive terms
Top lexical bundles
```

## Câu 3 — Journal lập luận thế nào?

```text
Background
→ Gap
→ Objective
→ Contribution
```

## Câu 4 — Journal diễn đạt claim thế nào?

```text
Hedge
Booster
We-subject
Passive
```

## Câu 5 — Có bằng chứng không?

```text
Statistic
   ↓
Prevalence
   ↓
Example sentence
   ↓
DOI
```

---

# 38. Style Checker

User upload:

```text
.docx
.tex
.pdf
```

và chọn:

```text
Target Journal
```

Hệ thống:

```text
Manuscript
    ↓
Normalizer
    ↓
Feature Extractor
    ↓
Compare Style Profile
    ↓
Warnings
    ↓
Report
```

---

# 39. Checker không viết lại bài

Checker chỉ:

- Chỉ ra điểm lệch.
- Hiển thị số liệu.
- Cho biết vị trí.
- Đưa câu mẫu thật.

Không tự động rewrite manuscript trong MVP.

---

# 40. Warning Rules

## Numeric Feature

Cảnh báo khi manuscript nằm ngoài:

```text
P10–P90
```

Ví dụ:

```text
Journal P50:
24 words

Your section:
49 words
```

---

## Rhetorical Move

Nếu move có:

```text
prevalence >= 70%
```

nhưng manuscript không có move đó:

```text
WARNING
```

Ví dụ:

```text
Research Gap

Journal prevalence:
87%

Your Introduction:
No clear Research Gap detected.
```

---

## Sequence

Nếu sequence của moves rất phổ biến nhưng manuscript có sequence hiếm:

```text
WARNING
```

---

# 41. Exemplar Search

Dùng embedding:

```text
User sentence
      ↓
Embedding
      ↓
Nearest corpus sentences
      ↓
Same rhetorical move
      ↓
Return exemplar
```

Có thể dùng:

- SPECTER2
- sentence-transformers
- pgvector

Không cần thêm vector database riêng.

---

# 42. Journal Comparison

Có chức năng:

```text
Compare Journal A vs Journal B
```

Ví dụ:

```text
                    Journal A    Journal B
Sentence P50           24            19
We-subject             31%           12%
Passive                18%           37%
Research Gap           76%           61%
Hedge / 1k             12.4           8.2
```

Không chỉ so sánh tổng thể mà có thể theo từng section.

---

# 43. Journal Drift

Theo dõi style thay đổi theo thời gian.

Ví dụ:

```text
2021
we-subject = 22%

2022
24%

2023
27%

2024
30%

2025
31%
```

API:

```text
GET /journals/{id}/drift?feature=we_subject_share
```

---

# 44. Dashboard

Admin:

```text
Journal Management
   ↓
Journal Configuration
   ↓
Analyze Journal
   ↓
Analysis Jobs
   ↓
Corpus
   ↓
Style Profile
```

User:

```text
Select Journal
   ↓
View Style Profile
   ↓
Upload Manuscript
   ↓
Style Checker
   ↓
Report
```

Frontend đề xuất:

```text
Next.js
Recharts / ECharts
```

---

# 45. API

Các API chính:

```http
GET /journals

GET /journals/{id}/profile?section=INTRO&version=latest

GET /compare?a={id}&b={id}

GET /journals/{id}/drift?feature=we_subject_share

POST /check
multipart: file + journal_id

GET /check/{job_id}

GET /exemplars?journal={id}&move=M2_gap&q=<sentence>
```

Có thể bổ sung:

```http
GET /journals/{id}/overlay.md
```

để export profile thành overlay cho agent viết academic paper.

---

# 46. Overlay cho AI Writing Agent

Một ý tưởng brainstorm quan trọng:

Từ Style Profile có thể sinh:

```text
styles/
   ieee_software.md
   acm_x.md
   journal_y.md
```

Overlay có thể chứa:

```text
Priorities
Writing Behaviour
Preferred Moves
Avoid
Evidence
```

Ví dụ:

```text
Journal:
IEEE Software

Introduction:
- Research Gap prevalence: 76%
- We-subject: 31%
- Median sentence length: 24
```

Mỗi recommendation phải có số liệu.

Không copy nguyên văn nội dung Academic Phrasebank.

---

# 47. Academic Phrasebank / taxonomy

Academic Phrasebank có thể được dùng như:

- Schema.
- Taxonomy.
- Seed pattern.
- Weak labeling.
- Functional classification.

Ví dụ phrase metadata:

```text
rhetorical_category
communicative_purpose
section_applicability
strength_level
caution_level
phrase_variants
```

Nhưng:

> Phrasebank là nguồn prescriptive, còn Style Miner phải phản ánh dữ liệu descriptive thực tế.

Nếu journal dùng "Moreover" rất nhiều thì profile phải phản ánh điều đó dù một guideline nào đó khuyên tránh.

Câu mẫu user thấy phải lấy từ corpus thực tế và có DOI.

---

# 48. Legal / Data Policy

Full-text chủ yếu là:

```text
National Library
+
Open Access
```

Quy tắc:

- Không crawl library proxy bằng script.
- Không download toàn volume trong một session.
- Nếu publisher có TDM API và thư viện có quyền → dùng TDM.
- Ghi source và license từng article.
- Article không rõ source/license → loại khỏi corpus.
- Full-text chỉ lưu nội bộ.
- Không trả full-text qua API.

---

# 49. LLM Privacy

Không gửi toàn bài cho LLM.

Chỉ gửi:

```text
previous sentence
current sentence
next sentence
```

LLM dùng để gán rhetorical move.

API cần:

- No-training/data-use agreement.
- Cache.
- Batch API.
- Rate limit.
- Budget limit.

---

# 50. User Manuscript Privacy

Manuscript của user:

```text
Chỉ dùng để check
↓
Không đưa vào corpus
↓
Không dùng để train
↓
Tự xóa ≤ 30 ngày
```

---

# 51. Tech Stack

## Backend

```text
Python
FastAPI
```

## NLP

```text
spaCy
scispaCy
SciBERT
DeBERTa-v3
```

## Parsing

```text
GROBID
lxml
JATS
TEI
```

## Embedding

```text
SPECTER2
sentence-transformers
pgvector
```

## Statistics

```text
pandas / Polars
SciPy
```

## Queue

```text
Prefect
hoặc
Celery + Redis
```

## Database

```text
PostgreSQL 16
pgvector
```

## Object Storage

```text
MinIO
S3
hoặc R2
```

## Raw analytical data

```text
Parquet
```

## Frontend

```text
Next.js
Recharts / ECharts
```

---

# 52. Infrastructure

MVP:

```text
1 VPS

4 vCPU
8–16 GB RAM
~200 GB storage
Docker Compose
```

Không cần Kubernetes trong MVP.

GPU:

```text
Chỉ thuê theo giờ
```

khi fine-tune.

Có thể dùng Colab trong giai đoạn thử nghiệm.

---

# 53. Chi phí mục tiêu

Budget:

```text
50–100 USD / month
```

Ước lượng:

| Thành phần | USD/tháng |
|---|---:|
| VPS | 20–40 |
| LLM API | 10–30 |
| GPU | 0–20 |
| Backup | ~5 |
| OpenAlex/Crossref | 0 |
| GROBID | 0 |
| Embedding self-host | 0 |
| Feature Extractor | 0 |
| Profile Builder | 0 |

Tổng:

```text
~35–95 USD/month
```

Nếu lab có server nội bộ thì giảm thêm.

---

# 54. MVP Scope

Bắt đầu:

```text
Computer Science
Software Engineering
```

Sau đó:

```text
Data Science
Education
```

Mỗi lĩnh vực:

```text
3–5 journals
```

Mỗi journal mục tiêu:

```text
~300 articles
5 năm gần nhất
```

300 là mục tiêu MVP, không phải điều kiện cứng cho mọi journal.

---

# 55. Education không dùng cùng Reference Corpus với CS

Education có đặc điểm học thuật khác.

Do đó:

```text
CS Journal
    ↓
CS Reference Corpus

Education Journal
    ↓
Education Reference Corpus
```

Không so Education với CS.

---

# 56. Roadmap

## P0 — Tuần 1–2

- Chọn journal.
- Chọn peer group.
- Hỏi thư viện về TDM.
- Thu thập ≥300 bài/journal nếu khả thi.

## P1 — Tuần 3–5

```text
Harvester
→ Fetcher
→ Parser
→ Normalizer
```

End-to-end.

## P2 — Tuần 5–6

Feature:

- Keyness.
- Bundle.
- Stance.
- Voice.
- Structure.

Kiểm chứng classifier journal.

Go/no-go:

```text
Macro-F1 ≥ 0.5
```

## P3 — Tuần 6–9

- Rhetorical move codebook.
- ~3,000 câu.
- Multi-LLM labeling.
- Judge.
- Fine-tune.

Target:

```text
Macro-F1 ≥ 0.75
```

## P4 — Tuần 8–11

- Style Profile.
- API.
- Dashboard.
- Compare.
- Drift.

## P5 — Tuần 10–13

Style Checker.

## P6 — Tuần 13–14

User study:

```text
10–15 authors
```

Mục tiêu:

```text
≥60% warnings hữu ích
```

---

# 57. Evaluation

## Journal classification

Dùng chỉ feature style, loại topic terms.

5 journals.

Split train/test theo năm.

Target:

```text
Macro-F1 ≥ 0.5
```

Random baseline với 5 journal:

```text
0.2
```

---

# 58. Profile Stability

Bootstrap 50% corpus.

So top-50 features.

Target:

```text
Jaccard ≥ 0.7
```

---

# 59. Parse Quality

100 bài có cả:

```text
PDF
+
JATS XML
```

So GROBID với XML gốc.

Target:

```text
Section accuracy ≥ 95%
Missed text ≤ 2%
```

---

# 60. Move Quality

Test:

```text
500 câu
```

Có judge.

Target:

```text
Macro-F1 ≥ 0.75
LLM agreement α ≥ 0.7
Arbitration ≤ 25%
```

---

# 61. Performance NFR

Checker:

```text
8,000 words
10 concurrent requests
P95 ≤ 60s
```

Profile API:

```text
P95 ≤ 300ms
```

Pipeline:

```text
≥100 articles/hour
```

trên VPS 4 vCPU.

---

# 62. Reproducibility

Chạy lại cùng:

```text
corpus_snapshot_id
+
extractor_version
```

phải cho kết quả giống nhau, ngoại trừ timestamp.

---

# 63. Explainability

100% warning phải có:

```text
Feature
+
Value
+
Expected range / prevalence
+
Evidence
```

Ví dụ:

```text
Research Gap

Journal prevalence: 87%

Your manuscript:
No clear Research Gap detected.

Example:
[short real sentence]

DOI:
...
```

---

# 64. Database Architecture tổng thể

```text
                    ┌─────────────────────┐
                    │       Journal       │
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │ JournalConfiguration│
                    └──────────┬──────────┘
                               │
                         Analyze
                               │
                    ┌──────────▼──────────┐
                    │    AnalysisJob      │
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │   CorpusSnapshot    │
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │    StyleProfile     │
                    └──────────┬──────────┘
                               │
       ┌───────────────────────┼──────────────────────┐
       │                       │                      │
       ▼                       ▼                      ▼
ProfileFeature          RhetoricalMove          Exemplar
       │
       ├── LexicalFeature
       ├── LexicalBundle
       ├── StanceFeature
       ├── StructureFeature
       └── VoiceFeature
```

---

# 65. Article Storage

Không nên:

```text
PostgreSQL
 └── PDF binary
```

Nên:

```text
Object Storage
 ├── raw/pdf
 ├── raw/jats
 ├── parsed/tei
 └── normalized
```

PostgreSQL chỉ giữ:

```text
metadata
status
storage_key
checksum
analysis results
```

---

# 66. Ý tưởng quan trọng nhất về Style Profile

Style Profile **không phải**:

```text
Journal X dùng:
- câu 20 từ
- từ A
- từ B
- cấu trúc C
```

mà là:

```text
Journal X

Sentence length
    ↓
Distribution

Lexical usage
    ↓
Keyness vs Reference

Rhetorical moves
    ↓
Prevalence + sequence

Stance
    ↓
Rate / 1k

Voice
    ↓
Distribution

Structure
    ↓
Section statistics

Evidence
    ↓
Real sentences + DOI
```

Tức là:

> **Style Profile = một tập phân phối thống kê + rhetorical patterns + evidence được xây dựng từ corpus thực tế.**

---

# 67. Luồng hoàn chỉnh của sản phẩm

## Admin

```text
Create Journal
      ↓
Create Journal Configuration
      ↓
Set:
  ISSN
  Domain
  Years
  Article target
  Reference corpus
      ↓
Analyze Journal
      ↓
Analysis Job
      ↓
Pipeline
      ↓
Style Profile v1
```

## User

```text
Select Journal
      ↓
View Style Profile
      ↓
Understand:
  Sentence
  Lexical
  Structure
  Moves
  Stance
  Voice
      ↓
Upload Manuscript
      ↓
Style Checker
      ↓
Compare with Profile
      ↓
Warnings
      ↓
Real corpus exemplars
```

---

# 68. Ví dụ business flow hoàn chỉnh

Admin cấu hình:

```text
Journal:
IEEE Software

Years:
2021–2025

Target:
300 articles

Reference:
Other Software Engineering journals
```

Admin click:

```text
[ Analyze Journal ]
```

System:

```text
1. Get DOI list
2. Filter article
3. Find full-text
4. Store raw files
5. Parse
6. Normalize
7. Extract features
8. Compare reference
9. Build profile
10. Store profile
```

Kết quả:

```text
Style Profile v1
```

User vào:

```text
IEEE Software Style
```

thấy:

```text
Introduction

Sentence P50:
24 words

Research Gap:
76%

We-subject:
31%

Passive:
18%

Hedge:
12.4 / 1k

Top bundles:
...
```

User upload manuscript.

System phát hiện:

```text
Introduction

Research Gap:
Missing

Journal prevalence:
76%

Sentence length:
P90 exceeded

We-subject:
Lower than journal distribution
```

và đưa exemplar từ corpus.

---

# 69. Những điểm cần tránh

### Không dùng LLM cho mọi thứ

Sai:

```text
300 papers
 ↓
LLM đọc hết
 ↓
"Journal style = ..."
```

Đúng:

```text
300 papers
 ↓
NLP + Statistics
 ↓
Profile
```

LLM chỉ dùng cho:

```text
Seed rhetorical labels
+
Adjudication
```

---

### Không overwrite Profile

Sai:

```text
Profile
 ↓
Run again
 ↓
Overwrite
```

Đúng:

```text
Profile v1
Profile v2
Profile v3
```

mỗi profile gắn snapshot.

---

### Không dùng topic làm style

Sai:

```text
Journal dùng "machine learning" nhiều
→ style của journal là machine learning
```

Đúng:

```text
Remove / control domain terms
+
Compare peer corpus
+
Keyness
+
Dispersion
```

---

### Không coi style là template

Sai:

```text
Introduction phải có đúng 5 câu
```

Đúng:

```text
87% papers contain Research Gap
Median sentence length = ...
Typical move sequence = ...
```

---

# 70. Các câu hỏi còn mở

Trước khi P0 cần chốt:

1. Chính xác 3–5 journal đầu tiên là gì?
2. Reference Corpus của từng journal là gì?
3. Thư viện có quyền TDM với publisher nào?
4. Lab có server nội bộ không?
5. SSO đang dùng hệ thống nào?
6. Manuscript retention có đúng 30 ngày không?
7. R2/MinIO/S3 nào được dùng làm object storage?
8. Celery + Redis hay Prefect?
9. Database deployment ở đâu?
10. Các taxonomy/move chính thức cho CS/SE sẽ chốt thế nào?

---

# 71. Ý tưởng mở rộng sau MVP

Có thể mở rộng:

- Data Science.
- Education.
- Move cho toàn bộ section.
- Citation style.
- Figure/table features.
- Word/Overleaf plugin.
- Journal recommender.
- Journal fit analysis.
- Style overlay cho AI writing agent.
- Automatic periodic corpus update.
- Profile drift.
- Multi-language support.

---

# 72. Kết luận kiến trúc

Mô hình cuối cùng có thể hiểu cực ngắn như sau:

```text
             ADMIN
               │
               ▼
      Journal Configuration
               │
               ▼
         Analyze Journal
               │
               ▼
         Analysis Job
               │
               ▼
      ┌─────────────────┐
      │ Offline Pipeline│
      └────────┬────────┘
               │
               ▼
        Corpus Snapshot
               │
               ▼
         Style Profile
               │
       ┌───────┴────────┐
       ▼                ▼
   Dashboard        Style Checker
                         │
                         ▼
                    Manuscript
```

Và bản chất dữ liệu:

```text
Journal
  = danh tính journal

Journal Configuration
  = cách admin muốn phân tích journal

Corpus Snapshot
  = tập bài báo cụ thể được dùng

Style Profile
  = kết quả phân tích của snapshot

Profile Features
  = những bằng chứng thống kê tạo nên style

Exemplars
  = câu thật chứng minh feature

Style Checker
  = so manuscript với Style Profile
```

**Một câu mô tả toàn bộ hệ thống:**

> Journal Style Miner thu thập corpus bài báo của từng journal, so sánh các đặc trưng ngôn ngữ và rhetorical patterns với reference corpus cùng lĩnh vực, xây dựng Style Profile có phiên bản và bằng chứng, sau đó dùng profile đó để phân tích, so sánh và kiểm tra manuscript của người dùng.
