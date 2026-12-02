# Tri Thức - Hệ thống hỏi đáp khóa học với Local GraphRAG

## Slide 1 - Tiêu đề

### Tri Thức

**Hệ thống hỏi đáp tài liệu khóa học dựa trên Local GraphRAG**

- Trích xuất tri thức từ tài liệu PDF/DOCX
- Kết hợp tìm kiếm ngữ nghĩa, tìm kiếm từ khóa và đồ thị tri thức
- Sinh câu trả lời tiếng Việt có dẫn chứng nguồn
- Chạy cục bộ, không phụ thuộc API suy luận bên ngoài

---

## Slide 2 - Bài toán và động lực

Tài liệu khóa học thường có khối lượng lớn, nhiều khái niệm liên quan và khó tra cứu bằng cách đọc thủ công.

### Các vấn đề cần giải quyết

- Tìm đúng đoạn thông tin liên quan đến câu hỏi
- Hiểu quan hệ giữa các khái niệm, nhân vật, sự kiện và chủ đề
- Trả lời ngắn gọn nhưng không làm sai ngữ cảnh
- Cung cấp bằng chứng để người dùng kiểm tra câu trả lời
- Có thể vận hành cục bộ nhằm bảo vệ dữ liệu tài liệu

### Ý tưởng chính

Thay vì chỉ tìm các đoạn văn giống câu hỏi, hệ thống xây dựng một lớp đồ thị tri thức trên các đoạn tài liệu và dùng đồ thị này để mở rộng, xếp hạng và kiểm chứng ngữ cảnh.

---

## Slide 3 - GraphRAG là gì?

### RAG truyền thống

`Question -> Retrieve text chunks -> LLM -> Answer`

RAG truyền thống thường dựa trên độ tương đồng giữa câu hỏi và các đoạn văn được nhúng thành vector.

### GraphRAG

`Question -> Retrieve chunks + entities + graph neighborhoods -> LLM -> Grounded answer`

GraphRAG bổ sung cấu trúc quan hệ:

- **Node:** thực thể, khái niệm hoặc nguồn dữ liệu
- **Edge:** quan hệ giữa các thực thể
- **Evidence:** đoạn tài liệu và trang PDF hỗ trợ thông tin
- **Community:** nhóm các thực thể có liên kết chặt chẽ

### Lợi ích

- Kết nối thông tin nằm ở nhiều đoạn khác nhau
- Hỗ trợ câu hỏi về quan hệ và chủ đề tổng quát
- Dễ hiển thị đường liên kết và nguồn bằng chứng
- Giảm nguy cơ trả lời dựa trên một đoạn văn bị tách rời ngữ cảnh

---

## Slide 4 - Kiến trúc tổng thể

```text
+-------------------+       +-----------------------+
| React + Vite      | <---> | FastAPI + Uvicorn     |
| Giao diện web     |       | API và pipeline       |
+-------------------+       +-----------+-----------+
                                        |
              +-------------------------+-------------------------+
              |                         |                         |
       +------v------+           +------v------+           +------v------+
       | Document    |           | Graph       |           | Retrieval   |
       | parsing     |           | extraction  |           | hybrid      |
       +------+------+           +------+------+           +------+------+
              |                         |                         |
       +------v------+           +------v------+           +------v------+
       | PyMuPDF /  |           | SQLite +    |           | BM25 +       |
       | DOCX / OCR |           | NetworkX    |           | embeddings   |
       +-------------+           +-------------+           +-------------+
                                        |
                               +--------v--------+
                               | Ollama / LLM    |
                               | local inference |
                               +-----------------+
```

### Thành phần chính

- **Frontend:** React, TypeScript, Vite, Cytoscape
- **Backend:** Python, FastAPI, Uvicorn
- **Lưu trữ:** SQLite, NumPy vector indexes
- **Đồ thị:** NetworkX, igraph, Leidenalg
- **Đọc tài liệu:** PyMuPDF, python-docx, OCR PyMuPDF
- **Mô hình:** Ollama cho suy luận cục bộ; Sentence Transformers cho embedding

---

## Slide 5 - Luồng nạp tài liệu

```text
Upload PDF/DOCX
      |
      v
Chọn phạm vi trang
      |
      v
Đọc văn bản hoặc OCR
      |
      v
Chuẩn hóa và chia thành chunks
      |
      v
Lưu chunk + trang + vị trí nguồn vào SQLite
      |
      v
Trích xuất entities và relationships
      |
      v
Sinh embeddings cho chunks/entities
      |
      v
Xây đồ thị và các community
```

