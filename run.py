"""
File chạy nhanh cho dự án Backend.

Cách dùng:
    python run.py         -> Chạy server Dev (reload tự động)
    python run.py test    -> Chạy toàn bộ test
"""

import sys
import uvicorn

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        import pytest
        sys.exit(pytest.main(["tests/", "-v"]))
    else:
        print("\n[*] Starting Journal Submission API at http://localhost:8000 ...")
        print("[*] Swagger UI Docs at: http://localhost:8000/docs\n")
        uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
