"""The dashboard in a real browser, on invented data only.

Needs Playwright (pip install playwright, then playwright install chromium). It is a test tool, never a
package dependency: the package itself stays at zero dependencies. Without Playwright these tests skip.
"""
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

ENV = ('HOME', 'XDG_DATA_HOME', 'XDG_CONFIG_HOME', 'TOKENS_DATA', 'TOKENS_CONFIG',
       'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'TOKENS_CLAUDE_DIRS', 'TOKENS_CODEX_DIRS')
WIDTHS = (390, 1440)
BLUE = 'rgb(22, 75, 255)'

BARS = """() => {
  const el = document.getElementById('days');
  const bars = [...el.children].map((i) => i.getBoundingClientRect().width);
  return {n: bars.length, min: Math.min(...bars), gap: getComputedStyle(el).columnGap,
          scroll: document.documentElement.scrollWidth, inner: window.innerWidth};
}"""

TAGS = """() => [...document.querySelectorAll('#view .tag')].filter((t) => t.offsetParent).map((t) => {
  const r = t.getBoundingClientRect(), cell = t.closest('td').getBoundingClientRect(), box = t.closest('.scroll');
  return {text: t.textContent, left: r.left, right: r.right, cellLeft: cell.left, cellRight: cell.right,
          boxScroll: box.scrollWidth, boxWidth: box.clientWidth};
})"""

FOCUS = """() => {
  const b = document.activeElement, s = getComputedStyle(b);
  return {text: b.textContent, inSeg: !!b.closest('.seg'), pressed: b.getAttribute('aria-pressed'),
          style: s.outlineStyle, width: parseFloat(s.outlineWidth), color: s.outlineColor,
          offset: parseFloat(s.outlineOffset)};
}"""


@unittest.skipIf(sync_playwright is None, 'Playwright is not installed')
class Served(unittest.TestCase):
    """Invented records for DAYS days in an empty HOME, served on 127.0.0.1, with one browser. No tests of its own."""
    DAYS = 30

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.home = os.path.realpath(cls.tmp.name)
        cls.saved = {k: os.environ.get(k) for k in ENV}
        cls.addClassCleanup(cls.restore)  # runs even when setUpClass fails or skips part way
        for k in ENV:
            os.environ.pop(k, None)
        os.environ['HOME'] = cls.home
        from wheretokens import cli, scan
        cli.main(['import-cursor', synth.month(cls.home, days=cls.DAYS)])
        # One invented model with no list price and a name of ordinary length, so the "no price" tag is drawn.
        cwd = os.path.join(cls.home, 'code', 'shop-api')
        now = datetime.now(timezone.utc)
        synth._w(os.path.join(cls.home, '.claude', 'projects', '-code-shop-api', 'preview.jsonl'),
                 [synth.claude_msg(now - timedelta(hours=k + 1), 'msg_pv%d' % k, cwd, model='claude-sonnet-preview-0101')
                  for k in range(3)])
        scan.run()
        from wheretokens.server import Handler, ThreadingHTTPServer
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.httpd.server_close)
        cls.addClassCleanup(cls.httpd.shutdown)
        cls.url = 'http://127.0.0.1:%d/' % cls.httpd.server_address[1]
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # the package is there but its browser is not: playwright install chromium
            raise unittest.SkipTest('Chromium for Playwright is not installed: %s' % str(e).splitlines()[0])
        cls.addClassCleanup(cls.browser.close)

    @classmethod
    def restore(cls):
        for k, v in cls.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls.tmp.cleanup()

    def open(self, width):
        page = self.browser.new_page(viewport={'width': width, 'height': 900})
        page.goto(self.url)
        page.wait_for_selector('#days i')
        return page

    def all_time(self, page):
        page.click('.seg button[data-days="0"]')
        page.wait_for_function('document.querySelectorAll("#days i").length > %d' % (self.DAYS - 5))

    def check_bars(self, page, width, at_least=None):
        m = page.evaluate(BARS)
        self.assertGreaterEqual(m['n'], at_least or self.DAYS - 2, width)  # the first and last day may fall outside the data
        self.assertGreater(m['min'], 0.5, 'a day bar is %.2f px wide at %d px: %r' % (m['min'], width, m))
        self.assertLessEqual(m['scroll'], m['inner'], 'the page scrolls sideways at %d px: %r' % (width, m))
        return m