### Đặc điểm kỹ thuật

- Mỗi chunk giữ liên kết tới tài liệu và số trang gốc.
- Pipeline có checkpoint theo trang để có thể tiếp tục sau lỗi.
- Phạm vi trang được giữ ổn định nhằm bảo toàn citation.
- OCR chỉ được dùng khi trang có nội dung hiển thị nhưng không đọc được văn bản.

---

## Slide 6 - Tiền xử lý và chia đoạn

### Mục tiêu

Biến tài liệu dài thành các đơn vị có kích thước phù hợp cho trích xuất, tìm kiếm và sinh câu trả lời.

### Các bước

1. Đọc thứ tự nội dung tự nhiên của trang.
2. Chuẩn hóa khoảng trắng và văn bản.
3. Phát hiện trang trống hoặc trang cần OCR.
4. Chia văn bản thành các chunk có giới hạn kích thước.
5. Gán metadata: `document_id`, `page`, `ordinal`, `text`.
6. Lưu checkpoint để resume khi pipeline bị gián đoạn.

### Vì sao chunk quan trọng?

- Chunk quá dài làm giảm độ chính xác khi truy hồi.
- Chunk quá ngắn làm mất ngữ cảnh.
- Citation phải chỉ đúng đoạn và trang để người dùng kiểm tra được nguồn.

---

## Slide 7 - Trích xuất đồ thị tri thức

### Mô hình dữ liệu

```text
Entity A ----relationship----> Entity B
    |                              |
    +-------- evidence ------------+
                  |
             Source chunk
```

### Entity

Các đối tượng có ý nghĩa trong tài liệu, ví dụ:

- Nhân vật hoặc tổ chức
- Sự kiện, khái niệm, học thuyết
- Địa danh, thời gian, tác phẩm

### Relationship

Quan hệ được trích xuất từ câu nguồn, chẳng hạn:

- `ảnh hưởng đến`
- `là một bộ phận của`
- `phản đối`
- `diễn ra tại`
- `liên quan đến`

### Cơ chế kiểm soát

- Entity và relationship được kiểm tra theo schema.
- Hai đầu mút của relationship phải tồn tại trong danh sách entity.
- Quan hệ không có bằng chứng nguồn sẽ bị loại bỏ.
- Hệ thống giới hạn số relationship để giảm nhiễu trích xuất.

---

## Slide 8 - Embedding và tìm kiếm lai

### Embedding

Mỗi chunk hoặc entity được ánh xạ thành vector trong không gian nhiều chiều:

```text
text -> embedding model -> vector
```

Các văn bản có ý nghĩa tương tự sẽ có khoảng cách vector nhỏ hơn.

### Tìm kiếm lai

Hệ thống kết hợp nhiều tín hiệu:

- **Lexical/BM25:** tìm từ khóa và cụm từ chính xác
- **Vector search:** tìm nội dung tương đồng về ngữ nghĩa
- **Entity search:** tìm theo các thực thể đã có trong đồ thị
- **Graph expansion:** mở rộng từ các node hạt giống sang lân cận
- **Attribute cues:** nhận diện các mẫu câu và thuộc tính quan trọng

### Vì sao cần hybrid retrieval?

- Vector tốt với diễn đạt khác nhau.
- BM25 tốt với tên riêng, thuật ngữ và từ khóa hiếm.
- Đồ thị tốt với câu hỏi về quan hệ và chuỗi liên kết.
- Kết hợp giúp giảm điểm mù của từng phương pháp riêng lẻ.

---

## Slide 9 - Luồng hỏi đáp

```text
Người dùng đặt câu hỏi
          |
          v
Phân loại câu hỏi / xác định facets
          |
          v
BM25 + vector + entity retrieval
          |
          v
Chọn các chunk có điểm cao
          |
          v
Mở rộng đồ thị theo BFS có giới hạn
          |
          v
Tạo context gồm excerpt + graph + metadata
          |
          v
LLM cục bộ sinh JSON answer
          |
          v
Kiểm tra citation và evidence
          |
          v
Trả lời + nguồn + subgraph + trang PDF
```

### Giới hạn truy hồi

- Số chunk được chọn có giới hạn.
- Đồ thị chỉ mở rộng trong độ sâu và số node/edge cho phép.
- Context được giới hạn kích thước để tránh vượt ngân sách token.

---

