"""A made-up receipt as a one-page PDF, to try the whole path without anyone's real data."""

from pathlib import Path

RECEIPT = """\
        GREEN BASKET STORES
        Sector 9, Sample Nagar

Bill no: 1042        Date: 05-12-2026

Item                Qty    Rate   Amount
Toned milk 500 ml     2   28.00    56.00
Onion 1 kg          1.5   40.00    60.00
Brown bread 400 g     1   50.00    50.00
Paneer 200 g          2   89.50   179.00

Item total                        345.00
Discount                          -15.50
Round off                          +0.50
TOTAL                         Rs. 330.00

Prices include GST: CGST 4.26  SGST 4.26
        Thank you, visit again"""


def write_sample(path: Path) -> Path:
    """Write the receipt as a small, valid PDF using only the standard library."""
    escaped = [
        line.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        for line in RECEIPT.splitlines()
    ]
    text = "BT /F1 11 Tf 14 TL 40 380 Td " + " ".join(f"({line}) '" for line in escaped) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 360 420] /Contents 5 0 R"
        " /Resources << /Font << /F1 4 0 R >> >> >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
    ]
    pdf, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    trailer = f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{len(pdf)}\n%%EOF\n"
    pdf += f"xref\n0 {size}\n0000000000 65535 f \n{table}{trailer}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pdf.encode("ascii"))
    return path
