# Shop QA — Tổng quan dự án

Shop QA là hệ thống **agentic RAG** hỏi đáp về sản phẩm và shop thương mại điện tử. Người dùng dán link sản phẩm hoặc shop → hệ thống thu thập dữ liệu (thông tin sản phẩm, giá, đánh giá) → xây knowledge base (SQL + vector) → người dùng xem báo cáo tổng quan và hỏi đáp với agent, câu trả lời có trích dẫn nguồn.

LLM do người dùng tự cấu hình: bất kỳ endpoint nào tương thích OpenAI `/v1` (`base_url` + `api_key` + model). Hệ thống không gắn với nhà cung cấp LLM nào.

## Kiến trúc

```
trình duyệt ──> nginx ──┬──> Next.js (web)
                        └──> FastAPI (api) ──> Postgres + pgvector
                     (/api, SSE)  │                 ▲
                                  └─ Arq queue ─> worker (crawl, ingest, phân tích, xu hướng)
                                      (Redis)        │
                                                     └─> sàn TMĐT / TikTok / LLM
```

| Thành phần | Công nghệ |
|---|---|
| Backend API | Python, FastAPI, SQLAlchemy async, Alembic, Pydantic |
| Hàng đợi job | Arq trên Redis; tiến độ stream qua SSE |
| Lưu trữ | Postgres + pgvector (sản phẩm, shop, review, chunk + embedding, phiên chat) |
| Embedding | `bge-m3` chạy local (không tốn phí, không gửi dữ liệu ra ngoài) |
| Frontend | Next.js 15, React 19, TypeScript strict, Tailwind v4, shadcn/ui (Base UI), TanStack Query, next-intl (vi/en) |
| Đóng gói | Docker Compose: `nginx`, `web`, `api`, `worker`, `db`, `redis` |
| Reverse proxy | nginx: hai host (host chính cho web + API và ẩn admin; host admin riêng qua `ADMIN_HOST`), tắt buffer cho SSE, ghi đè `X-Forwarded-For`, giới hạn tần suất đăng nhập admin |

Thiết kế dùng **Singleton** cho các tài nguyên dùng chung (Database, Redis, SecretBox, registry client LLM, registry adapter).

## Luồng chính

1. **Dán link** — `POST /api/ingest`. URL được phân loại theo sàn, chuẩn hoá. Nếu cùng URL đã thu thập thành công trong **48 giờ** thì dùng lại dữ liệu (cache bắt buộc); quá 48 giờ thì thu thập mới.
2. **Thu thập + ingest** (job nền) — lấy sản phẩm, shop, review → chuẩn hoá → upsert DB → chia chunk → embed → suy cảm xúc theo số sao. Tiến độ theo từng bước qua `GET /api/jobs/{id}/events` (SSE).
3. **Báo cáo** — `GET /api/sources/{id}/report`: tổng quan bằng SQL aggregate (không gọi LLM): giá, lượt bán, điểm đánh giá, phân bố sao, xếp hạng sản phẩm, khía cạnh nổi bật, cảnh báo dữ liệu. Xuất CSV sản phẩm/review.
4. **Phân tích bằng LLM** (tuỳ chọn) — `POST /api/sources/{id}/analyze`: phân tích cảm xúc và khía cạnh từng review bằng LLM của người dùng, tách khỏi việc thu thập.
5. **Hỏi đáp** — `POST /api/chat` (SSE). Agent dùng các tool trong phạm vi source: tra sản phẩm, truy vấn có điều kiện, tìm kiếm ngữ nghĩa mô tả và review, tóm tắt review; khi tìm đặc điểm sản phẩm, `search_product_docs` trả kèm các review liên quan đến đúng đặc điểm đó. Mọi số liệu lấy từ DB; câu trả lời trích dẫn `[P1]` (sản phẩm), `[R3]` (review), `[D2]` (tài liệu).

**Tìm kiếm hybrid & reranker tuỳ chọn**: `POST /api/search` và các tool tìm kiếm kết hợp full-text (bỏ từ đệm tiếng Việt/Anh trước khi bỏ dấu, ghép cụm 2 từ liền kề OR với từng từ đơn) và pgvector cosine (ngưỡng mặc định `0.45` qua `SEARCH_MIN_COSINE_SIMILARITY`), hợp nhất bằng RRF. Có thể bật reranker CPU (`RERANK_BACKEND=local`, mặc định tắt `none`), gợi ý `BAAI/bge-reranker-v2-m3` hoặc `Alibaba-NLP/gte-multilingual-reranker-base` (kèm `RERANK_TRUST_REMOTE_CODE=true`), chỉ rerank top `RERANK_TOP_N` (mặc định 12) ứng viên sau RRF, mỗi cặp cắt ở `RERANK_MAX_LENGTH=512` token. Trên CPU reranker thêm vài giây mỗi lượt tìm và ~2 GB RAM, trong khi chất lượng gần như RRF với dữ liệu hiện tại, nên chỉ nên bật khi có GPU hoặc máy mạnh.

