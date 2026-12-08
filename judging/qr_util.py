"""Pure-Python ISO/IEC 18004 QR Code SVG generator (Byte mode, Versions 1-6, ECC-L).

Generates genuine, scannable QR codes with Reed-Solomon error correction,
mask optimization, and clean SVG output without external dependencies.
"""

from __future__ import annotations

import html
from typing import List, Tuple

# Galois Field GF(256) tables with primitive polynomial 0x11D (285)
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(deg: int) -> List[int]:
    poly = [1]
    for i in range(deg):
        next_poly = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coef in enumerate(poly):
            next_poly[j] ^= coef
            next_poly[j + 1] ^= _gf_mul(coef, root)
        poly = next_poly
    return poly


def _rs_encode(data: List[int], ec_len: int) -> List[int]:
    gen = _rs_generator_poly(ec_len)
    res = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data):]


# Version specs for ECC-L: (version, data_codewords, ec_codewords_per_block, num_blocks, alignment_centers)
# Note: Versions 1-5 ECC-L use 1 block; Version 6 ECC-L uses 2 blocks of (68 data, 18 ec)
_VERSION_SPECS: List[Tuple[int, int, int, int, List[int]]] = [
    (1, 19, 7, 1, []),
    (2, 34, 10, 1, [6, 18]),
    (3, 55, 15, 1, [6, 22]),
    (4, 80, 20, 1, [6, 26]),
    (5, 108, 26, 1, [6, 30]),
    (6, 136, 18, 2, [6, 34]),
]

# Precomputed 15-bit format info for ECC-L (01) and masks 0..7 with BCH(15,5) + mask 0x5412
_FORMAT_BITS_L = [
    0x77C4, 0x72F3, 0x7DAA, 0x789D,
    0x662F, 0x6318, 0x6C41, 0x6976,
]


def _encode_data(text: str) -> Tuple[int, List[int]]:
    raw = text.encode("utf-8")
    n = len(raw)
    for ver, data_cw, ec_cw, blocks, align in _VERSION_SPECS:
        # 4-bit mode (0100) + 8-bit char count (for versions 1..9) + 8*n bits
        total_bits_needed = 4 + 8 + 8 * n
        if total_bits_needed <= data_cw * 8:
            bits: List[int] = []
            # Mode indicator: Byte = 0100
            bits.extend([0, 1, 0, 0])
            # Character count (8 bits)
            for b in range(7, -1, -1):
                bits.append((n >> b) & 1)
            # Data bytes
            for byte in raw:
                for b in range(7, -1, -1):
                    bits.append((byte >> b) & 1)
            # Terminator (up to 4 zeros)
            cap = data_cw * 8
            term = min(4, cap - len(bits))
            bits.extend([0] * term)
            # Pad to byte boundary
            while len(bits) % 8 != 0:
                bits.append(0)
            # Convert to codewords
            cws = []
            for i in range(0, len(bits), 8):
                val = 0
                for bit in bits[i:i + 8]:
                    val = (val << 1) | bit
                cws.append(val)
            # Pad codewords alternating 0xEC, 0x11
            pad_bytes = [0xEC, 0x11]
            idx = 0
            while len(cws) < data_cw:
                cws.append(pad_bytes[idx % 2])
                idx += 1

            # Split into blocks and compute ECC
            block_size = data_cw // blocks
            data_blocks = [
                cws[i * block_size:(i + 1) * block_size]
                for i in range(blocks)
            ]
            ec_blocks = [_rs_encode(blk, ec_cw) for blk in data_blocks]

            # Interleave data then EC
            final_cws: List[int] = []
            for col in range(block_size):
                for blk in data_blocks:
                    final_cws.append(blk[col])
            for col in range(ec_cw):
                for eblk in ec_blocks:
                    final_cws.append(eblk[col])
            return ver, final_cws
    raise ValueError("Payload too long for QR versions 1-6")


