"""Generate a QR code for the repo as an SVG group scaled to a box."""
import qrcode


def qr_svg(data, x, y, size, dark, light=None):
    qr = qrcode.QRCode(border=1, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    cell = size / n
    out = []
    if light:
        out.append(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="8" fill="{light}"/>')
    for r, row in enumerate(matrix):
        for c, on in enumerate(row):
            if on:
                out.append(f'<rect x="{x + c * cell:.2f}" y="{y + r * cell:.2f}" '
                           f'width="{cell:.2f}" height="{cell:.2f}" fill="{dark}"/>')
    return "".join(out)