## Sàn thương mại điện tử

| Sàn | Trạng thái | Cách lấy dữ liệu |
|---|---|---|
| Tiki | Hỗ trợ | Crawl trực tiếp API công khai, có giới hạn tốc độ |
| Shopee | Hỗ trợ | Qua Apify với token do người dùng tự cấu hình; có trần chi phí mỗi link |
| Lazada, Amazon, eBay, TikTok Shop | Nhận diện, chưa hỗ trợ | Báo lý do rõ ràng |

Lõi không phụ thuộc sàn: mỗi sàn là một plugin trong `backend/app/platforms/plugins/` (nhận diện URL, cách lấy dữ liệu, ánh xạ dữ liệu), được `PlatformRegistry` tự phát hiện; thêm sàn không phải sửa lõi. Frontend lấy danh sách sàn từ `GET /api/platforms`.

**Lấy review Shopee tiết kiệm chi phí** (Apify tính tiền theo từng review trả về):

- Nhóm chê (1–3★, có bình luận, 12 tháng gần nhất, tối đa 150) chạy trước với 80% ngân sách còn lại.
- Nhóm khen (4–5★, có bình luận và ảnh/video, tối đa 30) nhận phần ngân sách còn lại.
- Tổng chi mỗi link không vượt trần của profile (mặc định $0.50). Lần làm mới chỉ lấy review mới hơn review đã lưu.
- Mẫu review là mẫu phân tầng, nên báo cáo và agent không suy ra điểm sản phẩm từ mẫu. Điểm và số lượt đánh giá hiển thị là số Shopee công bố.

## Hãng đang hot trên TikTok

Trang **Xu hướng**: nhập keyword (vd "kem chống nắng") để biết 3 hãng (hoặc sản phẩm) được xem nhiều và khen nhiều nhất trên TikTok trong 30 ngày qua. Đây là mức độ được bàn tán, không phải doanh số.

- Dữ liệu lấy qua ScrapeCreators với API key do người dùng tự cấu hình: 3 trang tìm video theo keyword + 1 trang bình luận của **10 video** tương tác cao nhất (khoảng **13 credit**, có trần credit mỗi lần tìm, kết quả cùng keyword được dùng lại trong 24 giờ).
- LLM rút tên hãng, mẫu sản phẩm và cảm xúc từ caption, hashtag và bình luận, chỉ tính video/bình luận đúng loại sản phẩm của từ khoá. Tên mẫu được gộp về hãng chuẩn; chỉ tách thành sản phẩm cụ thể (`kind=product`) khi không xác định được hãng. Lô LLM lỗi (không phải hết hạn mức) được chia đôi chạy lại qua hàng đợi; nếu hết hạn mức LLM dùng chung giữa chừng thì dừng trích xuất ngay và báo cho người dùng.
- Điểm = (30% độ phủ lượt xem theo thang log + 70% số bình luận nhắc tới theo thang log) × hệ số khen từ **bình luận người xem** (0,5 đến 1,5; chưa có bình luận thì ×1; lượt xem giảm một nửa sau mỗi 30 ngày, video quảng cáo tính 50%, hãng chỉ được nhắc/so sánh tính 30% trọng số khi chia điểm trong video). Xếp hạng thuần theo điểm (top 3 + tối đa 12 ứng viên tiếp theo cùng thang).
- Mỗi hãng có số bình luận nhắc tới, các mẫu nổi bật, tỷ lệ khen/trung lập/chê từ bình luận, nhãn "Nhiều quảng cáo" và video dẫn chứng. Không lưu video, bình luận thô hay tên người bình luận.

## Trang admin và cấu hình dùng chung

