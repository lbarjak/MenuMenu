"""Check the self-contained manual and exercise its UI when Chrome is available."""

import base64
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


class UserManualTests(unittest.TestCase):
    def test_release_manual(self):
        html = (DOCS / 'index.html').read_text(encoding='utf-8')
        self.assertNotIn('@@', html)
        self.assertIn('MenuMenu-0.3.0.pdf', html)
        self.assertTrue((DOCS / 'MenuMenu-0.3.0.pdf').read_bytes().startswith(b'%PDF-'))
        anchors = re.findall(r'<article id="(ch\d+)"', html)
        self.assertEqual(len(anchors), 24)
        self.assertEqual(set(anchors), set(re.findall(r'href="#(ch\d+)"', html)))
        images = re.findall('src="data:image/png;base64,([^"]+)"', html)
        self.assertEqual(len(images), 6)
        for data in images:
            self.assertTrue(base64.b64decode(data, validate=True).startswith(b'\x89PNG'))
        for path in ('menumenu_hermes/commands.json', 'menumenu_vscode/extension/commands.json'):
            for action in json.loads((ROOT / path).read_text(encoding='utf-8')):
                self.assertIn('<code>' + action['id'] + '</code>', html)

    def test_manual_in_browser(self):
        chrome = shutil.which('google-chrome') or shutil.which('google-chrome-stable')
        if not chrome:
            self.skipTest("Google Chrome is not installed")
        source = (DOCS / 'index.html').read_text(encoding='utf-8')
        for width in (390, 1280):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as temp:
                # Run entirely from a disposable local file. No network or browser account.
                page = Path(temp) / 'manual.html'
                probe = r"""
<script>
window.addEventListener('load', () => {
  function check(condition, message) { if (!condition) throw Error(message) }
  try {
    check(innerWidth === WIDTH, 'viewport ' + innerWidth);
    check(small.matches === (WIDTH < 820), 'responsive breakpoint');
    for (const chapter of articles) {
      articles.forEach(a => a.hidden = a !== chapter);
      check(document.documentElement.scrollWidth <= innerWidth, 'overflow ' + chapter.id);
    }
    show();
    if (small.matches) {
      $('#menu').click();
      check($('nav').offsetWidth > 0, 'mobile drawer');
      $('#shade').click();
      check(!$('nav').offsetWidth, 'drawer close');
    }
    find();
    input.value='workbench.view.search';
    input.dispatchEvent(new Event('input'));
    check(results.querySelector('a[href="#ch21"]'), 'search command index');
    input.value='context usage';
    input.dispatchEvent(new Event('input'));
    check(results.querySelector('a[href="#ch12"]'), 'search chapters');
    input.value=''; search(); drawer(false);
    const old=document.documentElement.dataset.theme;
    $('#theme').click();
    check(old!==document.documentElement.dataset.theme, 'skin');
    check(all('figure img').every(i=>i.naturalWidth>0), 'embedded images');
    $('.zoom').click();
    check(viewer.open,'enlarge'); viewer.close();
    $('#toc a[href="#ch5"]').click();
    setTimeout(()=>{
      parent.postMessage($('#ch5').hidden ? 'navigation failed' : 'MANUAL_OK', '*');
    }, 100);
  } catch(e) { parent.postMessage(String(e), '*') }
});
</script>""".replace('WIDTH', str(width))
                inner = Path(temp) / 'reader.html'
                inner.write_text(source.replace('</body>', probe + '</body>'), encoding='utf-8')
                page.write_text('<!doctype html><body><script>window.onmessage=e=>'
                                'document.body.textContent=e.data</script>'
                                f'<iframe width="{width}" height="800" src="reader.html"></iframe>',
                                encoding='utf-8')
                result = subprocess.run(
                    [chrome, '--headless', '--disable-gpu', '--disable-background-networking',
                     '--no-first-run', '--no-default-browser-check', '--no-proxy-server',
                     '--user-data-dir=' + temp + '/profile', '--virtual-time-budget=2000',
                     '--window-size=1440,1000', '--dump-dom', page.as_uri()],
                    capture_output=True, timeout=30, text=True)
                self.assertEqual(result.returncode, 0, result.stderr[-600:])
                self.assertIn('<body>MANUAL_OK</body>', result.stdout[-300:])