## Slide 10 - Sinh câu trả lời có căn cứ

### Nguyên tắc prompt

- Chỉ sử dụng các đoạn nguồn được cung cấp.
- Không tự tạo citation hoặc relationship.
- Mỗi đoạn trả lời phải có citation tương ứng.
- Nếu bằng chứng không đủ, phải nêu giới hạn và abstain.
- Trả về cấu trúc JSON để backend kiểm tra được.

### Kiểm tra sau khi sinh

1. Kiểm tra schema JSON.
2. Kiểm tra citation ID có nằm trong danh sách nguồn cho phép.
3. Kiểm tra citation được dùng thực sự trong câu trả lời.
4. Kiểm tra quote có tồn tại trong văn bản nguồn.
5. Gắn evidence graph và thông tin trang vào response.

### Kết quả trả về

- Câu trả lời tiếng Việt
- Danh sách citation
- Trích đoạn nguồn
- Số trang tài liệu
- Đồ thị bằng chứng liên quan
- Trạng thái `abstained` nếu chưa đủ căn cứ

---

## Slide 11 - Community detection và câu hỏi tổng quát

### Community là gì?

Community là một nhóm node có mật độ kết nối cao hơn với nhau so với phần còn lại của đồ thị.

### Kỹ thuật sử dụng

- Xây đồ thị từ entity và relationship.
- Dùng igraph/Leidenalg để phân cụm.
- Liên kết mỗi community với các chunk nguồn.
- Tạo extractive report từ các đoạn văn liên quan.

### Vai trò

Community hỗ trợ các câu hỏi có phạm vi rộng:

- Chủ đề lớn của tài liệu là gì?
- Những khái niệm nào thường xuất hiện cùng nhau?
- Một giai đoạn hoặc trường phái gồm những thành phần nào?

Trong hệ thống hiện tại, community report được tạo theo hướng trích xuất từ nguồn để giảm nguy cơ hallucination trên môi trường chạy cục bộ.

---

## Slide 12 - Nền tảng lý thuyết

### 1. Information Retrieval

Mục tiêu là xếp hạng các tài liệu hoặc chunk có khả năng liên quan nhất đến truy vấn.

### 2. Vector Space Model

Văn bản được biểu diễn trong không gian vector; độ tương đồng thường được đo bằng cosine similarity.

### 3. Knowledge Graph

Tri thức được biểu diễn bằng node và edge, cho phép truy vấn thông tin theo quan hệ thay vì chỉ theo chuỗi từ.

### 4. Graph Traversal

BFS mở rộng từ các node hạt giống qua các cạnh trong phạm vi độ sâu nhất định để lấy thêm ngữ cảnh.

### 5. Community Detection

Phân cụm đồ thị giúp tổng hợp các vùng chủ đề lớn và hỗ trợ truy vấn toàn cục.

### 6. Retrieval-Augmented Generation

LLM không trả lời chỉ từ tham số đã học mà được cung cấp context truy hồi từ nguồn cụ thể.

### 7. Grounded Generation

Mọi phát biểu quan trọng phải được liên kết với bằng chứng có thể kiểm tra.

---

## Slide 13 - Công nghệ và lý do lựa chọn

| Thành phần | Công nghệ | Vai trò |
|---|---|---|
| Giao diện | React + TypeScript + Vite | Xây UI tương tác và đóng gói frontend |
| Hiển thị đồ thị | Cytoscape | Vẽ node, edge và subgraph |
| API | FastAPI + Uvicorn | Cung cấp API bất đồng bộ và HTTP server |
| Lưu trữ | SQLite | Lưu chunks, entities, relations, jobs và evidence |
| Đồ thị | NetworkX, igraph | Mô hình hóa và phân tích graph |
| Community | Leidenalg | Phân cụm đồ thị |
| Tài liệu | PyMuPDF, python-docx | Đọc PDF/DOCX và hỗ trợ OCR |
| Embedding | Sentence Transformers | Mã hóa văn bản thành vector |
| LLM | Ollama | Suy luận cục bộ, không gửi dữ liệu ra ngoài |
| Kiểm thử | pytest, Playwright | Kiểm thử backend và giao diện |

---

## Slide 14 - Ưu điểm, giới hạn và rủi ro

### Ưu điểm

- Chạy cục bộ và phù hợp với tài liệu nhạy cảm.
- Kết hợp được nhiều phương pháp truy hồi.
- Có đồ thị để quan sát quan hệ giữa các khái niệm.
- Câu trả lời đi kèm nguồn và trang tài liệu.
- Pipeline có checkpoint và hỗ trợ tiếp tục sau lỗi.