def _build_matrix(ver: int, codewords: List[int]) -> List[List[int]]:
    size = 17 + 4 * ver
    # -1 = unset, 0 = light, 1 = dark
    mat = [[-1] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            is_func[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    if dr in (-1, 7) or dc in (-1, 7):
                        set_func(r, c, 0)
                    elif dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                        set_func(r, c, 1)
                    else:
                        set_func(r, c, 0)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Alignment patterns
    align_centers = _VERSION_SPECS[ver - 1][4]
    for ar in align_centers:
        for ac in align_centers:
            if (ar == 6 and ac == 6) or (ar == 6 and ac == size - 7) or (ar == size - 7 and ac == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)) else 0
                    set_func(ar + dr, ac + dc, val)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        if not is_func[6][i]:
            set_func(6, i, val)
        if not is_func[i][6]:
            set_func(i, 6, val)

    # Dark module
    set_func(size - 8, 8, 1)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            is_func[8][i] = True
            is_func[i][8] = True
    for i in range(8):
        is_func[8][size - 1 - i] = True
    for i in range(7):
        is_func[size - 1 - i][8] = True

    # Convert codewords to bit stream
    bits: List[int] = []
    for cw in codewords:
        for b in range(7, -1, -1):
            bits.append((cw >> b) & 1)

    # Place data bits in zigzag
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        row_range = range(size - 1, -1, -1) if upward else range(size)
        for r in row_range:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    mat[r][c] = bits[bit_idx] if bit_idx < len(bits) else 0
                    bit_idx += 1
        upward = not upward
        col -= 2

    # Try masks 0..7 and pick lowest penalty
    best_mat = None
    best_penalty = 10**9
    for mask in range(8):
        cand = [row[:] for row in mat]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c]:
                    invert = _mask_cond(mask, r, c)
                    if invert:
                        cand[r][c] ^= 1
        _apply_format(cand, size, _FORMAT_BITS_L[mask])
        pen = _penalty_score(cand, size)
        if pen < best_penalty:
            best_penalty = pen
            best_mat = cand
    return best_mat  # type: ignore[return-value]


def _mask_cond(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _apply_format(mat: List[List[int]], size: int, fmt: int) -> None:
    # Bit 14 (MSB) to 0 (LSB)
    coords1 = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    coords2 = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for i in range(15):
        bit = (fmt >> (14 - i)) & 1
        r1, c1 = coords1[i]
        r2, c2 = coords2[i]
        mat[r1][c1] = bit
        mat[r2][c2] = bit


def _penalty_score(mat: List[List[int]], size: int) -> int:
    penalty = 0
    # Rule 1: 5+ consecutive same color in row/col
    for r in range(size):
        run = 1
        for c in range(1, size):
            if mat[r][c] == mat[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    penalty += 3 + (run - 5)
                run = 1
        if run >= 5:
            penalty += 3 + (run - 5)
    for c in range(size):
        run = 1
        for r in range(1, size):
            if mat[r][c] == mat[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    penalty += 3 + (run - 5)
                run = 1
        if run >= 5:
            penalty += 3 + (run - 5)
    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = mat[r][c]
            if v == mat[r][c + 1] == mat[r + 1][c] == mat[r + 1][c + 1]:
                penalty += 3
    return penalty


def generate_qr_matrix(payload: str) -> List[List[int]]:
    ver, codewords = _encode_data(payload)
    return _build_matrix(ver, codewords)


def generate_qr_svg(payload: str, size_px: int = 220, accent: str = "#1A73E8") -> str:
    """Return a crisp, scannable SVG string for the given payload."""
    mat = generate_qr_matrix(payload)
    n = len(mat)
    quiet = 2
    vb = n + quiet * 2
    rects: List[str] = []
    for r in range(n):
        for c in range(n):
            if mat[r][c] == 1:
                # Keep finder pattern eyes slightly accented if desired, but high contrast for scanning!
                in_tl = r < 7 and c < 7
                in_tr = r < 7 and c >= n - 7
                in_bl = r >= n - 7 and c < 7
                fill = "#111827"
                if (in_tl or in_tr or in_bl) and (
                    (2 <= r <= 4 and 2 <= c <= 4)
                    or (2 <= r <= 4 and n - 5 <= c <= n - 3)
                    or (n - 5 <= r <= n - 3 and 2 <= c <= 4)
                ):
                    fill = accent
                rects.append(
                    f'<rect x="{c + quiet}" y="{r + quiet}" width="1" height="1" rx="0.16" fill="{fill}"/>'
                )
    safe_label = html.escape(payload, quote=True)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb} {vb}" '
        f'width="{size_px}" height="{size_px}" role="img" aria-label="QR Code for {safe_label}" '
        f'shape-rendering="crispEdges">'
        f'<rect width="{vb}" height="{vb}" rx="2" fill="#FFFFFF"/>'
        + "".join(rects)
        + "</svg>"
    )
