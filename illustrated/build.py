"""Build the complete illustrated ScriptNeko website."""
from argparse import ArgumentParser
from html import escape
import json
from pathlib import Path
import re
from struct import unpack
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'tools'))
import build_manual_site as manual

DIALOG = """
<dialog id="screen-viewer" aria-labelledby="picture-title">
 <div class="picture-toolbar">
  <span class="picture-position" aria-live="polite"></span>
  <select class="picture-chapter" aria-label="Jump to a chapter"></select>
  <div class="picture-tools">
   <button type="button" data-do="prev" aria-label="Previous screenshot" title="Previous (Left arrow)">&#8592;</button>
   <button type="button" data-do="next" aria-label="Next screenshot" title="Next (Right arrow)">&#8594;</button>
   <button type="button" data-do="zoom" aria-pressed="false">Zoom in</button>
   <button type="button" data-do="close" aria-label="Close gallery" title="Close (Escape)" autofocus>&#215;</button>
  </div>
 </div>
 <div class="picture-stage" tabindex="0" role="region" aria-label="Screenshot"><div class="picture-frame"><img alt=""></div></div>
 <div class="picture-text"><div><strong id="picture-title"></strong><p></p></div><a>Open guide &#8599;</a></div>
</dialog>"""


def step_end(fragment, text, key):
    """Match one rendered instruction, keeping figures outside inline markup."""
    # The renderer escapes raw Markdown HTML. Walk its known block boundaries
    # instead of inserting an image into the middle of a link, table or list.
    from html.parser import HTMLParser

    class Blocks(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack, self.matches = [], []
            self.lines = [0] + [m.end() for m in re.finditer(r'\n', fragment)]

        def source_offset(self):
            line, col = self.getpos()
            return self.lines[line - 1] + col

        def handle_starttag(self, tag, attrs):
            if tag in ('li', 'p', 'pre', 'table', 'blockquote'):
                self.stack.append((tag, self.source_offset()))

        def handle_endtag(self, tag):
            if self.stack and tag == self.stack[-1][0]:
                _, start = self.stack.pop()
                end = self.source_offset()
                if text in manual.plain(fragment[start:end]):
                    if any(start <= pos < end for pos, _ in self.matches):
                        return  # Keep the more specific nested block.
                    if tag == 'table' and fragment.startswith('</table></div>', end):
                        end += len('</table></div>')
                    elif tag != 'li':
                        end += len(tag) + 3
                    self.matches.append((start, end))

    blocks = Blocks()
    blocks.feed(fragment)
    blocks.close()
    if not text.strip() or len(blocks.matches) != 1:
        raise ValueError(f'Expected one step for {key}, matched {len(blocks.matches)}: {text}')
    return blocks.matches[0][1]


class Illustrated(manual.ManualSite):
    has_gallery = True

    def asset(self, name):
        path = HERE / name
        if not path.resolve().is_relative_to(HERE) or path.is_symlink():
            raise ValueError(name)
        if self.bundle_path and path.resolve() not in self.allowed:
            raise ValueError('Missing from the source bundle: ' + name)
        data = path.read_bytes()
        self.remember(path, data)
        self.preferred_sources['illustrated/' + name] = data
        return data

    def prepare(self):
        for name in ['build.py', 'README.md']:
            self.asset(name)
        self.shots = {}
        self.routes = json.loads(self.asset('routes.json'))
        pages = {Path(p['output']).stem: p['output'] for p in self.pages}
        titles = {p['output']: p['title'] for p in self.pages}
        if len(pages) != len(self.pages):
            raise ValueError('Ambiguous chapter name')
        if self.profile == 'full' and set(self.routes) - pages.keys():
            raise ValueError('Unknown chapter in the illustrated routes')
        for shot in json.loads(self.asset('shots.json')):
            key = shot['id']
            if not re.fullmatch('[a-z0-9-]+', key) or key in self.shots:
                raise ValueError(key)
            if self.profile == 'user' and shot['chapter'] not in pages:
                continue
            image = 'screens/' + key + '.png'
            data = self.asset(image)
            if data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
                raise ValueError(image)
            self.outputs['assets/' + image] = data
            shot['w'], shot['h'] = unpack('>II', data[16:24])
            shot['page'] = pages[shot['chapter']]
            shot['chapterTitle'] = titles[shot['page']]
            self.shots[key] = shot
        self.outputs['assets/viewer.css'] = self.asset('viewer.css')
        config = json.dumps(list(self.shots.values()), ensure_ascii=True, separators=(',', ':'))
        self.outputs['assets/viewer.js'] = (b'(() => {\nconst shots = ' + config.encode() +
                                            b'\n' + self.asset('viewer.js') + b'\n})()\n')

    def figure(self, key, teaser=False):
        shot = self.shots[key]
        title, note = escape(shot['title']), escape(shot['note'])
        asset = manual.relative_url(self.current['output'], 'assets/screens/' + key + '.png')
        if teaser:
            # The adjacent guide link already names the feature.
            return (f'<figure class="walk-shot" id="screen-{key}" aria-hidden="true">'
                    f'<img src="{asset}" width="{shot["w"]}" height="{shot["h"]}" '
                    f'alt="" draggable="false" decoding="async"></figure>\n')
        caption = f'<figcaption><strong>{title}</strong> {note}</figcaption>'
        pins = ''
        for i, point in enumerate(shot.get('points', []), 1):
            x, y = point
            if not (0 < x < shot['w'] and 0 < y < shot['h']):
                raise ValueError(f'Invalid screenshot marker in {key}')
            pins += (f'<g transform="translate({x} {y})"><circle r="23"/>'
                     f'<text y="1" text-anchor="middle" dominant-baseline="central">{i}</text></g>')
        overlay = (f'<svg class="walk-pins" aria-hidden="true" viewBox="0 0 {shot["w"]} {shot["h"]}">{pins}</svg>'
                   if pins else '')
        return (f'<figure class="walk-shot" id="screen-{key}">'
                f'<a data-shot="{key}" aria-label="Enlarge screenshot of {title}" href="{asset}">'
                f'<img src="{asset}" width="{shot["w"]}" height="{shot["h"]}" '
                f'alt="{title}. {note}" loading="lazy" decoding="async">'
                f'{overlay}<span aria-hidden="true">Enlarge &#x2922;</span></a>{caption}</figure>\n')

    def live_preview(self):
        key = 'luna-tooltip'
        shot = self.shots[key]
        asset = 'assets/screens/' + key + '.png'
        return (f'<a class="live-preview" data-shot="{key}" href="{asset}" '
                f'aria-label="Enlarge the overlay showing a translation and its original">'
                f'<img src="{asset}" width="{shot["w"]}" height="{shot["h"]}" '
                f'alt="{escape(shot["title"])}" decoding="sync"></a>')

    def overview(self, body):
        body = super().overview(body)
        body = body.replace('>ScriptNeko documentation<a', '>ScriptNeko illustrated guide<a')
        first = next(iter(self.shots))
        launch = ('<div class="tour-row"><p>See ScriptNeko in action.</p>'
                  f'<a data-shot="{first}" href="assets/screens/{first}.png">Browse all {len(self.shots)} screenshots &#8594;</a></div>')
        body = body.replace('<ul>', launch + '<ul>', 1)
        for key in ('editor', 'compare', 'keyframes'):
            link = '<li><a href="' + self.shots[key]['page'] + '">'
            if body.count(link) != 1:
                raise ValueError('Missing feature card for ' + key)
            body = body.replace(link, '<li>' + self.figure(key, True) + link[4:])
        return body

    def chapter_map(self, chapter):
        if chapter not in self.routes:
            return ''
        route = self.routes[chapter]
        links = ''.join(
            f'<a href="#{escape(step["anchor"])}"><strong>{escape(step["title"])}</strong>'
            f'<span>{escape(step["detail"])}</span><code>{escape(step["example"])}</code></a>'
            for step in route['steps'])
        style = 'chapter-map parallel' if route.get('parallel') else 'chapter-map'
        return (f'<nav class="{style}" aria-label="{escape(route["title"])}">'
                f'<strong>{escape(route["title"])}</strong><div>{links}</div></nav>\n')

    def render(self, page, markdown):
        body, headings = super().render(page, markdown)
        if page['output'] != 'index.html':
            # Keep each figure inside its own section, before any nested headings.
            parts = re.split(r'(?=<h[2-6] id=")', body)
            positions = {'': 0}
            for i, part in enumerate(parts[1:], 1):
                positions[part.split('"', 2)[1]] = i
            parts[0] += self.chapter_map(Path(page['output']).stem)
            insertions = {}
            for key, shot in self.shots.items():
                if shot['page'] == page['output']:
                    if shot['section'] not in positions:
                        raise ValueError('Missing section for screenshot ' + key)
                    index = positions[shot['section']]
                    fragment = parts[index]
                    pos = (step_end(fragment, shot['afterText'], key)
                           if 'afterText' in shot else len(fragment))
                    insertions.setdefault((index, pos), []).append(self.figure(key))
            for (index, pos), figures in sorted(insertions.items(), reverse=True):
                parts[index] = parts[index][:pos] + ''.join(figures) + parts[index][pos:]
            body = ''.join(parts)
        return body, headings

    def shell(self, page, *args, **kwargs):
        html = super().shell(page, *args, **kwargs)
        base = manual.relative_url(page['output'], 'index.html').removesuffix('index.html')
        head = (f'<link rel="stylesheet" href="{base}assets/viewer.css">\n'
                f'<script defer src="{base}assets/viewer.js"></script>\n')
        return (html.replace('</head>', head + '</head>')
                .replace('The handbook</span>', 'Illustrated guide</span>')
                .replace('English documentation</span>', 'Illustrated guide</span>')
                .replace('</body>', DIALOG + '\n</body>'))

    def build(self):
        self.prepare()
        files, manifest = super().build()
        manifest.update(profile='user' if self.profile == 'user' else 'illustrated', screenshot_count=len(self.shots))
        files['build.json'] = (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + '\n').encode()
        return files, manifest


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    site = Illustrated(root=ROOT, source_bundle=(ROOT / 'MANUAL_SOURCE.json').is_file())
    files, manifest = site.build()
    manual.publish(ROOT / 'docs/site', files, check=args.check)
    print('Verified' if args.check else 'Built', len(site.pages), 'articles and', len(site.shots), 'screenshots.')