class Dashboard(Served):
    DAYS = 450  # more days than a phone has pixels: the case that made bars vanish

    def test_every_day_bar_is_visible_and_nothing_scrolls_sideways(self):
        for width in WIDTHS:
            with self.subTest(width=width):
                page = self.open(width)
                try:
                    self.all_time(page)
                    self.check_bars(page, width)
                    page.click('.seg button[data-days="30"]')
                    page.wait_for_function('document.querySelectorAll("#days i").length <= 31')
                    m = self.check_bars(page, width, at_least=30)
                    self.assertEqual(m['gap'], '2px', 'a short window keeps the 2 px gap at %d px' % width)
                finally:
                    page.close()

    def test_tag_stays_inside_its_cell_on_a_phone(self):
        page = self.open(390)
        try:
            self.all_time(page)
            tags = page.evaluate(TAGS)
            self.assertTrue(any(t['text'] == 'no price' for t in tags), tags)
            for t in tags:
                self.assertLessEqual(t['right'], t['cellRight'] + 0.5, t)
                self.assertLessEqual(t['boxScroll'], t['boxWidth'], 'the table scrolls sideways: %r' % t)
                self.assertLess(abs(t['left'] - t['cellLeft']), 1, 'the tag starts its own line: %r' % t)
            # A Cursor export that states a large amount: the tag must wrap, not push the table sideways.
            page.evaluate("""() => { const t = document.querySelector('#tools .tag');
                t.textContent = 'export states $123,456,789.00 across many months of invented use'; }""")
            for t in page.evaluate(TAGS):
                self.assertLessEqual(t['right'], t['cellRight'] + 0.5, t)
                self.assertLessEqual(t['boxScroll'], t['boxWidth'], 'a long tag pushes the table sideways: %r' % t)
        finally:
            page.close()

    def test_tag_stays_inside_its_cell_on_a_wide_screen(self):
        page = self.open(1440)
        try:
            self.all_time(page)
            tags = page.evaluate(TAGS)
            self.assertTrue(tags)
            for t in tags:
                self.assertLessEqual(t['right'], t['cellRight'] + 0.5, t)
                self.assertLessEqual(t['boxScroll'], t['boxWidth'], t)
        finally:
            page.close()

    def test_tab_focus_on_the_window_buttons_can_be_seen(self):
        for width in WIDTHS:
            with self.subTest(width=width):
                page = self.open(width)
                try:
                    seen = []
                    for _ in range(12):
                        page.keyboard.press('Tab')
                        f = page.evaluate(FOCUS)
                        if f['inSeg']:
                            seen.append(f)
                        if len(seen) == 2:
                            break
                    self.assertEqual([f['pressed'] for f in seen], ['true', 'false'], seen)
                    for f in seen:  # the pressed button is black: the ring sits outside it, in the accent blue
                        self.assertEqual(f['style'], 'solid', f)
                        self.assertGreaterEqual(f['width'], 2, f)
                        self.assertGreaterEqual(f['offset'], 1, f)
                        self.assertEqual(f['color'], BLUE, f)
                finally:
                    page.close()


class Refit(Served):
    # 270 days: a slot of 3.8 px at 1440 px keeps its 2 px gap (the 3 px rule from the review of finding E),
    # and at 390 px a gap left over from the wide layout would draw bars 0 px wide.
    DAYS = 270

    def test_bars_refit_when_the_window_narrows(self):
        page = self.open(1440)
        try:
            self.all_time(page)
            self.assertEqual(self.check_bars(page, 1440)['gap'], '2px', 'wide enough for gaps at 1440 px')
            page.set_viewport_size({'width': 390, 'height': 900})
            page.wait_for_function('document.getElementById("days").clientWidth <= 390')  # relaid out at phone width
            page.evaluate('() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))')
            self.check_bars(page, 390)
        finally:
            page.close()


if __name__ == '__main__':
    unittest.main()
