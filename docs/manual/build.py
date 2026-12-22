"""Build the English 0.3.0 manual from the guide and bundled command catalogs."""
from base64 import b64encode
from html import escape
from pathlib import Path
import json
import re

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
ROOT = OUT.parent
VERSION = "0.3.0"
PDF = f"MenuMenu-{VERSION}.pdf"
GROUPS = {1: "Start here", 5: "Make it yours", 9: "Visual Studio Code",
          11: "Hermes Agent", 18: "Support", 21: "Command reference"}


def inline(s, pdf=False):
    s = escape(s, quote=False)
    s = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', s)
    s = re.sub(r'\x60([^\x60]+)\x60', r'<b>\1</b>' if pdf else r'<code>\1</code>', s)
    link = r'<a href="\2" color="#086c78"><u>\1</u></a>' if pdf else r'<a href="\2">\1</a>'
    return re.sub(r'\[([^\]]+)\]\((https://[^)]+)\)', link, s)


def blocks(lines):
    # The guide uses a deliberately small Markdown subset, one paragraph per line.
    code = False
    for line in lines:
        if line.startswith(chr(96)*3):
            code = not code
        elif code:
            yield 'pre', line
        elif line.startswith('!['):
            cap, src = line[2:-1].split('](')
            yield 'figure', (cap, (HERE/src).read_bytes())
        elif line.startswith('### '):
            yield 'h3', line[4:]
        elif line.startswith('> '):
            yield 'aside', line[2:]
        elif re.match(r'\d+\. ', line):
            yield 'step', line
        elif line.startswith('- '):
            yield 'li', line[2:]
        elif line:
            yield 'p', line
    assert not code


def chapters():
    for part in (HERE/'guide.md').read_text(encoding="utf-8").split('\n## ')[1:]:
        title, *lines = part.splitlines()
        yield title, list(blocks(lines))
    for app, path in [('VS Code', 'menumenu_vscode/extension/commands.json'),
                      ('Hermes', 'menumenu_hermes/commands.json')]:
        rows = json.loads((ROOT/path).read_text(encoding="utf-8"))
        for start in range(0, len(rows), 16):
            chunk = rows[start:start+16]
            yield f'{app} commands · {start+1}–{start+len(chunk)}', [
                ('command', (item['label'], item['id'], ' › '.join(item['category'])))
                for item in chunk]


def markup(kind, value):
    if kind == 'figure':
        cap, png = value
        return (f'<figure><button class="zoom" aria-label="Enlarge image"><img '
                f'src="data:image/png;base64,{b64encode(png).decode()}" alt="{escape(cap)}">'
                f'<span aria-hidden="true">⤢</span></button><figcaption>{escape(cap)}</figcaption></figure>')
    if kind == 'command':
        name, key, path = map(escape, value)
        return f'<div class="command"><b>{name}</b><small>{path}</small><code>{key}</code></div>'
    if kind == 'step':
        n, body = value.split('. ', 1)
        return f'<p class="step"><span>{n}</span>{inline(body)}</p>'
    if kind == 'li':
        return f'<p class="bullet">{inline(value)}</p>'
    if kind == 'pre':
        return f'<pre>{escape(value)}</pre>'
    return f'<{kind}>{inline(value)}</{kind}>'


def website(items):
    nav, pages = [], []
    for i, (title, parts) in enumerate(items, 1):
        if i in GROUPS:
            group = GROUPS[i]
            nav.append(f'<h2>{group}</h2>')
        name = escape(title)
        nav.append(f'<a href="#ch{i}"><span>{i:02}</span>{name}</a>')
        page = [f'<article id="ch{i}" tabindex="-1"><div class="eyebrow">{group} / {i:02}</div><h1>{name}</h1>']
        for k, v in parts:
            page.append(markup(k, v))
            if i == 1 and k == 'p' and len(page) == 2:
                page.append('<div class="start"><a href="#ch2">Install &amp; start →</a><a href="#ch5">Build a panel →</a></div>')
        page.append('<footer>')
        for j, label in [(i-1, '← Previous'), (i+1, 'Next →')]:
            if 1 <= j <= len(items):
                page.append(f'<a href="#ch{j}"><small>{label}</small>{escape(items[j-1][0])}</a>')
        page.append('</footer></article>')
        pages.append('\n'.join(page))
    template = (HERE/'reader.html.in').read_text(encoding='utf-8')
    content = template.replace('@@NAV@@','\n'.join(nav)).replace('@@PAGES@@','\n'.join(pages))
    (OUT/'index.html').write_text(content.replace('@@PDF@@',PDF).replace('@@VERSION@@',VERSION),encoding='utf-8')


