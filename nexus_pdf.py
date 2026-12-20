"""Optional fixed local text-PDF extraction worker; no OCR, file access or network."""
import io
import json
import sys
import textwrap
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(384*1024*1024,384*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU,(8,8))
except (ImportError,OSError,ValueError):pass
try:
    from pypdf import PdfReader
    raw=sys.stdin.buffer.read(500001)
    if len(raw)>500000:raise ValueError("too large")
    reader=PdfReader(io.BytesIO(raw),strict=True)
    if reader.is_encrypted or not 1<=len(reader.pages)<=12:raise ValueError("unsupported PDF")
    lines=[];total=0
    for i,page in enumerate(reader.pages,1):
        text=page.extract_text() or ""
        if text.strip():
            lines.append(f"# Page {i}")
            for line in text.splitlines():
                lines.extend(textwrap.wrap(line,width=780,replace_whitespace=False,drop_whitespace=False) or [""])
            total+=len(text)
            if total>11500:raise ValueError("too much extracted text")
    if not lines:raise ValueError("no text")
    print(json.dumps({"text":"\n".join(lines)},ensure_ascii=True))
except Exception:
    sys.exit(1)
