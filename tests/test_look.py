"""The page's colors: every color a token, and each pair the page draws passes contrast in both themes."""
import os
import re
import unittest

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deck", "page.html")


def style():
    with open(PAGE, encoding="utf-8") as f:
        return re.search(r"<style>(.*?)</style>", f.read(), re.S).group(1)


def tokens(block):
    return {k: v.upper() for k, v in re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})", block)}


def themes(css):
    """The dark tokens (the first :root) and the light ones (the :root inside the light media query)."""
    dark = tokens(re.search(r":root\s*\{(.*?)\}", css, re.S).group(1))
    light_block = re.search(r"prefers-color-scheme:\s*light\)\s*\{\s*:root\s*\{(.*?)\}", css, re.S).group(1)
    return {"dark": dark, "light": {**dark, **tokens(light_block)}}


def luminance(hex_color):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# (foreground, background, minimum): text 4.5, bar segments and large titles 3.
BADGES = [
    ("soft", "tile", 4.5),            # READY, WAITING
    ("faint", "panel", 4.5),          # LEFT OUT, SKIPPED (no ground of their own)
    ("running", "running-bg", 4.5),   # RUNNING
    ("good", "good-bg", 4.5),         # BUILT, HELD
    ("soft-good", "soft-good-bg", 4.5),  # BUILT, NO REVIEW
    ("fixed", "fixed-bg", 4.5),       # FIXED, FIXING
    ("wait", "wait-bg", 4.5),         # LIMIT, CHROME
    ("bad", "bad-bg", 4.5),           # FAILED, STOPPED
]
TEXT = [(fg, bg, 4.5) for fg in ("text", "soft", "muted", "faint") for bg in ("page", "header", "panel", "tile")] + [
    ("accent-text", "accent", 4.5),   # Start, Carry on
    ("logo-text", "logo", 4.5),       # the deck mark
    ("good", "panel", 4.5), ("bad", "panel", 4.5),  # check ticks, why a ticket failed
    ("text", "banner-bad", 4.5), ("muted", "banner-bad", 4.5), ("bad", "banner-bad", 4.5),
]
BARS = [(fg, "panel", 3) for fg in ("running", "good", "soft-good", "fixed", "wait", "bad", "faint", "accent")] + [
    (fg, "banner-bad", 3) for fg in ("good", "bad", "faint")]


def table():
    """Every measured pair, for the ticket's Comments: python -B -m tests.test_look"""
    t = themes(style())
    for fg, bg, need in BADGES + TEXT + BARS:
        print(f"{fg:>12} on {bg:<13} dark {contrast(t['dark'][fg], t['dark'][bg]):5.2f}"
              f"  light {contrast(t['light'][fg], t['light'][bg]):5.2f}  (need {need})")


class TheLook(unittest.TestCase):
    def setUp(self):
        self.css = style()
        self.themes = themes(self.css)

    def test_the_dark_values_are_the_designs(self):
        d = self.themes["dark"]
        for k, v in {"page": "#0E1014", "header": "#13161C", "panel": "#161A21", "border": "#262B36",
                     "tile": "#1C212A", "text": "#E7E9EE", "soft": "#C9D1DD", "muted": "#A3ABB9",
                     "faint": "#7F889A", "accent": "#4C9BFF", "running": "#7DB8FF", "good": "#5EE0A8",
                     "good-bg": "#12352A", "soft-good": "#A8DCC6", "soft-good-bg": "#1E2C28",
                     "fixed": "#C9B3FF", "fixed-bg": "#2A2440", "wait": "#FFC266", "wait-bg": "#3A2A10",
                     "bad": "#FF8F7A", "bad-bg": "#3D1A16", "banner-bad": "#2A1512",
                     "banner-bad-border": "#5E2A22", "logo": "#FFB547"}.items():
            self.assertEqual(d.get(k), v, k)

    def test_light_sets_every_token_dark_does(self):
        dark = tokens(re.search(r":root\s*\{(.*?)\}", self.css, re.S).group(1))
        light = tokens(re.search(r"prefers-color-scheme:\s*light\)\s*\{\s*:root\s*\{(.*?)\}", self.css, re.S).group(1))
        self.assertEqual(sorted(dark), sorted(light))

    def test_every_color_is_a_token(self):
        rules = re.sub(r"@media\s*\(prefers-color-scheme:\s*light\)\s*\{\s*:root\s*\{.*?\}\s*\}", "", self.css, flags=re.S)
        rules = re.sub(r":root\s*\{.*?\}", "", rules, count=1, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9A-Fa-f]{3,8}\b|rgba?\(", rules), [])

    def test_every_badge_has_its_colors(self):
        for badge, pair in {"FIXED": "fixed", "FIXING": "fixed", "LIMIT": "wait", "CHROME": "wait",
                            "HELD": "good", "RUNNING": "running", "FAILED": "bad", "STOPPED": "bad"}.items():
            rule = re.search(r"[^}]*\.b-" + badge + r"\b[^{]*\{([^}]*)\}", self.css)
            self.assertIsNotNone(rule, badge)
            self.assertIn(f"var(--{pair})", rule.group(1), badge)

    def test_each_pair_passes_in_both_themes(self):
        for name, t in self.themes.items():
            for fg, bg, need in BADGES + TEXT + BARS:
                with self.subTest(theme=name, pair=f"{fg} on {bg}"):
                    self.assertGreaterEqual(round(contrast(t[fg], t[bg]), 2), need)

    def test_the_contrast_formula(self):
        self.assertAlmostEqual(contrast("#000000", "#FFFFFF"), 21, places=2)
        self.assertAlmostEqual(contrast("#777777", "#FFFFFF"), 4.48, places=2)


if __name__ == "__main__":
    table()
