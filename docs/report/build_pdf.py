"""report.html → ../기획_및_고찰보고서.pdf. 실행: python docs/report/build_pdf.py

설치된 Chrome 또는 Edge의 headless 인쇄를 사용하므로 추가 패키지가 필요 없습니다.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "report.html"
TARGET = HERE.parent / "기획_및_고찰보고서.pdf"
BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "msedge",
]


def find_browser():
    for candidate in BROWSERS:
        if Path(candidate).is_file() or shutil.which(candidate):
            return candidate
    sys.exit("Chrome 또는 Edge를 찾을 수 없습니다.")


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        subprocess.run([find_browser(), "--headless=new", "--disable-gpu", f"--user-data-dir={profile}",
                        "--no-pdf-header-footer", f"--print-to-pdf={TARGET}", SOURCE.as_uri()],
                       check=True, capture_output=True, timeout=120)
    print(f"{TARGET} 생성 완료")


if __name__ == "__main__":
    main()
