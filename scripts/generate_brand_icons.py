"""Generate Expressive Pulse light and dark SVGs using Philip Schneider's Cubic Bezier fitting.

Usage:
    python scripts/generate_brand_icons.py /path/to/icon.png --out-dir static/images
    python scripts/generate_brand_icons.py /path/to/concept.jpg --concept-sheet --out-dir static/images
"""

import argparse
import os

import cv2
import numpy as np
from PIL import Image
from skimage.measure import find_contours


# --- Philip Schneider's Cubic Bezier Curve Fitting ---
def normalize(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def chord_length_param(pts):
    diffs = np.diff(pts, axis=0)
    dists = np.linalg.norm(diffs, axis=1)
    u = np.concatenate([[0.0], np.cumsum(dists)])
    if u[-1] > 1e-12:
        u /= u[-1]
    return u


def eval_bezier(bez, u):
    u = np.asarray(u)[:, None]
    om = 1.0 - u
    return (om**3) * bez[0] + 3 * (om**2) * u * bez[1] + 3 * om * (u**2) * bez[2] + (u**3) * bez[3]


def eval_bezier_deriv(bez, u):
    u = np.asarray(u)[:, None]
    om = 1.0 - u
    return (
        3 * (om**2) * (bez[1] - bez[0])
        + 6 * om * u * (bez[2] - bez[1])
        + 3 * (u**2) * (bez[3] - bez[2])
    )


def eval_bezier_deriv2(bez, u):
    u = np.asarray(u)[:, None]
    om = 1.0 - u
    return 6 * om * (bez[2] - 2 * bez[1] + bez[0]) + 6 * u * (bez[3] - 2 * bez[2] + bez[1])


def generate_bezier(pts, u, t_hat1, t_hat2):
    p0, p3 = pts[0], pts[-1]
    om = 1.0 - u
    b0 = om**3
    b1 = 3 * (om**2) * u
    b2 = 3 * om * (u**2)
    b3 = u**3

    a1 = b1[:, None] * t_hat1[None, :]
    a2 = b2[:, None] * t_hat2[None, :]

    c00 = np.sum(a1 * a1)
    c01 = np.sum(a1 * a2)
    c11 = np.sum(a2 * a2)

    tmp = pts - (b0[:, None] * p0 + b1[:, None] * p0 + b2[:, None] * p3 + b3[:, None] * p3)
    x0 = np.sum(a1 * tmp)
    x1 = np.sum(a2 * tmp)

    det_c0_c1 = c00 * c11 - c01 * c01
    det_c0_x = c00 * x1 - c01 * x0
    det_x_c1 = x0 * c11 - x1 * c01

    alpha_l = 0.0 if abs(det_c0_c1) < 1e-12 else det_x_c1 / det_c0_c1
    alpha_r = 0.0 if abs(det_c0_c1) < 1e-12 else det_c0_x / det_c0_c1

    seg_len = np.linalg.norm(p3 - p0)
    eps = 1e-6 * seg_len
    if alpha_l < eps or alpha_r < eps:
        dist = seg_len / 3.0
        alpha_l = dist
        alpha_r = dist

    return [p0, p0 + t_hat1 * alpha_l, p3 + t_hat2 * alpha_r, p3]


def reparameterize(pts, u, bez):
    q = eval_bezier(bez, u)
    q1 = eval_bezier_deriv(bez, u)
    q2 = eval_bezier_deriv2(bez, u)
    diff = q - pts
    num = np.sum(diff * q1, axis=1)
    den = np.sum(q1 * q1, axis=1) + np.sum(diff * q2, axis=1)
    u_new = u.copy()
    valid = np.abs(den) > 1e-12
    u_new[valid] = u[valid] - num[valid] / den[valid]
    u_new = np.clip(u_new, 0.0, 1.0)
    u_new[0] = 0.0
    u_new[-1] = 1.0
    return u_new


def compute_max_error(pts, bez, u):
    q = eval_bezier(bez, u)
    errs = np.sum((pts - q) ** 2, axis=1)
    idx = int(np.argmax(errs))
    if idx == 0:
        idx = 1
    if idx == len(pts) - 1:
        idx = len(pts) - 2
    return float(errs[idx]), idx


def fit_cubic(pts, t_hat1, t_hat2, max_err_sq):
    if len(pts) == 2:
        dist = np.linalg.norm(pts[1] - pts[0]) / 3.0
        return [[pts[0], pts[0] + t_hat1 * dist, pts[1] + t_hat2 * dist, pts[1]]]

    u = chord_length_param(pts)
    bez = generate_bezier(pts, u, t_hat1, t_hat2)
    err, split = compute_max_error(pts, bez, u)
    if err < max_err_sq:
        return [bez]

    if err < max_err_sq * 4.0:
        for _ in range(4):
            u = reparameterize(pts, u, bez)
            bez = generate_bezier(pts, u, t_hat1, t_hat2)
            err, split = compute_max_error(pts, bez, u)
            if err < max_err_sq:
                return [bez]

    t_center = normalize(pts[split - 1] - pts[split + 1])
    left = fit_cubic(pts[: split + 1], t_hat1, t_center, max_err_sq)
    right = fit_cubic(pts[split:], -t_center, t_hat2, max_err_sq)
    return left + right


def detect_corners_closed(pts, win=6, angle_deg=42.0):
    n = len(pts)
    if n < 2 * win + 2:
        return []
    angles = np.zeros(n)
    for i in range(n):
        v1 = pts[i] - pts[(i - win) % n]
        v2 = pts[(i + win) % n] - pts[i]
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 > 1e-6 and n2 > 1e-6:
            cos_a = np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)
            angles[i] = np.degrees(np.arccos(cos_a))

    corners = []
    for i in range(n):
        if angles[i] >= angle_deg:
            if all(angles[(i + k) % n] <= angles[i] for k in range(-win, win + 1) if k != 0):
                if not corners or (i - corners[-1]) > win:
                    corners.append(i)
    if len(corners) > 1 and (n - corners[-1] + corners[0]) <= win:
        if angles[corners[-1]] > angles[corners[0]]:
            corners.pop(0)
        else:
            corners.pop()
    return corners


