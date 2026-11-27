"""Pure-Python SVG chart generator for TIL Reports and Graduate modules.

Generates crisp, self-contained SVG bar, grouped-bar, and line charts with
zero external dependencies so every benchmark visualization is reproducible
from Python's standard library alone.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Sequence

PALETTE = [
    "#38bdf8",  # sky
    "#34d399",  # emerald
    "#f59e0b",  # amber
    "#f43f5e",  # rose
    "#a78bfa",  # violet
    "#22d3ee",  # cyan
]

BG = "#0f172a"
PANEL = "#1e293b"
GRID = "#334155"
TEXT = "#f8fafc"
MUTED = "#94a3b8"


def _fmt(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if abs(value) >= 10_000:
        return f"{value / 1_000:.1f}K"
    if abs(value) >= 100:
        return f"{value:.0f}"
    if abs(value) >= 10:
        return f"{value:.1f}"
    if abs(value) == int(value):
        return f"{int(value)}"
    return f"{value:.2f}"


def bar_chart(
    title: str,
    subtitle: str,
    labels: Sequence[str],
    values: Sequence[float],
    y_label: str,
    out_path: Path,
    colors: Sequence[str] | None = None,
    width: int = 760,
    height: int = 380,
) -> Path:
    """Render a vertical bar chart to an SVG file."""
    assert len(labels) == len(values) and len(labels) > 0
    pad_l, pad_r, pad_t, pad_b = 76, 32, 74, 72
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    max_val = max(max(values), 1e-9) * 1.15

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        f'<rect width="{width}" height="{height}" rx="12" fill="{BG}"/>',
        f'<rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" rx="6" fill="{PANEL}"/>',
        f'<text x="{pad_l}" y="30" fill="{TEXT}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="17" font-weight="700">{escape(title)}</text>',
        f'<text x="{pad_l}" y="50" fill="{MUTED}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="12">{escape(subtitle)}</text>',
    ]

    for i in range(5):
        frac = i / 4.0
        y = pad_t + plot_h * (1.0 - frac)
        val = max_val * frac
        lines.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" stroke="{GRID}" stroke-dasharray="3,3"/>')
        lines.append(
            f'<text x="{pad_l - 10}" y="{y + 4:.1f}" text-anchor="end" fill="{MUTED}" font-family="ui-monospace,monospace" font-size="11">{_fmt(val)}</text>'
        )

    lines.append(
        f'<text x="18" y="{pad_t + plot_h / 2:.1f}" transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})" text-anchor="middle" fill="{MUTED}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="12">{escape(y_label)}</text>'
    )

    slot = plot_w / len(labels)
    bar_w = min(slot * 0.58, 72.0)
    for idx, (lbl, val) in enumerate(zip(labels, values)):
        cx = pad_l + slot * (idx + 0.5)
        bh = (val / max_val) * plot_h
        x = cx - bar_w / 2
        y = pad_t + plot_h - bh
        color = (colors[idx % len(colors)] if colors else PALETTE[idx % len(PALETTE)])
        lines.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(bh, 1.0):.1f}" rx="4" fill="{color}"/>')
        lines.append(
            f'<text x="{cx:.1f}" y="{y - 7:.1f}" text-anchor="middle" fill="{TEXT}" font-family="ui-monospace,monospace" font-size="11" font-weight="600">{_fmt(val)}</text>'
        )
        lines.append(
            f'<text x="{cx:.1f}" y="{pad_t + plot_h + 22:.1f}" text-anchor="middle" fill="{TEXT}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="11">{escape(lbl)}</text>'
        )

    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def grouped_bar_chart(
    title: str,
    subtitle: str,
    categories: Sequence[str],
    series: Sequence[tuple[str, Sequence[float]]],
    y_label: str,
    out_path: Path,
    width: int = 800,
    height: int = 410,
) -> Path:
    """Render a grouped vertical bar chart with legend to an SVG file."""
    assert len(categories) > 0 and len(series) > 0
    pad_l, pad_r, pad_t, pad_b = 78, 32, 86, 74
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    all_vals = [v for _, vals in series for v in vals]
    max_val = max(max(all_vals), 1e-9) * 1.18

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        f'<rect width="{width}" height="{height}" rx="12" fill="{BG}"/>',
        f'<rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" rx="6" fill="{PANEL}"/>',
        f'<text x="{pad_l}" y="28" fill="{TEXT}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="17" font-weight="700">{escape(title)}</text>',
        f'<text x="{pad_l}" y="48" fill="{MUTED}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="12">{escape(subtitle)}</text>',
    ]

    # Legend
    lx = pad_l
    for s_idx, (sname, _) in enumerate(series):
        color = PALETTE[s_idx % len(PALETTE)]
        lines.append(f'<rect x="{lx}" y="60" width="12" height="12" rx="3" fill="{color}"/>')
        lines.append(
            f'<text x="{lx + 18}" y="70" fill="{TEXT}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="11">{escape(sname)}</text>'
        )
        lx += max(96, len(sname) * 7 + 34)

    for i in range(5):
        frac = i / 4.0
        y = pad_t + plot_h * (1.0 - frac)
        val = max_val * frac
        lines.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" stroke="{GRID}" stroke-dasharray="3,3"/>')
        lines.append(
            f'<text x="{pad_l - 10}" y="{y + 4:.1f}" text-anchor="end" fill="{MUTED}" font-family="ui-monospace,monospace" font-size="11">{_fmt(val)}</text>'
        )

    lines.append(
        f'<text x="18" y="{pad_t + plot_h / 2:.1f}" transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})" text-anchor="middle" fill="{MUTED}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="12">{escape(y_label)}</text>'
    )

    n_cats = len(categories)
    n_ser = len(series)
    group_w = plot_w / n_cats
    inner_w = group_w * 0.72
    bar_w = min(inner_w / n_ser - 4, 48.0)

    for c_idx, cat in enumerate(categories):
        gx = pad_l + group_w * (c_idx + 0.5)
        total_w = n_ser * bar_w + (n_ser - 1) * 4
        start_x = gx - total_w / 2
        for s_idx, (_, vals) in enumerate(series):
            val = vals[c_idx]
            bh = (val / max_val) * plot_h
            x = start_x + s_idx * (bar_w + 4)
            y = pad_t + plot_h - bh
            color = PALETTE[s_idx % len(PALETTE)]
            lines.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(bh, 1.0):.1f}" rx="3" fill="{color}"/>')
            lines.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{y - 6:.1f}" text-anchor="middle" fill="{TEXT}" font-family="ui-monospace,monospace" font-size="10">{_fmt(val)}</text>'
            )
        lines.append(
            f'<text x="{gx:.1f}" y="{pad_t + plot_h + 22:.1f}" text-anchor="middle" fill="{TEXT}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="11">{escape(cat)}</text>'
        )

    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def line_chart(
    title: str,
    subtitle: str,
    x_labels: Sequence[str],
    series: Sequence[tuple[str, Sequence[float]]],
    y_label: str,
    out_path: Path,
    width: int = 800,
    height: int = 410,
) -> Path:
    """Render a multi-series SVG line chart with data markers."""
    assert len(x_labels) >= 2 and len(series) > 0
    pad_l, pad_r, pad_t, pad_b = 78, 36, 86, 68
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    all_vals = [v for _, vals in series for v in vals]
    max_val = max(max(all_vals), 1e-9) * 1.15

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        f'<rect width="{width}" height="{height}" rx="12" fill="{BG}"/>',
        f'<rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" rx="6" fill="{PANEL}"/>',
        f'<text x="{pad_l}" y="28" fill="{TEXT}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="17" font-weight="700">{escape(title)}</text>',
        f'<text x="{pad_l}" y="48" fill="{MUTED}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="12">{escape(subtitle)}</text>',
    ]

    lx = pad_l
    for s_idx, (sname, _) in enumerate(series):
        color = PALETTE[s_idx % len(PALETTE)]
        lines.append(f'<line x1="{lx}" y1="66" x2="{lx + 16}" y2="66" stroke="{color}" stroke-width="3"/>')
        lines.append(
            f'<text x="{lx + 22}" y="70" fill="{TEXT}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="11">{escape(sname)}</text>'
        )
        lx += max(108, len(sname) * 7 + 42)

    for i in range(5):
        frac = i / 4.0
        y = pad_t + plot_h * (1.0 - frac)
        val = max_val * frac
        lines.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" stroke="{GRID}" stroke-dasharray="3,3"/>')
        lines.append(
            f'<text x="{pad_l - 10}" y="{y + 4:.1f}" text-anchor="end" fill="{MUTED}" font-family="ui-monospace,monospace" font-size="11">{_fmt(val)}</text>'
        )

    lines.append(
        f'<text x="18" y="{pad_t + plot_h / 2:.1f}" transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})" text-anchor="middle" fill="{MUTED}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="12">{escape(y_label)}</text>'
    )

    n = len(x_labels)
    step_x = plot_w / (n - 1)
    for idx, lbl in enumerate(x_labels):
        x = pad_l + idx * step_x
        lines.append(
            f'<text x="{x:.1f}" y="{pad_t + plot_h + 22:.1f}" text-anchor="middle" fill="{TEXT}" font-family="ui-monospace,monospace" font-size="11">{escape(lbl)}</text>'
        )

    for s_idx, (_, vals) in enumerate(series):
        color = PALETTE[s_idx % len(PALETTE)]
        pts = []
        for idx, val in enumerate(vals):
            x = pad_l + idx * step_x
            y = pad_t + plot_h * (1.0 - (val / max_val))
            pts.append((x, y, val))
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
        lines.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.6" points="{poly}"/>')
        for x, y, val in pts:
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}" stroke="{BG}" stroke-width="1.5"/>')
            lines.append(
                f'<text x="{x:.1f}" y="{y - 9:.1f}" text-anchor="middle" fill="{TEXT}" font-family="ui-monospace,monospace" font-size="9.5">{_fmt(val)}</text>'
            )

    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
