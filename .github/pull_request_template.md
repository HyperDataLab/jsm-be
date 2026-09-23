## 📝 Description
<!-- Mô tả tóm tắt nội dung thay đổi hoặc tính năng mới -->

## 🎯 Module bị ảnh hưởng
- [ ] `auth`
- [ ] `users`
- [ ] `journals`
- [ ] `publications`
- [ ] `submissions`
- [ ] `reviews`
- [ ] `notifications`
- [ ] `files`
- [ ] `core` / `common` / `infrastructure`

## 📋 Checklist tuân thủ Kiến trúc (Modular Architecture)
- [ ] Đã tách rõ ràng các tầng: `Router` ➔ `Service` ➔ `Repository` ➔ `Models/Schemas`.
- [ ] Khóa chính của ORM Model dùng UUID v4.
- [ ] Đã đăng ký router vào `app/api/router.py`.
- [ ] Đã thêm migration Alembic nếu có thay đổi Model (`alembic revision --autogenerate`).
- [ ] Đã viết Unit/Integration test tương ứng trong `tests/`.
- [ ] Toàn bộ tests chạy pass và linter không báo lỗi (`pytest tests/`, `ruff check app/ tests/`).