def smooth_open_segment(seg, passes=3):
    s = seg.copy()
    if len(s) < 5:
        return s
    for _ in range(passes):
        s_new = s.copy()
        s_new[1:-1] = 0.25 * s[:-2] + 0.5 * s[1:-1] + 0.25 * s[2:]
        s = s_new
    return s


def smooth_closed(pts, passes=3):
    s = pts.copy()
    for _ in range(passes):
        s = 0.25 * np.roll(s, 1, axis=0) + 0.5 * s + 0.25 * np.roll(s, -1, axis=0)
    return s


def fit_closed_contour(pts, max_err=0.38):
    if np.linalg.norm(pts[0] - pts[-1]) < 1e-4:
        pts = pts[:-1]
    n = len(pts)
    if n < 4:
        return []

    corners = detect_corners_closed(pts, win=6, angle_deg=42.0)
    beziers = []
    max_err_sq = max_err**2

    if not corners:
        pts_s = smooth_closed(pts, passes=3)
        idx2 = n // 2
        seg1 = pts_s[: idx2 + 1]
        seg2 = np.vstack([pts_s[idx2:], pts_s[0:1]])
        t0 = normalize(pts_s[1] - pts_s[-1])
        t_mid = normalize(pts_s[(idx2 + 1) % n] - pts_s[idx2 - 1])
        beziers.extend(fit_cubic(seg1, t0, -t_mid, max_err_sq))
        beziers.extend(fit_cubic(seg2, t_mid, -t0, max_err_sq))
    else:
        m = len(corners)
        for k in range(m):
            i0 = corners[k]
            i1 = corners[(k + 1) % m]
            seg = pts[i0 : i1 + 1] if i1 > i0 else np.vstack([pts[i0:], pts[: i1 + 1]])
            if len(seg) < 2:
                continue
            seg = smooth_open_segment(seg, passes=3)
            k_tan = min(3, len(seg) - 1)
            t1 = normalize(seg[k_tan] - seg[0])
            t2 = normalize(seg[-1 - k_tan] - seg[-1])
            beziers.extend(fit_cubic(seg, t1, t2, max_err_sq))
    return beziers


def beziers_to_svg_d(beziers):
    if not beziers:
        return ""
    p0 = beziers[0][0]
    parts = [f"M {p0[0]:.2f} {p0[1]:.2f}"]
    for b in beziers:
        parts.append(
            f"C {b[1][0]:.2f} {b[1][1]:.2f}, {b[2][0]:.2f} {b[2][1]:.2f}, {b[3][0]:.2f} {b[3][1]:.2f}"
        )
    parts.append("Z")
    return " ".join(parts)