### Giới hạn

- Chất lượng phụ thuộc vào chất lượng văn bản, embedding và mô hình LLM.
- Trích xuất sai entity/relationship có thể ảnh hưởng đến graph retrieval.
- Không thể xem citation là bằng chứng cho tính đúng đắn tuyệt đối.
- Chạy local có thể chậm khi xử lý tài liệu lớn.
- Hiện tại chưa hỗ trợ đầy đủ xóa/reindex tại chỗ hoặc lọc graph theo chương/loại.

### Rủi ro cần kiểm soát

- Hallucination của mô hình sinh.
- Citation không thực sự hỗ trợ phát biểu.
- OCR sai làm biến đổi nội dung nguồn.
- Context quá rộng gây nhiễu hoặc vượt giới hạn token.

---

## Slide 15 - Đánh giá hệ thống

### Các chỉ số nên theo dõi

- **Retrieval recall:** nguồn đúng có được truy hồi không?
- **Entity/relation precision:** thực thể và quan hệ có chính xác không?
- **Citation support:** câu trả lời có được nguồn hỗ trợ không?
- **Answer correctness:** nội dung có đúng với tài liệu không?
- **Abstention quality:** hệ thống có biết từ chối khi thiếu bằng chứng không?
- **Latency:** thời gian xử lý ingestion và hỏi đáp.

### Quy trình đánh giá

1. Xây bộ câu hỏi có nhãn và đáp án tham chiếu.
2. Đánh giá riêng retrieval trước khi đánh giá LLM.
3. Kiểm tra citation bằng cách đối chiếu quote với nguồn.
4. Đo kết quả theo từng loại câu hỏi: local, quan hệ và global.
5. Không công bố phần trăm độ chính xác nếu chưa có bộ đánh giá đủ đại diện.

---

## Slide 16 - Kết luận và hướng phát triển

### Kết luận

Tri Thức sử dụng GraphRAG để kết hợp:

- Văn bản nguồn
- Tìm kiếm từ khóa
- Tìm kiếm vector
- Đồ thị thực thể và quan hệ
- Community detection
- LLM chạy cục bộ
- Cơ chế kiểm chứng citation

Kiến trúc này phù hợp với bài toán hỏi đáp tài liệu khóa học vì vừa hỗ trợ truy vấn trực tiếp, vừa khám phá các mối quan hệ và chủ đề lớn.

### Hướng phát triển

- Cải thiện entity linking và khử trùng lặp thực thể.
- Bổ sung reranker cho hybrid retrieval.
- Hỗ trợ lọc theo chương, loại entity và khoảng thời gian.
- Cải thiện community summary có kiểm chứng.
- Bổ sung benchmark tự động cho recall, citation và abstention.
- Hỗ trợ nhiều tài liệu và liên kết chéo giữa các project.

---

## Phụ lục - Câu hỏi thuyết trình thường gặp

### Vì sao không chỉ dùng vector search?

Vector search tìm tốt các đoạn tương đồng về nghĩa nhưng không biểu diễn rõ quan hệ giữa nhiều thực thể. Đồ thị bổ sung cấu trúc liên kết và hỗ trợ mở rộng ngữ cảnh.

### Vì sao cần citation validation?

LLM có thể tạo câu trả lời nghe hợp lý nhưng không được nguồn hỗ trợ. Validation buộc citation phải trỏ đến nguồn hợp lệ và quote phải tồn tại trong đoạn văn.

### GraphRAG có loại bỏ hallucination hoàn toàn không?

Không. GraphRAG và citation validation làm giảm rủi ro, nhưng không bảo đảm tính đúng đắn tuyệt đối. Chất lượng cuối cùng vẫn phụ thuộc vào dữ liệu, truy hồi, trích xuất và mô hình sinh.

### Tại sao dùng Ollama?

Ollama cung cấp cách chạy mô hình ngôn ngữ cục bộ, phù hợp khi dữ liệu không nên rời khỏi máy và khi cần triển khai không phụ thuộc dịch vụ suy luận bên ngoài.

### Tại sao cần cả BM25 và embedding?

BM25 mạnh với từ khóa chính xác, tên riêng và thuật ngữ. Embedding mạnh với các cách diễn đạt tương đương về ngữ nghĩa. Hai phương pháp bổ sung cho nhau.

