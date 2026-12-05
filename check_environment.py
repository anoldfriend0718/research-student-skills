"""Read-only checks: no downloads, browser launches, or credential inspection."""
import importlib.util
import shutil
import subprocess
import sys


def main() -> int:
    print("Python:", sys.version.split()[0], "(3.11+ recommended)")
    print("Node.js:", shutil.which("node") or "MISSING: browser downloads need Node.js 22+")
    if shutil.which("node"):
        subprocess.run([shutil.which("node"), "--version"], check=True)
    pandoc = shutil.which("pandoc")
    if not pandoc and importlib.util.find_spec("pypandoc"):
        import pypandoc
        try:
            pandoc = pypandoc.get_pandoc_path()
        except OSError:
            pass
    print("Pandoc:", pandoc or "MISSING: install Pandoc or pypandoc_binary")
    runtime_modules = {
        "PIL": "image cleanup and report figures",
        "markitdown": "optional text conversion",
        "pypdf": "PDF checks and EndNote evidence indexing",
        "pdfplumber": "PDF extraction",
        "yaml": "downloader settings",
        "jsonschema": "settings validation",
        "selenium": "Firefox live session",
        "websocket": "publisher DevTools",
        "docx": "report conversion and EndNote audit",
        "lxml": "report conversion and MathType preparation",
        "pymupdf": "report/PDF audit and page rendering",
        "openpyxl": "EndNote audit workbooks",
    }
    if sys.platform == "win32":
        runtime_modules["win32com"] = "optional Windows MathType automation"
    for module, purpose in runtime_modules.items():
        status = "available" if importlib.util.find_spec(module) else "not installed"
        print(f"{module}: {status} ({purpose})")
    print("For native document workflows, verify Word, MathType and EndNote in the target environment.")
    print("Browser login and institutional entitlement must be checked in the user's browser.")
    print("No browser settings or user credentials were read or changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