# --- Icon Extraction & SVG Builder ---
def trace_icon_components(image_path, concept_sheet=False):
    raw_img = Image.open(image_path)
    has_alpha = raw_img.mode in ("RGBA", "LA") or (
        raw_img.mode == "P" and "transparency" in raw_img.info
    )

    if concept_sheet:
        img = raw_img.convert("RGB")
        w, h = img.size
        crop_l = img.crop((int(w * 0.14), int(h * 0.32), int(w * 0.42), int(h * 0.82)))
        arr_l = np.array(crop_l, dtype=np.float32)
        border_l = np.concatenate([arr_l[0, :], arr_l[-1, :], arr_l[:, 0], arr_l[:, -1]], axis=0)
        bg_l = np.median(border_l, axis=0)
        dist_l = np.linalg.norm(arr_l - bg_l, axis=2)
    elif has_alpha:
        rgba = np.array(raw_img.convert("RGBA"), dtype=np.float32)
        # Use alpha channel directly as a clean high-contrast scalar field
        dist_l = rgba[:, :, 3]
    else:
        img = raw_img.convert("RGB")
        arr_l = np.array(img, dtype=np.float32)
        border_l = np.concatenate([arr_l[0, :], arr_l[-1, :], arr_l[:, 0], arr_l[:, -1]], axis=0)
        bg_l = np.median(border_l, axis=0)
        dist_l = np.linalg.norm(arr_l - bg_l, axis=2)

    mask_all = (dist_l > 25).astype(np.uint8)
    ys_all, xs_all = np.where(mask_all > 0)
    pad = 10
    x0, y0 = max(0, xs_all.min() - pad), max(0, ys_all.min() - pad)
    x1, y1 = min(dist_l.shape[1], xs_all.max() + pad + 1), min(dist_l.shape[0], ys_all.max() + pad + 1)

    dist_sub = dist_l[y0:y1, x0:x1]
    mask_sub = (dist_sub > 30).astype(np.uint8)
    sub_h, sub_w = dist_sub.shape

    vb, pad_vb = 512.0, 36.0
    scale_vb = (vb - 2 * pad_vb) / max(sub_w - 2 * pad, sub_h - 2 * pad)
    icon_cx, icon_cy = sub_w / 2.0, sub_h / 2.0

    def to_vb(pts_xy):
        out = np.empty_like(pts_xy, dtype=np.float64)
        out[:, 0] = (pts_xy[:, 0] - icon_cx) * scale_vb + vb / 2.0
        out[:, 1] = (pts_xy[:, 1] - icon_cy) * scale_vb + vb / 2.0
        return out

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask_sub)
    upscale = 4 if max(sub_w, sub_h) < 600 else 2
    raw_comps = []

    for i in range(1, num_labels):
        area = stats[i, cv2.CC_STAT_AREA]
        if area < 20:
            continue
        comp_mask = (labels == i).astype(np.uint8)
        dil = cv2.dilate(comp_mask, np.ones((7, 7), np.uint8), iterations=1)
        other = ((labels > 0) & (labels != i)).astype(np.uint8)
        other_dil = cv2.dilate(other, np.ones((3, 3), np.uint8), iterations=1)
        region = (dil > 0) & (other_dil == 0)

        comp_dist = np.zeros_like(dist_sub)
        comp_dist[region] = dist_sub[region]

        p90 = float(np.percentile(dist_sub[comp_mask > 0], 90))
        thr = max(32.0, min(140.0, 0.45 * p90))

        up = cv2.resize(comp_dist, (sub_w * upscale, sub_h * upscale), interpolation=cv2.INTER_CUBIC)
        up = cv2.GaussianBlur(up, (0, 0), sigmaX=1.0)

        contours = find_contours(up, level=thr)
        d_parts = []
        for c in contours:
            if len(c) < 16:
                continue
            pts_xy = np.column_stack([c[:, 1] / upscale, c[:, 0] / upscale])
            pts_vb = to_vb(pts_xy)
            x_c, y_c = pts_vb[:, 0], pts_vb[:, 1]
            poly_area = 0.5 * abs(np.dot(x_c, np.roll(y_c, -1)) - np.dot(y_c, np.roll(x_c, -1)))
            if poly_area < 5.0:
                continue
            beziers = fit_closed_contour(pts_vb, max_err=0.45)
            if beziers:
                d_parts.append(beziers_to_svg_d(beziers))

        if not d_parts:
            continue
        cx = stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH] / 2.0
        cy = stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT] / 2.0
        raw_comps.append({"area": int(area), "cx": float(cx), "cy": float(cy), "d": " ".join(d_parts)})

    # Sort descending by area and assign semantic roles cleanly (resolution-independent)
    raw_comps.sort(key=lambda c: c["area"], reverse=True)
    print(
        "Detected components:",
        [(c["area"], round(c["cx"], 1), round(c["cy"], 1)) for c in raw_comps],
    )
    if len(raw_comps) < 6:
        raise RuntimeError(f"Expected at least 6 icon components, found {len(raw_comps)}")

    top6 = raw_comps[:6]
    traced = {
        "brain_arrow": top6[0],
        "head_back": top6[1],
        "face_profile": top6[2],
    }
    small_comps = sorted(top6[3:], key=lambda c: c["cy"])
    traced["sparkle"] = small_comps[0]
    waves = sorted(small_comps[1:], key=lambda c: c["cx"])
    traced["wave_inner"] = waves[0]
    traced["wave_outer"] = waves[1]
    return traced