def document(items):
    from io import BytesIO
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.utils import ImageReader
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph
    from reportlab.lib.colors import HexColor
    for name, suffix in [('Book',''),('Heavy','-Bold')]:
        pdfmetrics.registerFont(TTFont(name, f'/usr/share/fonts/truetype/dejavu/DejaVuSans{suffix}.ttf'))
    pdfmetrics.registerFontFamily('Book', normal='Book', bold='Heavy')
    c = Canvas(str(OUT/PDF), pagesize=(595,842), invariant=True, pageCompression=1)
    c.setTitle('MenuMenu • User manual ' + VERSION)
    c.setAuthor('MenuMenu')
    ink, sea, muted = '#132639', '#006c70', '#41566d'
    def label(x,y,s,size=10,font='Book',color=ink):
        c.setFillColor(HexColor(color))
        c.setFont(font,size)
        assert pdfmetrics.stringWidth(s,font,size)+x < 592, s
        c.drawString(x,y,s)
    def rule(y):
        c.setStrokeColor(HexColor('#cddde2'))
        c.line(42,y,553,y)
    c.bookmarkPage('contents')
    c.addOutlineEntry('Contents','contents')
    label(42,765,'Menu',34,'Heavy','#2679bc')
    label(149,765,'Menu',34,'Heavy')
    label(44,732,'Your applications. Your interface.',14)
    label(44,690,'USER MANUAL    /    LINUX    /    '+VERSION,11,'Heavy',sea)
    rule(667)
    for i,(title,_) in enumerate(items,1):
        y=640-(i-1)*24
        label(44,y,f'{i:02}',10,'Heavy',sea)
        label(84,y,title,11,'Heavy' if i in GROUPS else 'Book')
        label(528,y,str(i+1),10,'Book',muted)
        c.linkRect('',f'ch{i}',(42,y-5,552,y+15),relative=0,thickness=0)
    c.showPage()
    for i,(title,parts) in enumerate(items,1):
        ref=f'ch{i}'
        c.bookmarkPage(ref)
        c.addOutlineEntry(title,ref)
        if i in GROUPS:
            group=GROUPS[i]
        label(42,793,f'{i:02}    /    '+group.upper(),10,'Heavy',sea)
        label(42,750,title,21,'Heavy')
        rule(727)
        label(42,29,'MenuMenu   /   '+VERSION+'     •     Back to contents',9,'Book',muted)
        c.linkRect('','contents',(40,18,270,45),relative=0,thickness=0)
        label(528,29,str(i+1),10,'Heavy',sea)
        rule(50)
        def layout(draw):
            y=708
            for k,v in parts:
                if k=='figure':
                    cap,png=v
                    img=ImageReader(BytesIO(png))
                    w,h=img.getSize()
                    scale=min(510/w,345/h)
                    y-=h*scale
                    if draw:
                        c.drawImage(img,(595-w*scale)/2,y,w*scale,h*scale)
                    y-=6
                    v=cap
                if k=='command':
                    name,key,path=v
                    if draw:
                        label(42,y-10,name,10,'Heavy')
                        label(42,y-25,key,8,'Book',sea)
                        label(268,y-25,path,7.3,'Book',muted)
                        rule(y-33)
                    y-=40
                    continue
                size={'figure':8.6,'h3':13,'pre':9}.get(k,10.6)
                if k=='h3':
                    y-=7
                style=ParagraphStyle(k,fontName='Heavy' if k=='h3' else 'Book',
                    fontSize=size,leading=size*1.41,textColor=HexColor(
                        sea if k in ('h3','aside','pre') else muted if k=='figure' else ink))
                para=Paragraph(('•  ' if k=='li' else '')+inline(v,True),style)
                y-=para.wrap(510,760)[1]
                if draw:
                    para.drawOn(c,42,y)
                y-=4 if k=='pre' else 9
            return y
        bottom=layout(False)
        factor=min(1,645/(708-bottom))
        assert factor>.82,(title,factor)
        c.saveState()
        c.translate(297.5,708)
        c.scale(factor,factor)
        c.translate(-297.5,-708)
        layout(True)
        c.restoreState()
        c.showPage()
    c.save()


if __name__ == '__main__':
    items=list(chapters())
    document(items)
    website(items)

