# Tài liệu Bàn giao & Hướng dẫn Kỹ thuật: Module NLP & Style Profile (Member 3)

> **Dự án:** Scientific Journal Publication Trend Tracking System (Hyperdatalab - SWP391)  
> **Nhánh Git:** `khanh/feature/nlp-feature-extractor`  
> **Tác giả:** Member 3 (NLP Feature Extractor & Style Profile Engineer)  
> **Phiên bản Extractor:** `v1.0`  
> **Cập nhật:** 23/09/2026  

---

## MỤC LỤC

1. [Tổng quan Kiến trúc & Luồng Xử lý Dữ liệu](#1-tổng-quan-kiến-trúc--luồng-xử-lý-dữ-liệu)
2. [Cấu trúc Thư mục Module trong Source Code](#2-cấu-trúc-thư-mục-module-trong-source-code)
3. [Giải thích Chi tiết Từng Chỉ số & Ý nghĩa Kỹ thuật](#3-giải-thích-chi-tiết-từng-chỉ-số--ý-nghĩa-kỹ-thuật)
   - [3.1. Bộ Từ điển Lập trường Học thuật Hyland (Stance Lexicons)](#31-bộ-từ-điển-lập-trường-học-thuật-hyland-stance-lexicons)
   - [3.2. Phân phối Phân vị Độ dài Câu (Sentence Length Distribution)](#32-phân-phối-phân-vị-độ-dài-câu-sentence-length-distribution)
   - [3.3. Ngôi kể & Thể câu (Voice & Person)](#33-ngôi-kể--thể-câu-voice--person)
   - [3.4. Bước Lập luận Khoa học (Rhetorical Move Analysis)](#34-bước-lập-luận-khoa-học-rhetorical-move-analysis)
   - [3.5. Cụm từ Học thuật Cố định (Lexical Bundles 3–6 grams)](#35-cụm-từ-học-thuật-cố-định-lexical-bundles-36-grams)
   - [3.6. Phân tích Dị biệt Thống kê (Keyness Analysis) & Lọc Nhiễu Chủ đề](#36-phân-tích-dị-biệt-thống-kê-keyness-analysis--lọc-nhiễu-chủ-đề)
   - [3.7. Trích xuất Câu mẫu Thực tế (Exemplars) kèm DOI](#37-trích-xuất-câu-mẫu-thực-tế-exemplars-kèm-doi)
4. [Bảng Từ điển Dữ liệu (Data Dictionary - Tra cứu Schema)](#4-bảng-từ-điển-dữ-liệu-data-dictionary---tra-cứu-schema)
5. [Danh sách REST API Endpoints (FastAPI)](#5-danh-sách-rest-api-endpoints-fastapi)
6. [Hướng dẫn Kiểm thử (Pytest & CLI)](#6-hướng-dẫn-kiểm-thử-pytest--cli)
7. [Hướng dẫn Phối hợp Liên thành viên (Member 2 & Member 4)](#7-hướng-dẫn-phối-hợp-liên-thành-viên-member-2--member-4)

---

## 1. Tổng quan Kiến trúc & Luồng Xử lý Dữ liệu

Module NLP chịu trách nhiệm giải quyết bài toán: **Làm sao để đo lường định lượng phong cách viết bài báo khoa học của một Tạp chí (Journal) và cung cấp tiêu chuẩn đối sánh cho tác giả?**

Thay vì dùng một mô hình LLM chung chung (vốn tốn kém chi phí token, chậm và khó định lượng), hệ thống áp dụng phương pháp **Multi-layer Quantitative NLP Engine** kết hợp giữa thống kê, luật ngôn ngữ, từ điển học thuật chuyên ngành và thuật toán kiểm định dị biệt (Keyness Analysis).

```text
       MEMBER 2 (Data Pipeline)
      NormalizedArticle (JSON)
                 │
                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│ MEMBER 3: NLP Engine (app/modules/nlp/)                               │
│                                                                        │
│ 1. Rule & Lexicons: Hyland Dictionary (Hedges, Boosters, Reporting)    │
│ 2. Statistical NLP: Sentence Length Distribution (P10, P25..P90, Mean) │
│ 3. Linguistic Dependency: Voice & Person (We-subject, Passive, Active) │
│ 4. AI Engine: Rhetorical Move Classifier (Intro & Discussion moves)    │
│ 5. Keyness Analysis: Log-Likelihood (LL), Log-Ratio, p-value (<0.01)   │
│ 6. Noise Filter: Domain Noise Filter & Document Coverage (>= 5%)       │
│ 7. Exemplar Extractor: Trích xuất câu mẫu thực tế kèm DOI nguồn        │
└────────────────────────────────────────────────────────────────────────┘
                 │
                 ├──> POST /api/v1/nlp/extract-features  ──> ArticleFeatures (Cấp bài báo)
                 │
                 └──> POST /api/v1/nlp/build-profile     ──> StyleProfile (Cấp Journal)
                                                                   │
                                                                   ▼
                                                         MEMBER 4 (Dashboard & Checker)
```

---

## 2. Cấu trúc Thư mục Module trong Source Code

Toàn bộ mã nguồn của Member 3 được đóng gói tại `app/modules/nlp/` trong backend:

```text
jsm-be/app/modules/nlp/
├── __init__.py
├── router.py                       # FastAPI Endpoints (/extract-features, /build-profile)
├── schemas/                        # Pydantic Schemas v2 (Data Contracts chuẩn)
│   ├── __init__.py
│   ├── normalized_article.py       # Input Schema nhận từ Member 2
│   ├── article_features.py         # Output Schema đặc trưng từng bài báo
│   └── style_profile.py            # Output Schema hồ sơ phong cách gửi Member 4
├── lexicons/                       # Từ điển lập trường học thuật chuẩn quốc tế
│   ├── __init__.py
│   ├── loader.py                   # LexiconRegistry tải và cache bộ nhớ hiệu năng cao
│   ├── hedges.txt                  # 118 từ cẩn trọng / nói giảm (may, suggest, possibly...)
│   ├── boosters.txt                # 109 từ khẳng định / nhấn mạnh (clearly, demonstrate...)
│   └── reporting_verbs.txt         # 185 động từ trích dẫn học thuật (argues, shows, claims...)
├── extractors/                     # Các module bóc tách đặc trưng
│   ├── __init__.py
│   ├── sentence_stats.py           # Phân phối độ dài câu phân vị P10..P90, Mean, StdDev
│   ├── voice_person.py             # Active/Passive, We-subject, Impersonal dummy 'it'
│   ├── stance_analyzer.py          # Tần suất Hedge/Booster/Reporting trên 1.000 từ
│   ├── lexical_bundles.py          # Khai thác cụm từ n-gram (3-6 grams) & top lemmas
│   └── rhetorical_classifier.py    # Phân loại bước lập luận học thuật (Rhetorical Moves)
├── services/                       # Tầng nghiệp vụ xử lý chính
│   ├── __init__.py
│   ├── feature_service.py          # Chuyển NormalizedArticle -> ArticleFeatures
│   └── profile_builder.py          # Tổng hợp 300+ bài -> Đối chuẩn Keyness -> StyleProfile
└── tests/                          # Bộ kiểm thử tự động & Dữ liệu mẫu
    ├── sample_normalized_article.json # Dữ liệu bài báo mẫu thực tế (full sections)
    └── test_nlp_pipeline.py        # Unit test tự động (Pytest - 100% pass)
```

---

## 3. Giải thích Chi tiết Từng Chỉ số & Ý nghĩa Kỹ thuật

### 3.1. Bộ Từ điển Lập trường Học thuật Hyland (Stance Lexicons)

#### Ý nghĩa Ngôn ngữ học:
Trong văn phong khoa học quốc tế, tác giả không viết theo cảm tính mà sử dụng hệ thống từ vựng thể hiện thái độ đối với thông tin đưa ra (**Metadiscourse / Stance**). Bộ từ điển này được GS. Ken Hyland (chuyên gia ngôn ngữ học ứng dụng hàng đầu) đúc kết từ hàng nghìn bài báo quốc tế.

Hệ thống quản lý 3 bộ từ vựng tại [`app/modules/nlp/lexicons/`](file:///d:/FPTU-Semester5/SWP391/ScientificJournalPublicationTrendTrackingSystem/jsm-be/app/modules/nlp/lexicons/):

1. **Hedges (Từ nói giảm / Thận trọng - 118 từ):**
   - *Ví dụ:* `may`, `might`, `suggest`, `indicate`, `possibly`, `presumably`, `assume`, `speculate`, `tend to`...
   - *Chức năng:* Giúp nhà nghiên cứu trình bày kết luận nhưng **không khẳng định tuyệt đối 100%**, chừa khoảng lùi khoa học trước các trường hợp biên hoặc ngoại lệ chưa kiểm chứng.
   - *Ứng dụng:* Đếm tần suất trên 1.000 từ (`hedge_rate_per_1k`). Journal có tỷ lệ Hedge cao thường mang phong cách thận trọng, đề cao phản biện.
2. **Boosters (Từ khẳng định / Nhấn mạnh - 109 từ):**
   - *Ví dụ:* `clearly`, `definitely`, `demonstrate`, `conclusively`, `significantly`, `vital`, `indisputable`, `established`...
   - *Chức năng:* Thể hiện sự tự tin, khẳng định sức nặng và tính đột phá của phát hiện mới.
   - *Ứng dụng:* Đếm tần suất trên 1.000 từ (`booster_rate_per_1k`). Giúp đo mức độ "quyết đoán" của tác giả.
3. **Reporting Verbs (Động từ trích dẫn - 185 từ):**
   - *Ví dụ:* `argue`, `claim`, `show`, `observe`, `propose`, `maintain`, `point out`, `refute`...
   - *Chức năng:* Thể hiện thái độ của tác giả đối với công trình của đồng nghiệp được trích dẫn (đồng thuận: *shows, proves*; trung lập: *reports, states*; hay hoài nghi: *claims, alleges*).
   - *Ứng dụng:* Đo mật độ trích dẫn học thuật (`reporting_verb_rate_per_1k`).

#### Vì sao số lượng từ này là ĐỦ?
- Các từ thể hiện Stance trong tiếng Anh học thuật thuộc nhóm **tập đóng (Closed/Semi-closed class)**, không phải thuật ngữ mở như tên bệnh hay tên thuật toán. 
- Danh mục ~100–200 từ chuẩn của Hyland đã bao phủ tới **95% – 98%** các trường hợp xuất hiện trong các bài báo tiếng Anh quốc tế.
- Các file được lưu dưới dạng `.txt` đơn giản, cho phép nhóm bổ sung thêm từ vựng mới bất cứ lúc nào mà không cần viết lại code.

---

### 3.2. Phân phối Phân vị Độ dài Câu (Sentence Length Distribution)

#### Vì sao bắt buộc phải dùng phân vị ($P_{10} \dots P_{90}$) thay vì Trung bình cộng (Average)?
- **Hạn chế của Trung bình cộng (Mean):** Trong một bài báo, tác giả có thể viết 5 câu ngắn (15 từ) và 1 câu cực dài (70 từ) chứa danh sách liệt kê. Giá trị trung bình cộng sẽ bị kéo lệch (skewed) lên ~24 từ, hoàn toàn che giấu đi thói quen viết câu thực tế.
- **Giá trị của Phân vị (Percentiles):**
  - **$P_{10}$ (Phân vị 10%):** Ngưỡng câu ngắn. Cho biết 10% số câu trong bài ngắn hơn mức này.
  - **$P_{25}$ (Tứ phân vị thứ nhất):** Mốc câu trung bình ngắn.
  - **$P_{50}$ (Trung vị - Median):** Phản ánh trung thực độ dài câu phổ biến nhất của Journal mà không bị méo bởi các câu dị biệt.
  - **$P_{75}$ (Tứ phân vị thứ ba):** Mốc câu trung bình dài.
  - **$P_{90}$ (Phân vị 90%):** Ngưỡng câu dài phức hợp.
  - **Mean & StdDev:** Cung cấp thêm giá trị kỳ vọng toán học và độ phân tán (độ nhịp điệu của câu văn).
- **Ứng dụng cho Member 4:** Cung cấp đủ 5 tham số để dựng **Biểu đồ hộp (Boxplot)** chuẩn mực trên giao diện Dashboard.

---

### 3.3. Ngôi kể & Thể câu (Voice & Person)

Mô-đun [`voice_person.py`](file:///d:/FPTU-Semester5/SWP391/ScientificJournalPublicationTrendTrackingSystem/jsm-be/app/modules/nlp/extractors/voice_person.py) phân tích cách Journal xử lý chủ thể phát ngôn:

1. **`we_subject_share` (Tỷ lệ câu có chủ ngữ là "We"):**
   - *Cách nhận diện:* Quét cấu trúc câu có chủ ngữ tác nhân trực tiếp: *We propose, We evaluated, Our team observed*.
   - *Ý nghĩa:* Tạp chí hướng tới sự chủ động của tác giả hay yêu cầu tính khách quan trung tính.
2. **`passive_share` (Tỷ lệ câu thể bị động):**
   - *Cách nhận diện:* Cấu trúc *auxiliary (is/are/was/were/been/being) + past participle (V-ed/bất quy tắc)*.
   - *Ý nghĩa:* Dồn trọng tâm vào đối tượng nghiên cứu và kết quả thực nghiệm hơn là người thực hiện (ví dụ: *"The model was trained on..."* thay vì *"We trained the model on..."*).
3. **`active_share` (Tỷ lệ câu thể chủ động):**
   - Được tính bằng $1.0 - \text{passive\_share}$. Giúp đo lường độ trực diện, dễ hiểu của văn phong.
4. **`impersonal_share` (Tỷ lệ cấu trúc vô nhân xưng):**
   - *Cách nhận diện:* Nhận diện cấu trúc dùng dummy pronoun "It": *"It has been demonstrated that...", "It was observed that..."*.
   - *Ý nghĩa:* Tránh dùng ngôi thứ nhất nhưng cũng không dùng bị động trực tiếp, thể hiện sự thật mang tính khách quan rộng rãi.

---

### 3.4. Bước Lập luận Khoa học (Rhetorical Move Analysis)

Mô-đun [`rhetorical_classifier.py`](file:///d:/FPTU-Semester5/SWP391/ScientificJournalPublicationTrendTrackingSystem/jsm-be/app/modules/nlp/extractors/rhetorical_classifier.py) phân loại từng câu văn theo chức năng lập luận học thuật trong cấu trúc IMRAD:

#### Trong phần Mở đầu (Introduction - INTRO / ABS):
- **`BACKGROUND` (Bối cảnh):** Giới thiệu tầm quan trọng, xu hướng công nghệ hoặc vấn đề chung (*"Modern enterprise applications increasingly adopt microservices..."*).
- **`RESEARCH_GAP` (Lỗ hổng nghiên cứu):** Chỉ ra điểm yếu, hạn chế của các phương pháp trước đó (*"However, existing tools fail to capture..."*).
- **`OBJECTIVE` (Mục tiêu nghiên cứu):** Tuyên bố giải pháp hoặc mục đích bài báo hướng đến (*"To address this limitation, in this paper we propose..."*).
- **`CONTRIBUTION` (Đóng góp cụ thể):** Liệt kê các đóng góp cốt lõi của bài viết (*"Specifically, our contributions are threefold..."*).

#### Trong phần Thảo luận / Kết quả (Discussion / Results - DISC / RESULT):
- **`RESULT` (Kết quả đo lường):** Công bố số liệu thực nghiệm (*"Results demonstrate that our approach outperforms..."*).
- **`INTERPRETATION` (Diễn giải ý nghĩa):** Giải thích lý do vì sao đạt được kết quả đó (*"This finding clearly suggests that dependency modeling plays a crucial role..."*).
- **`COMPARISON` (So sánh đối chứng):** So sánh với công trình đi trước (*"When compared with traditional monolithic tools..."*).
- **`LIMITATION` (Hạn chế & Thách thức):** Nêu rõ phạm vi chưa bao quát, nguy cơ đe dọa tính đúng đắn (*"Nevertheless, several potential threats to validity must be acknowledged..."*).

---

### 3.5. Cụm từ Học thuật Cố định (Lexical Bundles 3–6 grams)

- **Định nghĩa:** Là các chuỗi từ đi liền nhau thường xuyên xuất hiện trong văn bản học thuật (ví dụ: *"in this paper we", "the results show that", "on the other hand"*).
- **Phạm vi phân tích:** 3-grams đến 6-grams.
- **Tiêu chuẩn lọc chặt chẽ:**
  - Tần suất xuất hiện chuẩn hóa $\ge 10\text{ lần / 1.000.000 từ}$.
  - **Document Coverage $\ge 5\%$:** Phải xuất hiện ở ít nhất 5% số lượng bài báo trong kho dữ liệu để bảo đảm đây là cụm từ văn phong chung của tạp chí, không phải thói quen cá nhân của 1 tác giả.

---

### 3.6. Phân tích Dị biệt Thống kê (Keyness Analysis) & Lọc Nhiễu Chủ đề

#### Mục tiêu:
Tìm ra những từ vựng **thực sự mang tính phong cách (Style Feature)** của riêng Journal đó khi so sánh với một kho ngữ liệu học thuật đối chứng chuẩn (**Reference Corpus**).

#### Cơ sở Toán học:
1. **Log-Likelihood ($G^2$ statistic):**
   $$LL = 2 \sum O_i \ln\left(\frac{O_i}{E_i}\right)$$
   Đo lường mức độ dị biệt thống kê giữa tần suất quan sát được ($O$) và tần suất kỳ vọng ($E$).
2. **Log-Ratio (Effect Size):**
   $$\text{Log-Ratio} = \log_2\left(\frac{\text{Tần suất tương đối trong Journal}}{\text{Tần suất tương đối trong Reference Corpus}}\right)$$
   Đo mức độ sai khác về quy mô (ví dụ: Log-Ratio = +2 nghĩa là từ đó xuất hiện nhiều gấp 4 lần so với mức chuẩn chung).
3. **Mức ý nghĩa $p\text{-value}$:**
   Được tính toán từ phân phối $\chi^2$ với bậc tự do $df=1$.

#### Tiêu chuẩn Lọc Distinctive Feature:
Một từ chỉ được công nhận là **đặc trưng phong cách** khi thỏa mãn đồng thời:
$$p < 0.01 \quad \text{VÀ} \quad |\text{Log-Ratio}| \ge 1.0 \quad \text{VÀ} \quad \text{Doc Coverage} \ge 5\%$$

#### Lọc Nhiễu Chủ đề (Domain Noise Filter):
- **Quy tắc:** Từ mang tính chủ đề (Topic terms: *deep learning, microservices, dataset, algorithm*) **KHÔNG ĐƯỢC** coi là Style Features.
- **Giải pháp:** Áp dụng bộ lọc Document Coverage và độ phân tán (Dispersion). Các từ chuyên ngành hẹp chỉ xuất hiện tập trung trong vài bài sẽ bị loại bỏ; chỉ giữ lại các từ liên kết văn phong học thuật có độ phủ rộng (*furthermore, consequently, remarkably, nonetheless*).

---

### 3.7. Trích xuất Câu mẫu Thực tế (Exemplars) kèm DOI

- **Nguyên tắc cốt lõi: Style Profile không phải là bản quy tắc cứng nhắc.** Hệ thống không ép buộc *"câu phải đúng 20 từ"* hay *"phải dùng bị động"*.
- Thay vào đó, với mỗi đặc trưng (như `RESEARCH_GAP`, `LIMITATION`), hệ thống tự động trích xuất **1 câu văn mẫu thực tế** được viết hay nhất từ chính kho bài báo của Journal.
- **Bắt buộc đính kèm mã DOI:** Ví dụ câu *"This limitation suggests that current approaches fail to scale..."* kèm `DOI: 10.1109/TSE.2024.9998888`.
- **Lợi ích:** Cung cấp bằng chứng thực tế cho Member 4 hiển thị trực quan lên Dashboard cho người dùng tham khảo, đồng thời chỉ trích dẫn 1 câu ngắn nên hoàn toàn tuân thủ bản quyền học thuật quốc tế.

---

## 4. Bảng Từ điển Dữ liệu (Data Dictionary - Tra cứu Schema)

### 4.1. Input Schema: `NormalizedArticle` (Nhận từ Member 2)

| Tên trường | Kiểu dữ liệu | Ý nghĩa & Mô tả |
| :--- | :--- | :--- |
| `article_id` | `str` | Mã định danh duy nhất của bài báo trong hệ thống |
| `doi` | `str` (tùy chọn) | Mã Digital Object Identifier của bài báo (dùng định danh nguồn cho Exemplar) |
| `title` | `str` (tùy chọn) | Tiêu đề bài báo |
| `journal_id` | `str` (tùy chọn) | Mã định danh hoặc slug của tạp chí (ví dụ: `ieee-tse`) |
| `journal_name` | `str` (tùy chọn) | Tên đầy đủ của tạp chí khoa học |
| `publication_year`| `int` (tùy chọn) | Năm xuất bản |
| `authors` | `list[str]` | Danh sách tên các tác giả (dùng để kiểm tra thiên lệch tác giả) |
| `sections` | `list[Section]` | Danh sách các phân đoạn của bài báo |
| `sections[].type` | `SectionType` | Enum: `ABS`, `INTRO`, `METHOD`, `RESULT`, `DISC`, `CONCL`, `OTHER` |
| `sections[].title`| `str` (tùy chọn) | Tiêu đề gốc của section trong bài báo |
| `sections[].sentences`| `list[Sentence]` | Danh sách các câu thuộc phân đoạn |
| `sentences[].sentence_id`| `str` | ID định danh của câu (ví dụ: `s_intro_01`) |
| `sentences[].text`| `str` | Văn bản chuỗi hoàn chỉnh của câu |
| `sentences[].tokens`| `list[str]` (tùy chọn) | Danh sách từ sau khi tách từ (nếu có) |

---

### 4.2. Output Schema Cấp Bài: `ArticleFeatures`

| Tên trường | Kiểu dữ liệu | Ý nghĩa & Mô tả |
| :--- | :--- | :--- |
| `article_id` | `str` | Mã bài báo |
| `doi` | `str` (tùy chọn) | Mã DOI bài báo |
| `sections` | `dict[str, SectionFeatures]` | Bản đồ đặc trưng theo từng Section (`INTRO`, `DISC`...) |
| `sections[].total_sentences` | `int` | Tổng số câu trong section |
| `sections[].total_words` | `int` | Tổng số từ trong section |
| `sections[].sentence_length` | `SentenceLengthDistribution` | Bộ phân vị: `p10`, `p25`, `p50`, `p75`, `p90`, `mean`, `std_dev` |
| `sections[].we_subject_share` | `float` (0.0 – 1.0) | Tỷ lệ câu có chủ ngữ là "We" |
| `sections[].passive_share` | `float` (0.0 – 1.0) | Tỷ lệ câu ở thể bị động |
| `sections[].active_share` | `float` (0.0 – 1.0) | Tỷ lệ câu ở thể chủ động |
| `sections[].impersonal_share` | `float` (0.0 – 1.0) | Tỷ lệ câu ở thể vô nhân xưng (*It has been shown...*) |
| `sections[].hedge_rate_per_1k` | `float` | Mật độ từ cẩn trọng (Hedges) trên mỗi 1.000 từ |
| `sections[].booster_rate_per_1k`| `float` | Mật độ từ khẳng định (Boosters) trên mỗi 1.000 từ |
| `sections[].reporting_verb_rate_per_1k` | `float` | Mật độ động từ trích dẫn trên mỗi 1.000 từ |
| `sections[].lexical_features`| `list[LexicalItem]` | Danh sách top từ vựng kèm tần suất chuẩn hóa / 10k từ |
| `sections[].bundles` | `list[LexicalBundleItem]`| Cụm n-gram 3–6 từ và số lần xuất hiện |
| `sections[].rhetorical_moves`| `list[RhetoricalMoveItem]`| Gán nhãn lập luận (`sentence_id`, `move`, `confidence`) |

---

### 4.3. Output Schema Cấp Tạp Chí: `StyleProfile` (Bàn giao cho Member 4)

| Tên trường | Kiểu dữ liệu | Ý nghĩa & Mô tả |
| :--- | :--- | :--- |
| `journal_id` | `str` | Mã định danh tạp chí (ví dụ: `ieee-tse`) |
| `journal_name` | `str` | Tên đầy đủ tạp chí |
| `reference_corpus_id`| `str` | ID kho ngữ liệu đối chuẩn (ví dụ: `ref-general-academic-2024`) |
| `corpus_snapshot_id` | `str` | ID snapshot phiên bản bài báo (ví dụ: `snap-2021-2025`) |
| `extractor_version` | `str` | Phiên bản thuật toán trích xuất (`v1.0`) |
| `total_articles_analyzed`| `int` | Tổng số bài báo được tổng hợp (khuyến nghị $\ge 300$ bài) |
| `sections` | `dict[str, SectionStyleProfile]` | Bản đồ hồ sơ phong cách theo từng Section chuẩn |
| `sections[].sentence_length_distribution` | `SentenceLengthDistribution` | Phân phối chuẩn độ dài câu của cả Journal |
| `sections[].voice_and_person` | `VoiceAndPersonSummary` | Tỷ lệ trung bình: `we_subject_share`, `passive_share`, `active_share`, `impersonal_share` |
| `sections[].stance` | `StanceSummary` | Tần suất trung bình: `hedge_rate_per_1k`, `booster_rate_per_1k`, `reporting_verb_rate_per_1k` |
| `sections[].key_distinctive_words` | `list[KeyDistinctiveWord]` | Từ vựng đặc trưng vượt qua kiểm định Keyness (`word`, `log_likelihood`, `log_ratio`, `p_value`, `doc_coverage`) |
| `sections[].lexical_bundles` | `list[LexicalBundleProfile]`| Cụm từ cố định đặc trưng (`bundle`, `length`, `per_million`, `log_ratio`, `doc_coverage`) |
| `sections[].rhetorical_move_distribution` | `dict[str, float]` | Tỷ lệ phân bố các bước lập luận (ví dụ: `BACKGROUND`: 0.35, `RESEARCH_GAP`: 0.25...) |
| `sections[].exemplars` | `list[ExemplarItem]` | Danh sách câu trích dẫn mẫu thực tế (`feature`, `text`, `doi`, `prevalence`) |

---

## 5. Danh sách REST API Endpoints (FastAPI)

Tất cả các API được đăng ký tiền tố `/api/v1/nlp`:

| Phương thức | Đường dẫn API | Mục đích sử dụng | Body Request | Body Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/nlp/extract-features` | Trích xuất chỉ số của **1 bài báo lẻ** | `NormalizedArticle` | `ArticleFeatures` |
| `POST` | `/api/v1/nlp/build-profile` | Tổng hợp và đối chuẩn tạo **Style Profile cho cả Journal** | `BuildProfileRequest` | `StyleProfile` |

Swagger UI tương tác trực quan: **`http://localhost:8000/docs#/`** (Nhóm tag: `NLP Feature Extractor & Style Profile`).

---

## 6. Hướng dẫn Kiểm thử (Pytest & CLI)

### 6.1. Kiểm thử Tự động qua Pytest (100% Pass)
Chạy lệnh kiểm thử toàn diện toàn bộ pipeline (validate schema, extract features, build profile):
```bash
python -m pytest app/modules/nlp/tests/test_nlp_pipeline.py -v
```

### 6.2. Kiểm thử nhanh Trích xuất Đặc trưng 1 Bài báo
```bash
python -c "import json; from app.modules.nlp.schemas import NormalizedArticle; from app.modules.nlp.services import FeatureExtractorService; data = json.load(open('app/modules/nlp/tests/sample_normalized_article.json', encoding='utf-8')); art = NormalizedArticle.model_validate(data); feats = FeatureExtractorService.extract_features(art); print('Intro Median Sentence Length (P50):', feats.sections['INTRO'].sentence_length.p50); print('We-subject Share:', feats.sections['INTRO'].we_subject_share); print('Moves:', [m.move for m in feats.sections['INTRO'].rhetorical_moves])"
```

### 6.3. Kiểm thử Tạo Style Profile và Trích xuất Exemplar kèm DOI
```bash
python -c "import json; from app.modules.nlp.schemas import NormalizedArticle; from app.modules.nlp.services import StyleProfileBuilder; data = json.load(open('app/modules/nlp/tests/sample_normalized_article.json', encoding='utf-8')); art = NormalizedArticle.model_validate(data); profile = StyleProfileBuilder.build_profile(journal_id='ieee-tse', articles=[art, art]); print('Journal Profile:', profile.journal_name); print('Intro Exemplar text:', profile.sections['INTRO'].exemplars[0].text); print('DOI Nguon:', profile.sections['INTRO'].exemplars[0].doi)"
```

---

## 7. Hướng dẫn Phối hợp Liên thành viên (Member 2 & Member 4)

### Dành cho Member 2 (Data Pipeline):
* **Nhiệm vụ của Member 2:** Thu thập dữ liệu từ PDF/HTML, bóc tách cấu trúc và làm sạch văn bản.
* **Yêu cầu đầu ra:** Member 2 chỉ cần định dạng dữ liệu đầu ra đúng theo schema [`app/modules/nlp/schemas/normalized_article.py`](file:///d:/FPTU-Semester5/SWP391/ScientificJournalPublicationTrendTrackingSystem/jsm-be/app/modules/nlp/schemas/normalized_article.py).
* **Quy ước Section:** Chuẩn hóa các đề mục trong bài về đúng 6 loại chính: `ABS`, `INTRO`, `METHOD`, `RESULT`, `DISC`, `CONCL`.
* **File mẫu:** Tham khảo trực tiếp [`app/modules/nlp/tests/sample_normalized_article.json`](file:///d:/FPTU-Semester5/SWP391/ScientificJournalPublicationTrendTrackingSystem/jsm-be/app/modules/nlp/tests/sample_normalized_article.json).

### Dành cho Member 4 (Dashboard & Style Checker):
* **Nhiệm vụ của Member 4:** Xây dựng giao diện hiển thị hồ sơ tạp chí (Dashboard) và công cụ đối soát bài viết của người dùng với chuẩn của tạp chí (Style Checker).
* **Cách lấy dữ liệu:** Member 4 gọi API `POST /api/v1/nlp/build-profile` hoặc đọc dữ liệu theo schema [`app/modules/nlp/schemas/style_profile.py`](file:///d:/FPTU-Semester5/SWP391/ScientificJournalPublicationTrendTrackingSystem/jsm-be/app/modules/nlp/schemas/style_profile.py).
* **Gợi ý hiển thị lên giao diện:**
  - Dùng `sentence_length_distribution` (`p10`, `p25`, `p50`, `p75`, `p90`) để vẽ **Biểu đồ hộp (Boxplot)** độ dài câu chuẩn.
  - Dùng `voice_and_person` (`passive_share`, `active_share`, `we_subject_share`) để vẽ **Biểu đồ tròn (Pie Chart)** thể hiện phong cách xưng hô của Journal.
  - Dùng `stance` (`hedge_rate_per_1k`, `booster_rate_per_1k`) để vẽ **Thanh đo mức độ tự tin / cẩn trọng**.
  - Dùng danh sách `exemplars` để hiển thị **Thẻ câu văn trích dẫn mẫu kèm nút bấm mở link DOI gốc** (`https://doi.org/{doi}`) cho người dùng tham khảo.