- Trang admin mở ở host riêng `http://admin.localhost` (deploy: đặt `ADMIN_HOST=admin.<domain>` kèm bản ghi DNS; host chính không mở trang admin và chặn `/api/admin/*`), đăng nhập bằng `ADMIN_PASSWORD` ≥ 12 ký tự trong `.env`. Tại đây cấu hình key dùng chung cho **LLM**, **Apify** (Shopee) và **ScrapeCreators** (TikTok); mỗi mục có công tắc "Cho người dùng dùng" và hạn mức/ngày tính chung cho mọi người dùng (LLM: số lượt gọi; Apify: USD; ScrapeCreators: credit).
- Hạn mức chat khi dùng key LLM dùng chung của admin: tối đa **3 lượt/ngày/người dùng** và **10 lượt/ngày/IP** (1 câu hỏi = 1 lượt; lỗi không trả được câu trả lời sẽ hoàn lượt). Chat bằng key tự nhập của người dùng không giới hạn.
- Ở trang cài đặt, người dùng chọn "Dùng cấu hình của admin" (khi admin bật) hoặc "Tự cấu hình" cho từng loại. Hết hạn mức hoặc admin tắt thì app báo và dẫn sang tự cấu hình.
- Người dùng được tách theo trình duyệt bằng cookie ẩn danh có chữ ký: profile, key, chat và lịch sử của ai người nấy thấy. Dữ liệu đã crawl và kết quả xu hướng cùng keyword dùng chung làm cache.

## Bảo mật và dữ liệu

- API key LLM và token nhà cung cấp dữ liệu (Apify, ScrapeCreators), kể cả key của admin, được mã hoá (Fernet) trong DB và luôn trả về dạng che; không đọc key từ biến môi trường.
- Phiên admin là cookie `HttpOnly`, `SameSite=Strict`, hết hạn sau 12 giờ và mất hiệu lực khi đổi mật khẩu; khoá IP sau 5 lần sai trong 15 phút, nginx giới hạn thêm tần suất đăng nhập.
- Mọi request ra ngoài đi qua kiểm tra URL chống SSRF (chặn IP nội bộ, kiểm tra lại sau redirect, ghim DNS).
- Nội dung thu thập được coi là dữ liệu không tin cậy (chống prompt injection trong review/mô tả).
- CSV chống formula injection; mặc định không xuất tên người đánh giá.

## Giao diện

- Trang chủ: dán link, mục "Gần đây" (chỉ source còn trong hạn 48 giờ).
- Trang source: báo cáo tổng quan, bảng sản phẩm, khía cạnh, cảnh báo, tải CSV, chat với agent.
- Lịch sử: mọi source đã thu thập.
- Xu hướng: tìm hãng đang hot trên TikTok theo keyword, kèm lịch sử tìm kiếm.
- Cài đặt: quản lý LLM profile (kiểm tra khả năng của model: tool calling, JSON mode…) và nguồn dữ liệu (token Apify với trần chi phí mỗi link; API key ScrapeCreators với trần credit mỗi lần tìm).
- Song ngữ Việt/Anh, hỗ trợ dark mode, đạt WCAG AA.

## API chính

| Method | Path | Mục đích |
|---|---|---|
| POST | `/api/ingest` | Dán link, tạo job thu thập (hoặc trả cache) |
| GET | `/api/jobs/{id}`, `/api/jobs/{id}/events` | Trạng thái và tiến độ job (SSE) |
| GET | `/api/sources`, `/api/sources/{id}` | Danh sách / chi tiết source |
| GET | `/api/sources/{id}/report` | Báo cáo tổng quan |
| GET | `/api/sources/{id}/export/{products,reviews}.csv` | Xuất CSV |
| POST | `/api/sources/{id}/analyze` | Phân tích review bằng LLM |
| POST | `/api/chat`; GET/DELETE `/api/chat/sessions…` | Hỏi đáp và phiên chat |
| POST | `/api/search` | Tìm kiếm hybrid trong source |
| CRUD | `/api/llm/profiles…`, POST `/api/llm/models` | Quản lý LLM profile |
| CRUD | `/api/data-providers/profiles…` (+ verify) | Quản lý nhà cung cấp dữ liệu (Apify, ScrapeCreators) |
| POST/GET | `/api/trends/searches`, `/api/trends/searches/{id}` | Tìm hãng đang hot trên TikTok (hoặc trả cache 24 giờ), lịch sử và kết quả |
| GET | `/api/platforms` | Danh sách sàn và mẫu URL |
| GET | `/api/system-options` | Cấu hình dùng chung của admin đang bật và hạn mức còn lại (không lộ key) |
| POST/GET/PUT/PATCH/DELETE | `/api/admin/…` | Đăng nhập admin, cấu hình key dùng chung, công tắc và hạn mức |

Tài liệu đầy đủ: Swagger tại `/docs` khi chạy API, schema tại `backend/openapi.json`.

## Kiểm thử

- Backend: pytest (unit, integration trên Postgres/Redis riêng, `live` mặc định bỏ qua), ruff.
- Frontend: Vitest (unit), Playwright (e2e với API giả lập, axe kiểm accessibility), typecheck, ESLint, kiểm tra đủ khoá i18n.
- Bộ test (`backend/tests/`, `frontend/tests/`) chỉ giữ trên máy phát triển, không đưa lên repo.

Hướng dẫn chạy: xem [README](../README.md).
