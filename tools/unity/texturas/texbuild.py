"""Redraw CJK-in-pixel UI text as English, imitating each original style.

Pipeline per texture: mask original glyphs -> rebuild background (multi-scale
push-pull interpolation, so gradients/panels stay continuous) -> draw English
text with PIL. Memory-light: one texture at a time, PNG dumps only (no texture
>1.2MP is ever decoded).
"""
import os, sys, json, gc
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from scipy import ndimage

import texlib as T
import texspec
import texjobs

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'texstage')
PREV = os.path.join(OUT, 'preview')
FONTS = {
    'marker': r'C:\Windows\Fonts\segoeprb.ttf',
    'marker_thin': r'C:\Windows\Fonts\Inkfree.ttf',
    'gothic': r'C:\Windows\Fonts\YuGothB.ttc',
}
_cache = {}
_last = {}


def font(path, size):
    if (path, size) not in _cache:
        _cache[(path, size)] = ImageFont.truetype(path, size)
    return _cache[(path, size)]


def luma(rgb):
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def bg_median(L, med):
    """median background estimate; big windows run on a half-res copy so thick
    CJK strokes (wider than a 51px window) still read as foreground."""
    h, w = L.shape
    src = Image.fromarray(L.astype(np.uint8))
    if med <= 51:
        return np.asarray(src.filter(ImageFilter.MedianFilter(size=med))).astype(np.float32)
    small = src.resize((max(1, w // 2), max(1, h // 2)), Image.BILINEAR)
    k = max(25, med // 2)
    sm = small.filter(ImageFilter.MedianFilter(size=k | 1))
    return np.asarray(sm.resize((w, h), Image.BILINEAR)).astype(np.float32)


def analyze(img, med=None):
    a = np.asarray(img).astype(np.float32)
    rgb, alpha = a[..., :3], a[..., 3]
    L = luma(rgb)
    w, h = img.size
    if med is None:
        med = int(min(max(25, min(w, h) // 8), 51))
        med |= 1
    dev = L - bg_median(L, med)
    return a, rgb, alpha, L, dev, med


def text_only(alpha):
    """Sprite with no opaque background: ink sits on transparency.

    Speed sprites are ~70% ink (semi-transparent antialiasing) and only ~30%
    fully clear, so a plain "mostly transparent" test misses them; the extra
    clause catches them without touching framed buttons (~0.6% clear)."""
    f0 = float((alpha < 8).mean())
    f255 = float((alpha > 250).mean())
    return f0 > 0.35 or (f0 > 0.12 and f255 < 0.5)


def glyph_mask(dev, alpha, rect, solo):
    x0, y0, x1, y1 = rect
    sub = np.zeros(dev.shape, bool)
    if solo:
        m = alpha > 10
        thr = 10.0
    else:
        m = (np.abs(dev) > 24) & (alpha > 200)
        thr = 24.0
    sub[y0:y1, x0:x1] = m[y0:y1, x0:x1]
    return sub, thr


def keep_glyph_components(m, rect, solo):
    """Drop noise and frame/panel edges: only plausible glyph blobs survive.

    On opaque backgrounds a frame or bar edge spans the search window, so any
    component touching the window border (or an elongated horizontal line) is
    not a glyph. Text-only sprites keep everything (the whole blob is ink)."""
    if not m.any():
        return m
    x0, y0, x1, y1 = rect
    wr, hr = x1 - x0, y1 - y0
    lab, n = ndimage.label(m, structure=np.ones((3, 3), np.int32))
    if n == 0:
        return m
    out = np.zeros_like(m)
    kept = False
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        ys, xs = sl
        h = ys.stop - ys.start
        wd = xs.stop - xs.start
        area = int((lab[sl] == i).sum())
        if area < 32 or h < 5 or wd < 3:
            continue
        if not solo:
            touches = (ys.start <= y0 or xs.start <= x0 or
                       ys.stop >= y1 or xs.stop >= x1)
            # a bar/panel edge spans the window but is *thin*; a vertical frame
            # line is narrow but tall. Text lines (tall) stay.
            if wd >= 0.6 * wr and h <= 0.3 * hr:
                continue
            if touches and wd <= 0.12 * wr and h >= 0.5 * hr:
                continue
        comp = (lab[sl] == i)
        # thick strokes read as a ring (the median background tracks the stroke
        # interior), so close the enclosed interior before inpainting, else the
        # fill just smears the glyph.
        comp = ndimage.binary_closing(comp, iterations=2)
        comp = ndimage.binary_fill_holes(comp)
        out[sl] |= comp
        kept = True
    if not kept:
        return ndimage.binary_fill_holes(m)
    out = ndimage.binary_closing(out, iterations=2)
    return ndimage.binary_fill_holes(out)


def bbox_of_mask(m, rect):
    x0, y0, x1, y1 = rect
    sub = m[y0:y1, x0:x1]
    ys = np.flatnonzero(sub.any(axis=1))
    xs = np.flatnonzero(sub.any(axis=0))
    if ys.size == 0 or xs.size == 0:
        return None
    return (int(xs[0]) + x0, int(ys[0]) + y0, int(xs[-1]) + x0 + 1, int(ys[-1]) + y0 + 1)


def _down(u, w):
    h, wd = u.shape[:2]
    h2, w2 = h // 2, wd // 2
    nc = u.shape[2]
    u2 = u[:h2 * 2, :w2 * 2].reshape(h2, 2, w2, 2, nc).mean(axis=(1, 3))
    w2 = w[:h2 * 2, :w2 * 2].reshape(h2, 2, w2, 2).mean(axis=(1, 3))
    return u2, w2


def _up(small, shape):
    zy = shape[0] / small.shape[0]
    zx = shape[1] / small.shape[1]
    nc = small.shape[2]
    out = np.empty((shape[0], shape[1], nc), np.float32)
    for c in range(nc):
        s = small[..., c]
        out[..., c] = ndimage.zoom(s, (zy, zx), order=1, mode='nearest')
    return out


def expand_by_ink_color(m, rgb, rect, tol):
    """Include pixels that match the detected ink colour (glyph rim, antialias,
    strokes the luma test missed) inside the search rect."""
    if tol <= 0 or not m.any():
        return m
    x0, y0, x1, y1 = rect
    cols = rgb[m]
    if not len(cols):
        return m
    c = np.median(cols, axis=0)
    near = (np.abs(rgb - c).max(axis=2) <= tol)
    zone = np.zeros(m.shape, bool)
    zone[max(0, y0):y1, max(0, x0):x1] = True
    return m | (near & zone)


def pattern_fill(a, mask, box, cands):
    """Fill masked pixels with real pixels shifted by vectors that reproduce the
    local pattern (stripes, tiles). Falls back to diffusion for whatever is left."""
    x0, y0, x1, y1 = box
    H, W = a.shape[:2]
    m = mask.copy()
    left = int(m[y0:y1, x0:x1].sum())
    for (dx, dy) in cands:
        if left <= 0:
            break
        ys = np.arange(y0, y1)[:, None] + dy
        xs = np.arange(x0, x1)[None, :] + dx
        ok = (ys >= 0) & (ys < H) & (xs >= 0) & (xs < W)
        ysc = np.clip(ys, 0, H - 1)
        xsc = np.clip(xs, 0, W - 1)
        src_ok = ok & ~m[ysc, xsc]
        take = m[y0:y1, x0:x1] & src_ok
        if not take.any():
            continue
        block = a[ysc, xsc]
        target = a[y0:y1, x0:x1]
        target[take] = block[take]
        a[y0:y1, x0:x1] = target
        m[y0:y1, x0:x1] &= ~take
        left = int(m[y0:y1, x0:x1].sum())
    if left > 0:
        diffuse_fill(a, m, box)
    return left


def diffuse_fill(a, mask, box):
    """Fill masked pixels by normalised Gaussian diffusion of the *known* pixels
    only (never samples masked pixels, so no ink leaks into the rebuilt
    background). Coarse scales run only where needed, which keeps gradients
    linear and panels flat without leaving blotches."""
    x0, y0, x1, y1 = box
    sub = a[y0:y1, x0:x1].astype(np.float32)
    m = mask[y0:y1, x0:x1]
    known = ~m
    if not known.any():
        return 0
    out = sub.copy()
    w = known.astype(np.float32)
    for s in (2, 4, 8, 16, 32, 64, 128, 256):
        num = ndimage.gaussian_filter(out * w[..., None], (s, s, 0), mode='nearest')
        den = ndimage.gaussian_filter(w, s, mode='nearest')
        est = num / np.maximum(den, 1e-6)[..., None]
        newly = (~known) & (den > 0.02) & (w < 0.5)
        if not newly.any():
            continue
        out[newly] = est[newly]
        w[newly] = 1.0
        if (w > 0.5).all():
            break
    a[y0:y1, x0:x1] = np.clip(out, 0, 255)
    return int(m.sum())


def inpaint(a, mask, box, flat=True):
    """Multi-scale (push-pull) fill of the masked pixels from the surrounding
    real pixels. Keeps gradients/panels continuous and leaves no patch seam."""
    x0, y0, x1, y1 = box
    sub = a[y0:y1, x0:x1].astype(np.float32)
    m = mask[y0:y1, x0:x1]
    if not m.any():
        return 0
    known = ~m
    if known.sum() == 0:
        return 0
    dens = known.astype(np.float32)
    u = sub * dens[..., None]
    w = dens
    levels = [(u, w)]
    while min(u.shape[0], u.shape[1]) > 2:
        u2, w2 = _down(u, w)
        if w2.sum() <= 1e-6:
            break
        levels.append((u2, w2))
        u, w = u2, w2
    uc, wc = levels[-1]
    val = np.where(wc[..., None] > 0.2, uc / np.maximum(wc, 1e-6)[..., None],
                   uc.sum() / max(wc.sum(), 1e-6))
    val = np.clip(val, 0, 255)
    for i in range(len(levels) - 2, -1, -1):
        uf, wf = levels[i]
        up = _up(val, uf.shape)
        # trust a cell only when it actually holds known pixels; near-empty
        # cells divide to huge values and would wrap on the uint8 cast
        val = np.where(wf[..., None] > 0.2, uf / np.maximum(wf, 1e-6)[..., None], up)
        val = np.clip(val, 0, 255)
    # flat background (solid panel/bar): a uniform ring means a uniform fill;
    # interpolation would leave faint blotches on an otherwise flat area
    ring = ndimage.binary_dilation(m, iterations=4) & ~ndimage.binary_dilation(m, iterations=1)
    if flat and ring.sum() > 60:
        px = sub[ring]
        if px.std(axis=0).max() < 7.0:
            val[~known] = np.median(px, axis=0)
    a[y0:y1, x0:x1] = val
    return int(m.sum())


def measure_lines(text, f, stroke_w, spacing):
    """Render each line, return total ink box (w, h) and per-line crops."""
    pad = stroke_w + 6
    lines = text.split('\n')
    crops = []
    for ln in lines:
        tmp = Image.new('L', (max(16, f.size * (len(ln) + 1) + 4 * pad), f.size * 3 + 4 * pad), 0)
        d = ImageDraw.Draw(tmp)
        d.text((pad, pad), ln, font=f, fill=255, stroke_width=stroke_w,
               stroke_fill=255 if stroke_w else None)
        bb = tmp.getbbox()
        crops.append(bb)
    if not all(crops):
        return None
    w = max(c[2] - c[0] for c in crops)
    gap = int(round(f.size * spacing))
    h = sum(c[3] - c[1] for c in crops) + gap * (len(crops) - 1)
    return w, h


def render_ink(text, path, size, fill, stroke_w, stroke_fill, alpha=255, spacing=0.16):
    lines = text.split('\n')
    f = font(path, size)
    pad = stroke_w + 4
    tmp = Image.new('RGBA', (max(16, int(size * (max(len(l) for l in lines) + 1))) + 4 * pad,
                             int(size * 2.2 * len(lines)) + 4 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    fill4 = tuple(fill) + (alpha,)
    stroke4 = tuple(stroke_fill) + (alpha,) if stroke_w else None
    gap = int(round(size * spacing))
    y = pad
    for ln in lines:
        d.text((pad, y), ln, font=f, fill=fill4, stroke_width=stroke_w, stroke_fill=stroke4)
        y += int(size * 1.35) + gap
    bb = tmp.getbbox()
    if bb is None:
        return None
    return tmp.crop(bb)


def cap_height(f):
    tmp = Image.new('L', (f.size * 3, f.size * 3), 0)
    ImageDraw.Draw(tmp).text((f.size, f.size), 'H', font=f, fill=255)
    bb = tmp.getbbox()
    return (bb[3] - bb[1]) if bb else 0


def fit_size(path, text, ink_h, ink_w, max_w, stroke_ratio=0.0, cap=False):
    """largest size whose ink fits ink_h and width fits max_w.

    cap=True matches the Latin cap height (not the full ink box), so labels
    sharing a line style keep the same visual size even when one has a
    descender ('Dependence' vs 'Affection')."""
    best = None
    hi = max(8, int(ink_h * 1.9))
    for size in range(hi, 5, -1):
        sw = max(0, int(round(size * stroke_ratio)))
        f = font(path, size)
        r = measure_lines(text, f, sw, 0.16)
        if r is None:
            continue
        w, h = r
        if w > max_w:
            continue
        if cap and '\n' not in text:
            ok = cap_height(f) <= ink_h and h <= ink_h * 1.5
        else:
            ok = h <= ink_h * 1.06
        if ok:
            return size, sw, w, h
        if best is None:
            best = (size, sw, w, h)
    if best:
        return best
    size = max(8, int(ink_h * 0.5))
    sw = max(0, int(round(size * stroke_ratio)))
    r = measure_lines(text, font(path, size), sw, 0.16)
    if r is None:
        return size, sw, 10, 10
    return size, sw, r[0], r[1]


def halo_color(rgb, m, rect):
    x0, y0, x1, y1 = rect
    sub = m[y0:y1, x0:x1]
    d1 = ndimage.binary_dilation(sub, iterations=2)
    d2 = ndimage.binary_dilation(sub, iterations=6)
    ring = d2 & ~d1 & ~sub
    if ring.sum() < 20:
        return None
    px = rgb[y0:y1, x0:x1][ring]
    return [int(np.median(px[:, i])) for i in range(3)]


def pick_side_colors(rgb, dev, m, bb):
    xs, ys, xe, ye = bb
    mm = m[ys:ye, xs:xe]
    dd = dev[ys:ye, xs:xe]
    dark_px = mm & (dd < -40)
    bright_px = mm & (dd > 40)
    def med(mask):
        if mask.sum() < 10:
            return None
        px = rgb[ys:ye, xs:xe][mask]
        return [int(np.median(px[:, i])) for i in range(3)]
    col_d, col_b = med(dark_px), med(bright_px)
    frac_dark = dark_px.sum() / max(1, dark_px.sum() + bright_px.sum())
    return col_d, col_b, frac_dark


def build(key, t, jobs, before, verbose=True):
    img = before.copy()
    a, rgb, alpha, L, dev, med = analyze(img)
    solo = text_only(alpha)
    H, W = alpha.shape
    log = []
    for lab in jobs:
        rect = tuple(lab['rect'])
        if lab.get('med'):
            dev = L - bg_median(L, int(lab['med']))
        m, thr = glyph_mask(dev, alpha, rect, solo)
        m = keep_glyph_components(m, rect, solo)
        if lab.get('ink_tol'):
            m = expand_by_ink_color(m, rgb, rect, int(lab['ink_tol']))
        bb = bbox_of_mask(m, rect)
        if lab.get('dev_lo'):
            zone = np.zeros(m.shape, bool)
            zone[max(0, rect[1]):rect[3], max(0, rect[0]):rect[2]] = True
            extra = (np.abs(dev) > float(lab['dev_lo'])) & (alpha > 200) & zone
            m = m | extra
        if bb is None:
            log.append('%s: NO GLYPHS in rect %s' % (lab['en'], rect))
            continue
        # ---- colour sampling BEFORE the background is rebuilt ---------------
        style = lab.get('style', 'marker')
        x0, y0, x1, y1 = rect
        col_d, col_b, frac_dark = pick_side_colors(rgb, dev, m, bb)
        base = col_d if frac_dark >= 0.45 else (col_b or col_d or [90, 70, 70])
        accent = col_d or [90, 70, 70]
        halo = halo_color(rgb, m, rect)
        # ---- rebuild background --------------------------------------------
        grow = int(lab.get('grow', max(2, int(round(2 + (3 if style.startswith('white_outline') else 0))))))
        if solo:
            clear = ndimage.binary_dilation(alpha > 10, iterations=grow)
        else:
            clear = ndimage.binary_dilation(m, iterations=grow)
        m_fill = np.zeros_like(clear)
        fx0, fy0 = max(0, bb[0] - grow - 4), max(0, bb[1] - grow - 4)
        fx1, fy1 = min(W, bb[2] + grow + 4), min(H, bb[3] + grow + 4)
        fill_rect = (fx0, fy0, fx1, fy1)
        m_fill[fy0:fy1, fx0:fx1] = clear[fy0:fy1, fx0:fx1]
        bg = lab.get('bg', 'interp')
        if bg == 'rect':
            # barra/painel de cor UNIFORME: apaga tudo dentro do retangulo (nao so o
            # glifo) -> remove glifo + glow/sombra de uma vez, sem mancha
            rx0, ry0, rx1, ry1 = lab['bg_rect']
            rc = lab.get('bg_color') or halo or base
            a[..., 0:3][ry0:ry1, rx0:rx1] = rc
            a[..., 3][ry0:ry1, rx0:rx1] = 255
        elif solo or bg == 'none':
            a[..., 3][m_fill] = 0
        elif bg == 'solid':
            sc = lab.get('bg_color') or halo or base
            a[..., 0:3][m_fill] = sc
            a[..., 3][m_fill] = 255
        else:
            if lab.get('fill', 'diffuse') == 'diffuse':
                diffuse_fill(a, m_fill, fill_rect)
            elif lab.get('fill') == 'pattern':
                pattern_fill(a, m_fill, fill_rect, lab['pattern'])
            else:
                inpaint(a, m_fill, fill_rect, lab.get('flat_fill', True))
        # ---- style ----------------------------------------------------------
        if style == 'gothic':
            fpath, fill, stroke_fill = FONTS['gothic'], base, None
        elif style == 'gothic_w':
            fpath, fill, stroke_fill = FONTS['gothic'], accent, [255, 255, 255]
        elif style == 'white_outline_gothic':
            fpath, fill, stroke_fill = FONTS['gothic'], [255, 255, 255], accent
        elif style == 'marker':
            fpath, fill, stroke_fill = FONTS['marker'], base, None
        elif style == 'marker_outline':
            fpath, fill, stroke_fill = FONTS['marker'], base, (halo or [255, 255, 255])
        elif style == 'white_marker':
            fpath, fill, stroke_fill = FONTS['marker'], [255, 255, 255], None
        elif style == 'marker_thin':
            fpath, fill, stroke_fill = FONTS['marker_thin'], base, None
        else:
            raise ValueError(style)
        if 'color' in lab:
            fill = lab['color']
        if 'stroke_color' in lab:
            stroke_fill = lab['stroke_color']
        if lab.get('no_stroke'):
            stroke_fill = None
        stroke_ratio = lab.get('stroke_ratio', 0.085 if stroke_fill else 0.0)
        ink_h = bb[3] - bb[1]
        max_w = lab.get('maxw', (x1 - x0) + 60)
        if lab.get('size'):
            size = int(lab['size'])
            sw = max(0, int(round(size * stroke_ratio)))
            r = measure_lines(lab['en'], font(fpath, size), sw, 0.16)
            tw, th = r if r else (0, 0)
            if tw > max_w:
                size, sw, tw, th = fit_size(fpath, lab['en'], ink_h, bb[2] - bb[0], max_w,
                                            stroke_ratio, lab.get('cap', False))
        else:
            size, sw, tw, th = fit_size(fpath, lab['en'], ink_h, bb[2] - bb[0], max_w,
                                        stroke_ratio, lab.get('cap', False))
        ink = render_ink(lab['en'], fpath, size, fill, sw, stroke_fill,
                         lab.get('alpha', 255), lab.get('spacing', 0.16))
        if ink is None:
            log.append('%s: render failed' % lab['en'])
            continue
        align = lab.get('align', 'center')
        if align in ('center', 'bbox-center'):
            px = bb[0] + (bb[2] - bb[0]) // 2 - ink.width // 2
        elif align in ('left', 'bbox-left'):
            px = bb[0] - (sw // 2)
        elif align in ('right', 'bbox-right'):
            px = bb[2] - ink.width + (sw // 2)
        else:
            px = int(align)
        px += lab.get('dx', 0)
        py = bb[1] + (bb[3] - bb[1]) // 2 - ink.height // 2 + lab.get('dy', 0)
        base_img = Image.fromarray(a.astype(np.uint8), 'RGBA')
        base_img.alpha_composite(ink, (px, py))
        a = np.asarray(base_img).astype(np.float32)
        rgb, alpha = a[..., :3], a[..., 3]
        L = luma(rgb)
        bgm = np.asarray(Image.fromarray(L.astype(np.uint8)).filter(
            ImageFilter.MedianFilter(size=med))).astype(np.float32)
        dev = L - bgm
        _last.update(key=key, label=lab['en'], bbox=bb, ink_h=ink_h, size=size,
                     stroke=sw, stroke_fill=stroke_fill, fill=fill, halo=halo,
                     w=ink.width, fits=tw <= max_w, solo=solo, bg=bg)
        log.append('%-24s bbox=%s ink_h=%d -> size=%d stroke=%d(%s) w=%d/%d align=%s '
                   'fill=%s halo=%s solo=%s bg=%s'
                   % (lab['en'], bb, ink_h, size, sw, stroke_fill, ink.width, max_w,
                      align, fill, halo, solo, bg))
    out = Image.fromarray(a.astype(np.uint8), 'RGBA')
    return out, log


def main(only=None):
    os.makedirs(PREV, exist_ok=True)
    rep = []
    for t in texspec.resolved():
        key = t['key']
        if only and key not in only:
            continue
        jobs = texjobs.JOBS.get(key, {}).get('labels')
        if not jobs:
            print('no jobs for', key)
            continue
        before, fn = T.load(t['file'], t['path_id'], t['w'], t['h'])
        after, log = build(key, t, jobs, before)
        name = key.replace('.assets', '').replace(':', '__')
        after.save(os.path.join(PREV, name + '_after.png'))
        before.save(os.path.join(PREV, name + '_before.png'))
        for l in log:
            print(key, l)
        rep.append(dict(key=key, name=t['name'], file=t['file'], pid=t['path_id'],
                        w=t['w'], h=t['h'], labels=[l['en'] for l in jobs]))
        del before, after
        gc.collect()
    json.dump(rep, open(os.path.join(OUT, 'preview_index.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('built', len(rep))


if __name__ == '__main__':
    only = sys.argv[1:] or None
    main(set(only) if only else None)
