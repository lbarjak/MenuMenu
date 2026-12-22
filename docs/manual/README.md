# Maintain the MenuMenu manual

Read the [user guide](guide.md) or [PDF](../MenuMenu-0.3.0.pdf). Download [the single HTML file](https://github.com/lbarjak/MenuMenu/raw/main/docs/index.html) and open it locally for offline search, theme switching and screenshot zoom. External resources and the separate PDF download need a connection.

## Publish from GitHub Pages

In repository Settings → Pages, select **Deploy from a branch**, **main**, **/docs** and **Save**. The project URL is https://lbarjak.github.io/MenuMenu/ after the first successful deployment. Pages serves the committed HTML and PDF. No build service, JavaScript package manager or external asset host is needed. The documentation site does not change the desktop application or the v0.3.0 tag.

## Rebuild

Use Python 3.10+, ReportLab 4.4.10 and Debian's fonts-dejavu-core. These are documentation build dependencies only. From the repository root in an isolated virtual environment:

```bash
python3 -m pip install reportlab==4.4.10
python3 docs/manual/build.py
python3 -m unittest discover -s tests -p test_user_manual.py -v
```

Edit guide.md for chapters and reader.html.in for presentation. Each level-two heading starts one PDF page. Use level-three headings, one paragraph per line, bold, inline code, HTTPS links, one-line lists, quotes, fenced code and local PNG figures. Keep the GitHub contents list above the first chapter in sync. The generator appends command indexes from both released manifests. Check the PDF page fit, captions, grouping, version and chapter links after structural changes.

Commit docs/index.html and the PDF with the edited sources. The browser test uses Google Chrome when installed. It exercises mobile and desktop widths using disposable local files. The static checks always run.
