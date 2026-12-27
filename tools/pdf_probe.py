import sys, importlib.util, os

print("python:", sys.version.replace("\n", " "))
mods = ["pypdf", "PyPDF2", "fitz", "pdfminer", "pdfplumber", "zlib"]
for m in mods:
    print(f"  {m}: {bool(importlib.util.find_spec(m))}")

p = r"C:\Users\90356\Downloads\00020-AIIDE.WeiC.pdf"
print("exists:", os.path.exists(p))
if os.path.exists(p):
    print("size:", os.path.getsize(p))
    with open(p, "rb") as f:
        head = f.read(400)
    print(head[:200])
