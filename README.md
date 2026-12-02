# Tri Thức - Ứng dụng GraphRAG cục bộ cho tài liệu tiếng Việt

Tri Thức là dự án cá nhân hỗ trợ học tập và tra cứu tài liệu tiếng Việt bằng GraphRAG. Ứng dụng kết hợp tìm kiếm từ khóa, vector và đồ thị tri thức để trả lời câu hỏi, kèm trích dẫn có thể đối chiếu với tài liệu gốc.

Backend, mô hình ngôn ngữ và embedding chạy trên máy cá nhân. Cần Internet khi cài thư viện, tải model và dữ liệu OCR lần đầu. Bộ dữ liệu đánh giá hiện tập trung vào giáo trình Tư tưởng Hồ Chí Minh.

## Mục lục

- [Chức năng](#chức-năng)
- [Công nghệ và kiến trúc](#công-nghệ-và-kiến-trúc)
- [Cấu trúc dự án](#cấu-trúc-dự-án)
- [Yêu cầu môi trường](#yêu-cầu-môi-trường)
- [Cài đặt](#cài-đặt)
- [Khởi chạy](#khởi-chạy)
- [Sử dụng](#sử-dụng)
- [Dữ liệu và bảo trì](#dữ-liệu-và-bảo-trì)
- [Đánh giá chất lượng](#đánh-giá-chất-lượng)
- [Kiểm thử và CI](#kiểm-thử-và-ci)
- [Quy trình Git](#quy-trình-git)
- [Xử lý sự cố](#xử-lý-sự-cố)
- [Giới hạn](#giới-hạn)
- [Tác giả và giấy phép](#tác-giả-và-giấy-phép)

## Chức năng

- Quản lý nhiều dự án với tài liệu, đồ thị, chỉ mục và lịch sử hội thoại riêng.
- Nhập PDF và DOCX, chọn phạm vi trang PDF, hỗ trợ OCR tiếng Việt và tiếng Anh khi đã tải dữ liệu ngôn ngữ.
- Trích xuất thực thể và quan hệ kèm bằng chứng nguồn, lưu tiến độ và tiếp tục tác vụ bị gián đoạn.
- Hỏi đáp **Local** bằng truy xuất kết hợp từ khóa, vector và mở rộng đồ thị BFS. Chế độ **Global** tổng hợp thông tin qua báo cáo cộng đồng.
- Hiển thị trích dẫn, đoạn văn nguồn, trang PDF và đồ thị liên quan đến bằng chứng.
- Tìm kiếm thực thể, mở rộng và xuất ảnh đồ thị tri thức.
- Đánh giá truy xuất, cấu trúc đồ thị và câu trả lời, lưu lịch sử chạy và biểu đồ so sánh.
- Xóa hoặc đặt lại tài liệu, xóa hội thoại và dự án, hợp nhất thực thể và xây dựng lại chỉ mục.

## Công nghệ và kiến trúc

| Thành phần | Công nghệ |
| --- | --- |
| Giao diện | React 19, TypeScript, Vite 6, Lucide |
| Đồ thị và đọc PDF | Cytoscape.js, PDF.js |
| API | Python, FastAPI, Pydantic, Uvicorn |
| Lưu trữ và tìm kiếm từ khóa | SQLite, FTS5 |
| Xử lý đồ thị | NetworkX, igraph, Leiden |
| Vector | NumPy, Sentence Transformers, `intfloat/multilingual-e5-small` |
| Mô hình sinh văn bản | Ollama, `qwen2.5:3b`, cửa sổ ngữ cảnh 8.192 token |
| Đọc tài liệu | PyMuPDF, python-docx, OCR qua PyMuPDF |
| Kiểm thử | pytest, Playwright |

Luồng xử lý tài liệu đi từ đọc văn bản và lưu vị trí nguồn, chia đoạn, trích xuất thực thể/quan hệ, đến tạo cộng đồng và chỉ mục vector. Khi hỏi đáp, backend truy xuất bằng chứng, gọi Ollama và trả về câu trả lời cùng các trích dẫn được kiểm tra.

Đây là triển khai GraphRAG riêng của dự án. Việc điều phối xử lý nằm trong `backend/`, với BFS giới hạn độ sâu và dữ liệu tách theo từng dự án.

## Cấu trúc dự án

```text
GrapRAG_Project/
├── .github/
│   ├── ISSUE_TEMPLATE/         # Mẫu báo lỗi và đề xuất tính năng
│   ├── workflows/ci.yml       # Backend, build frontend và E2E
│   └── pull_request_template.md
├── backend/
│   ├── main.py                # FastAPI, API và phục vụ frontend đã build
│   ├── documents.py           # Đọc tài liệu, OCR, kết xuất trang PDF
│   ├── pipeline.py            # Điều phối xử lý và hỏi đáp
│   ├── llm.py                 # Ollama, schema trích xuất và sinh câu trả lời
│   ├── store.py               # SQLite, dữ liệu và vòng đời dự án
│   ├── retrieval.py           # Truy xuất kết hợp và xếp hạng bằng chứng
│   ├── vectors.py             # Embedding và chỉ mục vector theo phiên bản
│   ├── graph.py               # Mở rộng đồ thị BFS
│   ├── communities.py         # Phân cụm và báo cáo cộng đồng
│   ├── entities.py            # Chuẩn hóa thực thể
│   ├── linking.py             # Liên kết bổ sung giữa các thực thể
│   ├── evidence.py            # Kiểm tra bằng chứng nguồn
│   └── evaluation.py          # Tính chỉ số và lưu kết quả đánh giá
├── frontend/
│   ├── src/                   # Chat, tài liệu, đồ thị, đánh giá và cài đặt
│   ├── tests/                 # Kiểm thử giao diện Playwright
│   └── package.json
├── evaluation/dataset.json    # Bộ câu hỏi và nhãn đánh giá mẫu
├── scripts/                   # Tải model/OCR, bảo trì và đánh giá
├── tests/                     # Kiểm thử backend
├── data/                      # Dữ liệu local sinh khi chạy, được ignore
├── tools/                     # Runtime portable tùy chọn, được ignore
├── .gitattributes
├── .gitignore
├── pyproject.toml             # Khai báo package Python và dependencies
├── start.ps1                  # Khởi chạy trên Windows
├── DESIGN.md                  # Ghi chú thiết kế ban đầu
├── IMPLEMENTATION_PLAN.md     # Kế hoạch triển khai ban đầu
├── GRAPH_RAG_PRESENTATION.md  # Nội dung thuyết trình
└── README.md
```

`GiaotrinhTTHCM_clean.pdf` là tài liệu mẫu hiện có trong repository. Các ghi chú thiết kế và kế hoạch phản ánh thời điểm chúng được viết. Hướng dẫn vận hành hiện tại nằm trong README này.

## Yêu cầu môi trường

- Windows và PowerShell để sử dụng trực tiếp `start.ps1` cùng cấu hình Playwright hiện tại.
- Python **3.11–3.13** theo `pyproject.toml`. CI sử dụng Python **3.12**.
- Node.js **22 trở lên** và npm. CI build frontend bằng Node.js **22**.
- Ollama với model **`qwen2.5:3b`**.
- Dung lượng lưu trữ cho model, tài liệu và chỉ mục. Mức sử dụng RAM và thời gian xử lý phụ thuộc tài liệu và phần cứng.

## Cài đặt

Các lệnh bên dưới chạy trong PowerShell tại thư mục gốc dự án.

### 1. Lấy mã nguồn

```powershell
git clone https://github.com/Trunghieu220504/GrapRAG_Project.git
cd GrapRAG_Project
```

Nếu đã có dự án trên máy, chuyển đến thư mục đó để thực hiện các bước tiếp theo.

### 2. Cài thư viện Python và frontend

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[test,embedding]"
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

### 3. Chuẩn bị Ollama

Cài Ollama cho Windows, sau đó mở terminal mới. [Tải Ollama](https://ollama.com/download/windows)

Đặt thư mục model cùng vị trí mà `start.ps1` sử dụng trước khi khởi động server Ollama.

```powershell
$env:OLLAMA_MODELS = Join-Path $PWD 'data\models\ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
ollama serve
```

Nếu cổng `11434` đã có server Ollama, hãy thoát Ollama đang chạy rồi mở lại bằng lệnh trên để áp dụng thư mục model. Trong terminal PowerShell khác, tại thư mục dự án, tải model qua server vừa chạy.

```powershell
ollama pull qwen2.5:3b
ollama list
```

Nếu đã có bản portable tại `tools/ollama/ollama.exe`, dùng đường dẫn này thay cho `ollama`. Script `start.ps1` tự khởi động bản portable khi server chưa hoạt động.

### 4. Tải embedding

```powershell
.\.venv\Scripts\python.exe scripts\setup_embeddings.py
```

Model `intfloat/multilingual-e5-small` được lưu trong cache `data/models/huggingface/`. Ứng dụng nạp embedding từ dữ liệu đã có trên máy.

### 5. Chuẩn bị OCR nếu cần

```powershell
.\.venv\Scripts\python.exe scripts\setup_ocr.py
```

Script tải dữ liệu ngôn ngữ `vie` và `eng` vào `data/models/tessdata/`. PyMuPDF sử dụng OCR tích hợp với các tệp này. Với tài liệu `.doc` đời cũ, cần LibreOffice có lệnh `soffice` trong PATH, hoặc chuyển trước sang DOCX/PDF.

## Khởi chạy

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Mở địa chỉ được in trong terminal, thường là `http://127.0.0.1:8000`. Script chọn cổng tiếp theo nếu cổng đang bận. Giữ terminal chạy trong thời gian sử dụng và nhấn `Ctrl+C` để dừng.

Có thể chỉ định cổng khởi đầu.

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Port 8080
```

Frontend đã build được FastAPI phục vụ cùng API. Sau khi thay đổi frontend, chạy lại `npm.cmd --prefix frontend run build`. Có thể xem tài liệu API tại `/docs` trên cùng địa chỉ ứng dụng.

## Sử dụng

1. Tạo hoặc chọn dự án trong giao diện.
2. Mở **Tài liệu** và tải lên PDF hoặc DOCX.
3. Chọn một phạm vi trang nhỏ có nội dung thực tế để thử trước. Bật OCR nếu trang là ảnh quét.
4. Bật **Vector** và **Communities** khi đã chuẩn bị model, rồi bắt đầu xử lý. Khi tác vụ thất bại hoặc bị gián đoạn, dùng chức năng tiếp tục để tận dụng phần đã hoàn thành.
5. Kiểm tra thực thể, quan hệ và bằng chứng trong **Đồ thị tri thức**.
6. Đặt câu hỏi ở chế độ **Local**, mở trích dẫn để đối chiếu đoạn văn, trang PDF và đồ thị nguồn.
7. Sử dụng **Global** sau khi có báo cáo cộng đồng để tổng hợp nội dung trên phạm vi rộng hơn.

Phạm vi trang được cố định sau khi tài liệu đã được đọc để giữ ổn định tham chiếu nguồn. Tạo dự án mới khi cần thử phạm vi hoặc phiên bản tài liệu khác. Chế độ Global có thể mất nhiều thời gian do phải tổng hợp qua nhiều báo cáo.

## Dữ liệu và bảo trì

```text
data/
├── models/
│   ├── huggingface/           # Cache model embedding
│   ├── ollama/                # Model Ollama khi server dùng cấu hình trên
│   └── tessdata/              # Dữ liệu OCR vie/eng
└── projects/<project-id>/
    ├── project.sqlite         # Tài liệu, đồ thị, bằng chứng, tác vụ, hội thoại
    ├── documents/             # Tài liệu đã nhập
    ├── vectors/<generation>/  # Vector, ánh xạ ID và manifest
    └── evaluations/           # Kết quả các lần đánh giá
```

- Xóa tài liệu sẽ xóa tệp và dữ liệu dẫn xuất liên quan. Đặt lại tài liệu giữ tệp để xử lý lại.
- Thay đổi đoạn văn, thực thể hoặc quan hệ sẽ đánh dấu chỉ mục vector và cộng đồng là cũ. Chọn **Cập nhật chỉ mục** để xây dựng lại từ dữ liệu hiện có.
- **Bảo trì đồ thị** hợp nhất thực thể, bổ sung liên kết cùng xuất hiện trong câu và cập nhật chỉ mục. Quan hệ suy ra `RELATES_TO` được hiển thị bằng nét đứt.
- Mỗi lần xây dựng vector hoàn tất sẽ dọn các thế hệ cũ, giữ thế hệ đang hoạt động.
- Lịch sử hội thoại và dữ liệu được tách theo dự án. Model cục bộ có thể được dùng chung.

Có thể bảo trì bằng CLI khi dự án đang rảnh. Thay `ma-du-an` bằng ID thực tế.

```powershell
.\.venv\Scripts\python.exe scripts\cleanup_graph.py ma-du-an --dry-run
.\.venv\Scripts\python.exe scripts\cleanup_graph.py ma-du-an --rebuild
.\.venv\Scripts\python.exe scripts\rebuild_indexes.py ma-du-an
```

Các lệnh xây dựng vector yêu cầu package embedding và model đã tải. Dữ liệu local nằm trong `.gitignore`.

## Đánh giá chất lượng

`evaluation/dataset.json` có **34 câu hỏi**, trong đó **4 câu ngoài phạm vi** để kiểm tra khả năng từ chối trả lời. Nhãn mẫu gồm đoạn bằng chứng, thực thể, liên kết và từ khóa câu trả lời.

```powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -X utf8 scripts\evaluate.py ma-du-an --label "baseline"
```

Thêm `--answers` để đánh giá cả câu trả lời được sinh. Bước này cần Ollama và model sẵn sàng.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\evaluate.py ma-du-an --label "kiem-tra-cau-tra-loi" --answers
```

Kết quả được lưu tại `data/projects/<project-id>/evaluations/` và hiển thị trong tab **Đánh giá**, gồm hit@k, MRR theo nguồn truy xuất, độ liên thông, recall liên kết, bằng chứng và so sánh giữa các lần chạy. Câu hỏi có bằng chứng chưa xuất hiện trong phần tài liệu đã nhập được loại khỏi phép đo truy xuất tương ứng.

Trọng số truy xuất hiện đã được tinh chỉnh trên chính bộ câu hỏi mẫu này. Kết quả trên bộ mẫu phản ánh đánh giá trong tập đã dùng để tinh chỉnh. Cần bộ dữ liệu độc lập khi báo cáo khả năng tổng quát hóa.

## Kiểm thử và CI

Kiểm thử backend và build frontend tại thư mục gốc.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run build
```

Kiểm thử giao diện trên desktop và mobile bằng Chromium.

```powershell
Push-Location frontend
npx.cmd playwright install chromium
Pop-Location
npm.cmd --prefix frontend run test:e2e
```

Cấu hình Playwright dùng dữ liệu kiểm thử riêng trong `test-results/browser-projects/`, tính từ thư mục gốc dự án. Hãy build frontend trước khi chạy E2E và bảo đảm cổng `8011` đang rảnh.

GitHub Actions trong `.github/workflows/ci.yml` chạy khi push lên `main`, `develop`, khi có pull request hoặc khi chạy thủ công. Workflow có ba job độc lập.

- **Backend** chạy pytest trên Windows với Python 3.12.
- **Frontend** kiểm tra TypeScript và build trên Ubuntu với Node.js 22, cài dependency từ lockfile bằng `npm ci`.
- **E2E** build ứng dụng và chạy Playwright trên Windows cho desktop và mobile. Khi thất bại, workflow lưu kết quả kiểm thử để tải về.

CI dùng model giả lập trong kiểm thử backend. Bài kiểm tra OCR thực tế được bỏ qua khi runner chưa có dữ liệu ngôn ngữ. Các job có giới hạn thời gian và quyền đọc mã nguồn. Lần chạy cũ trên cùng nhánh được hủy khi có thay đổi mới.

## Quy trình Git

Repository chính nằm tại [Trunghieu220504/GrapRAG_Project](https://github.com/Trunghieu220504/GrapRAG_Project).

- `main` lưu phiên bản ổn định đã qua kiểm tra. `develop` tích hợp công việc đang phát triển.
- Tạo nhánh ngắn hạn `feat/<ten-tinh-nang>`, `fix/<ten-loi>` hoặc `docs/<noi-dung>` từ `develop` cho từng phần việc.
- Viết commit tiếng Việt mô tả rõ thay đổi, ví dụ `feat: thêm truy xuất bằng đồ thị`, `fix: giữ tiến độ khi đọc PDF thất bại` hoặc `docs: cập nhật hướng dẫn cài đặt`.
- Push nhánh công việc, mở pull request vào `develop` và kiểm tra diff cùng kết quả CI trước khi merge. Dùng pull request từ `develop` vào `main` khi hoàn tất một phiên bản.
- Mẫu issue và pull request nằm trong `.github/`. Tác giả commit dùng danh tính GitHub của người thực hiện thay đổi.

```powershell
git switch develop
git pull --ff-only origin develop
git switch -c feat/ten-tinh-nang
git status
git diff
git add duong-dan-tep-da-sua
git commit -m "feat: mô tả chức năng đã hoàn thành"
git push -u origin feat/ten-tinh-nang
```

`.gitignore` loại trừ dữ liệu chạy, model, môi trường ảo, dependencies, log và tệp cấu hình bí mật. `.gitattributes` thống nhất xử lý tệp văn bản và nhị phân giữa các máy.

## Xử lý sự cố

| Hiện tượng | Cách kiểm tra |
| --- | --- |
| Thiếu `.venv` | Tạo môi trường ảo và cài package tại thư mục gốc theo hướng dẫn cài đặt. |
| Thiếu frontend đã build | Chạy `npm.cmd --prefix frontend ci`, sau đó `npm.cmd --prefix frontend run build`. |
| Ollama offline | Kiểm tra server tại `127.0.0.1:11434` và chạy `ollama serve` nếu chưa hoạt động. |
| Không tìm thấy `qwen2.5:3b` | Chạy `ollama list`, kiểm tra thư mục model của server và tải bằng `ollama pull qwen2.5:3b`. |
| Chưa có embedding local | Cài extra `embedding` rồi chạy `scripts/setup_embeddings.py` khi có Internet. |
| Trang quét chưa đọc được | Tải dữ liệu OCR, bật OCR và tiếp tục tác vụ. Trang trắng và trang có ít chữ có thông báo riêng. |
| Chỉ mục cũ sau khi sửa đồ thị | Chọn **Cập nhật chỉ mục** hoặc chạy `scripts/rebuild_indexes.py`. |
| Câu trả lời thiếu bằng chứng | Kiểm tra phạm vi trang đã nhập, kết quả trích xuất và trích dẫn trước khi đánh giá câu trả lời. |

Tiến độ đọc PDF được checkpoint vào SQLite. Khi tiếp tục, ứng dụng bỏ qua các trang đã hoàn thành. Có thể bật OCR sau lỗi đọc mà vẫn giữ phạm vi nguồn.

## Giới hạn

- Ứng dụng phục vụ người dùng cục bộ qua loopback. Dữ liệu trên đĩa chưa được mã hóa và dịch vụ chưa có đăng nhập đa người dùng.
- Chất lượng phụ thuộc tài liệu đầu vào, OCR, model, phạm vi đã nhập và chất lượng trích xuất. Khi thiếu bằng chứng, hệ thống có thể từ chối trả lời.
- Việc kiểm tra trích dẫn và câu trích nguyên văn chỉ xác minh được một phần tính đúng đắn. Cần đối chiếu ý nghĩa với tài liệu gốc.
- Liên kết đồng xuất hiện là quan hệ suy ra yếu hơn quan hệ có kiểu được trích xuất. Đồ thị nguồn có thể chứa các sự kiện khác trong cùng đoạn văn.
- Dự án chưa công bố một tỷ lệ chính xác tổng quát. Các chỉ số cần đi kèm bộ dữ liệu và điều kiện đánh giá.
- Dữ liệu đã đọc bằng phiên bản parser cũ được giữ để ổn định tham chiếu. Dùng dự án mới nếu cần lập chỉ mục lại với thứ tự đọc PDF hiện tại.

## Tác giả và giấy phép

Dự án cá nhân của **Trung Hiếu**. [GitHub tác giả](https://github.com/Trunghieu220504)

Repository hiện chưa có tệp `LICENSE`. Giấy phép cho mã nguồn cần được tác giả lựa chọn. Giáo trình và tài liệu bên thứ ba chịu điều kiện sử dụng của chủ sở hữu tương ứng.