def build_svg(traced, mode="light", size=512):
    if mode == "light":
        defs = """  <defs>
    <linearGradient id="brainArrowGrad-light" x1="115" y1="365" x2="430" y2="70" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#262E7A"/>
      <stop offset="32%" stop-color="#2D6DC0"/>
      <stop offset="62%" stop-color="#2BBBD9"/>
      <stop offset="86%" stop-color="#6B7CE5"/>
      <stop offset="100%" stop-color="#A05AE8"/>
    </linearGradient>
    <linearGradient id="headBackGrad-light" x1="95" y1="435" x2="345" y2="95" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#1E2566"/>
      <stop offset="48%" stop-color="#2B529E"/>
      <stop offset="100%" stop-color="#31B5D6"/>
    </linearGradient>
    <linearGradient id="faceGrad-light" x1="255" y1="455" x2="405" y2="195" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#252B75"/>
      <stop offset="52%" stop-color="#3568B8"/>
      <stop offset="100%" stop-color="#35B2D4"/>
    </linearGradient>
    <linearGradient id="sparkleGrad-light" x1="335" y1="125" x2="375" y2="85" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#4A8ED6"/>
      <stop offset="100%" stop-color="#7B6CE0"/>
    </linearGradient>
    <linearGradient id="waveGrad-light" x1="395" y1="165" x2="415" y2="270" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#4EC1DF"/>
      <stop offset="100%" stop-color="#9A7CE2"/>
    </linearGradient>
  </defs>"""
        group_open = "  <g>"
        op_inner, op_outer = "0.78", "0.52"
    else:
        defs = """  <defs>
    <filter id="neonGlow-dark" x="-18%" y="-18%" width="136%" height="136%" color-interpolation-filters="sRGB">
      <feGaussianBlur stdDeviation="4.5" result="blur1"/>
      <feGaussianBlur stdDeviation="11" result="blur2"/>
      <feMerge>
        <feMergeNode in="blur2"/>
        <feMergeNode in="blur1"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <linearGradient id="brainArrowGrad-dark" x1="115" y1="365" x2="430" y2="70" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#7B6BF5"/>
      <stop offset="30%" stop-color="#529CF8"/>
      <stop offset="60%" stop-color="#3BE8F8"/>
      <stop offset="85%" stop-color="#8B8BFF"/>
      <stop offset="100%" stop-color="#C06BFF"/>
    </linearGradient>
    <linearGradient id="headBackGrad-dark" x1="95" y1="435" x2="345" y2="95" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#8E6AF7"/>
      <stop offset="48%" stop-color="#58A6F8"/>
      <stop offset="100%" stop-color="#3CE6F5"/>
    </linearGradient>
    <linearGradient id="faceGrad-dark" x1="255" y1="455" x2="405" y2="195" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#9B6CF7"/>
      <stop offset="52%" stop-color="#669AF8"/>
      <stop offset="100%" stop-color="#45E2F5"/>
    </linearGradient>
    <linearGradient id="sparkleGrad-dark" x1="335" y1="125" x2="375" y2="85" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#96F0FF"/>
      <stop offset="100%" stop-color="#A8A6FF"/>
    </linearGradient>
    <linearGradient id="waveGrad-dark" x1="395" y1="165" x2="415" y2="270" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#4BE6F8"/>
      <stop offset="100%" stop-color="#9A7AF7"/>
    </linearGradient>
  </defs>"""
        group_open = '  <g filter="url(#neonGlow-dark)">'
        op_inner, op_outer = "0.62", "0.38"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="{size}" height="{size}" fill="none">
{defs}
{group_open}
    <path fill="url(#headBackGrad-{mode})" fill-rule="evenodd" d="{traced['head_back']['d']}"/>
    <path fill="url(#faceGrad-{mode})" fill-rule="evenodd" d="{traced['face_profile']['d']}"/>
    <path fill="url(#brainArrowGrad-{mode})" fill-rule="evenodd" d="{traced['brain_arrow']['d']}"/>
    <path fill="url(#sparkleGrad-{mode})" fill-rule="evenodd" d="{traced['sparkle']['d']}"/>
    <path fill="url(#waveGrad-{mode})" fill-rule="evenodd" opacity="{op_inner}" d="{traced['wave_inner']['d']}"/>
    <path fill="url(#waveGrad-{mode})" fill-rule="evenodd" opacity="{op_outer}" d="{traced['wave_outer']['d']}"/>
  </g>
</svg>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input_image", nargs="?", default="concept.jpg")
    parser.add_argument("--concept-sheet", action="store_true", help="Crop left card of concept sheet")
    parser.add_argument("--out-dir", default=".")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    components = trace_icon_components(args.input_image, concept_sheet=args.concept_sheet)

    for mode in ("light", "dark"):
        out_file = os.path.join(args.out_dir, f"expressive-pulse-{mode}.svg")
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(build_svg(components, mode=mode))
        print(f"Generated {out_file}")
