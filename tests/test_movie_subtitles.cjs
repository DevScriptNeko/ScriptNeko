// SPDX-License-Identifier: GPL-3.0-only
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {parse, serialize} = require('../static/movie-subtitles.js');

const row = (start_ms, end_ms, text) => ({start_ms, end_ms, text});
const sample = [
  row(0, 1000, 'Zażółć 😀, 世界\nLine two'),
  row(0, 2500, '  Leading, trailing  '),
  row(900, 2000, 'A & B < C > D'),
  row(3600010, 3601010, 'Más, más')
];

test('loads offline as a browser global with no DOM, network or CommonJS', () => {
  const sandbox = {window: {}};
  vm.runInNewContext(fs.readFileSync(require.resolve('../static/movie-subtitles.js'), 'utf8'), sandbox);
  const api = sandbox.window.ScriptNekoSubtitles;
  assert.ok(Object.isFrozen(api));
  assert.equal(api.parse(api.serialize(sample, 'srt'), 'srt')[0].text, sample[0].text);
});

for (const format of ['srt', 'vtt', 'ass']) {
  test(format + ' preserves Unicode, lines, overlapping times and stable ties', () => {
    const input = Object.freeze([sample[3], sample[0], sample[1], sample[2]].map(Object.freeze));
    const native = serialize(input, format);
    assert.deepEqual(parse(native, '.' + format.toUpperCase()), sample);
    assert.deepEqual(parse('\uFEFF' + native.replace(/\n/g, '\r\n'), format), sample);
    assert.deepEqual(parse(native.replace(/\n/g, '\r'), format), sample);
  });
}

test('SRT accepts numbering gaps, decimal dot, optional counters and EOF', () => {
  const source = '17\n01:02:03,456 --> 01:02:04,000\nHello\nworld\n\n0:00:00.001 --> 0:00:00.004\n123';
  assert.deepEqual(parse(source, 'srt'), [row(1, 4, '123'), row(3723456, 3724000, 'Hello\nworld')]);
  assert.match(serialize(parse(source, 'srt'), 'srt'), /^1\n00:00:00,001 --> 00:00:00,004\n123\n\n2\n/);
});

test('WebVTT ignores metadata, cue IDs, notes, style, regions and positions', () => {
  const raw = 'WEBVTT - sample\nLanguage: en\n\nNOTE example\ntext\n\nSTYLE\n::cue{color:red}\n\n' +
    'REGION\nid:old\n\nsequence-one\n00:01.100 --> 00:02.201 align:start line:10%\n' +
    'Test\nsecond line\n\n00:00:03.200 --> 00:00:05.001\nBye';
  const cues = parse(raw, 'vtt');
  assert.deepEqual(cues, [row(1100, 2201, 'Test\nsecond line'), row(3200, 5001, 'Bye')]);
  assert.ok(serialize(cues, 'vtt').startsWith('WEBVTT\n\n00:00:01.100 --> 00:00:02.201\n'));
});

test('SRT and WebVTT never interpret markup or emit executable tags', () => {
  const text = '<img src=x onerror=alert(1)> &lt; &#10; --> <b>hello</b>';
  for (const format of ['srt', 'vtt']) {
    const native = serialize([row(0, 2000, text)], format);
    assert.ok(!native.includes('<'));
    assert.equal(parse(native, format)[0].text, text);
  }
  assert.equal(parse('WEBVTT\n\n00:00.000 --> 00:01.000\n<b>A &amp; B</b>', 'vtt')[0].text, '<b>A & B</b>');
});

const formatLine = '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n';
const assLine = 'Dialogue: 0,0:00:00.00,0:00:02.50,Default,,0,0,0,,';

test('ASS reads dialogue only and drops comments, style commands and actor metadata', () => {
  const body = '[Script Info]\nTitle: Example\n\n' + formatLine + 'Comment: hidden\n' +
    assLine + '{\\i1}One, two{\\i0}\\NLine two\\nThird\\hword\n[Fonts]\nDialogue: ignored';
  assert.deepEqual(parse(body, 'ass'), [row(0, 2500, 'One, two\nLine two\nThird\u00a0word')]);
  assert.deepEqual(parse('[events]\nFORMAT: End, Start, Text\ndialogue: 0:01:03.10,0:00:00.00,a,b,c', 'ass'),
    [row(0, 63100, 'a,b,c')]);
});

test('ASS escapes literal braces and prevents dialogue line injection', () => {
  const text = '{\\b1}Test{\\b0}\nDialogue: hi\n\nNext\u00a0line';
  const output = serialize([row(0, 2000, text)], 'ass');
  assert.equal(output.split('\n').filter(line => line.startsWith('Dialogue:')).length, 1);
  assert.ok(output.includes('\\{\\b1\\}'));
  assert.equal(parse(output, 'ass')[0].text, text);
  assert.throws(() => serialize([row(0, 1, 'raw \\N')], 'ass'), {code: 'text'});
});

test('ASS converts RGB to BGR and writes a single deterministic style', () => {
  const output = serialize(sample, 'ass', {
    fontFamily: 'Noto Sans 日本語', fontSize: 64, color: '#123456', outlineColor: '#ff00AA',
    outline: 1.5, shadow: 3, bold: true, italic: true, alignment: 8, marginV: 24
  });
  assert.match(output, /Style: Default,Noto Sans 日本語,64,&H00563412,&H00563412,&H00AA00FF,&H80000000,-1,-1,0,0,100,100,0,0,1,1\.5,3,8,48,48,24,1\n/);
  assert.equal(output.match(/^Style: /gm).length, 1);
  for (const invalid of [{fontFamily: 'a\n[Events]'}, {fontFamily: 'A,B'}, {fontSize: Infinity},
    {alignment: 10}, {marginV: -1}, {shadow: '2'}, {color: '#FFF'}, {bold: 'false'}, null]) {
    assert.throws(() => serialize(sample, 'ass', invalid), {code: 'style'});
  }
});

test('ASS handles sub-centisecond cues, a carry to the next minute, and the time cap', () => {
  const values = [row(1, 2, 'x'), row(59996, 60116, 'y'), row(359999998, 359999999, 'z')];
  assert.deepEqual(parse(serialize(values, 'ass'), 'ass'),
    [row(0, 10, 'x'), row(60000, 60120, 'y'), row(359999980, 359999990, 'z')]);
});

test('syntax errors carry a one-based source line', () => {
  for (const [source, format, code, line] of [
    ['No header', 'vtt', 'header', 1],
    ['WEBVTT\n00:00.000 --> 00:02.000\nx', 'vtt', 'header', 2],
    ['1\r\n00:00:00,123 --> 00:00:00,123\r\nx', 'srt', 'range', 2],
    ['1\n00:00:05,100 --> 00:00:00,123\nx', 'srt', 'range', 2],
    ['00:60:00,000 --> 02:00:00,001\nx', 'srt', 'timing', 1],
    ['WEBVTT\n\nTest\n00:01.100 --> 00:02,201\ntext', 'vtt', 'timing', 4],
    ['1\n00:00:00,000 --> 00:00:01,000\n', 'srt', 'text', 2],
    ['00:00:00,000 --> 00:00:01,000\nx\n2\n00:00:01,000 --> 00:00:02,000\ny', 'srt', 'timing', 4],
    ['WEBVTT\n\n00:00.000 --> 00:01.000\nx\0', 'vtt', 'input', 4],
    ['[Events]\nFormat: Start, Text, End', 'ass', 'ass', 2],
    ['[Events]\nDialogue: missing', 'ass', 'ass', 2],
    [formatLine + assLine + '{\\p1}m 1 1 l 2 2', 'ass', 'ass', 3],
    [formatLine + assLine + '{bad', 'ass', 'ass', 3],
    ['[Events]\nFormat: Start, End, Text\nDialogue: 0:00:00.1,0:00:01.00,word', 'ass', 'timing', 3]
  ]) assert.throws(() => parse(source, format), {code, line});
});

test('invalid input, empty or unsafe cues and size limits are rejected', () => {
  assert.throws(() => parse(null, 'srt'), {code: 'input'});
  assert.throws(() => parse('WEBVTT\n', 'vtt'), {code: 'empty'});
  assert.throws(() => serialize([], 'srt'), {code: 'empty'});
  assert.throws(() => serialize(null, 'srt'), {code: 'input'});
  assert.throws(() => serialize([null], 'vtt'), {code: 'input'});
  assert.throws(() => serialize(sample, 'xml'), {code: 'format'});
  for (const t of ['\0', '\ud800', '  ', 'a\n\nb']) {
    assert.throws(() => serialize([row(0, 1000, t)], 'vtt'), {code: 'text'});
  }
  for (const t of [-1, 1.5, Infinity, NaN, '0', 1000]) {
    assert.throws(() => serialize([row(t, 1000, 'ok')], 'srt'), {code: 'range'});
  }
  assert.throws(() => parse('x'.repeat(8 * 1024 * 1024 + 1), 'srt'), {code: 'limit'});
  assert.throws(() => serialize([row(0, 1, 'x'.repeat(4097))], 'srt'), {code: 'limit'});
  const emoji = [row(0, 100, '😀'.repeat(4096))];
  assert.deepEqual(parse(serialize(emoji, 'srt'), 'srt'), emoji);
  assert.throws(() => serialize(Array(10001).fill(sample[0]), 'ass'), {code: 'limit'});
});

test('all application languages include the video module and subtitle messages', () => {
  const path = require('node:path');
  const locales = path.resolve(__dirname, '../locales');
  const read = name => JSON.parse(fs.readFileSync(path.join(locales,name),'utf8')).messages;
  const keys = Object.keys(read('en.json')).filter(key => key.startsWith('movies.') || key === 'moduleAccess.module.movies');
  assert.ok(keys.includes('movies.subtitles') && keys.includes('moduleAccess.module.movies'));
  for (const name of fs.readdirSync(locales).filter(file => file.endsWith('.json'))) {
    const messages = read(name);
    for (const key of keys) assert.ok(messages[key]?.trim(), name + ' ' + key);
  }
});

const key = (t, x, extra = {}) => ({t, x, y: 5000, scale: 100, rotation: 0, opacity: 100, ...extra});
const animated = (keys, easing = 'linear', start = 0, end = 2000) => ({
  ...row(start, end, 'Title'), motion: {layer: 7, easing, keys}
});
const dialogueLines = source => source.split('\n').filter(line => line.startsWith('Dialogue: '));

test('ASS animation writes a layered center anchor, clockwise rotation, scale and opacity', () => {
  const cue = animated([
    key(0, 1000, {opacity: 0}),
    key(10000, 8000, {y: 2000, scale: 120, rotation: 90, opacity: 50})
  ], 'linear', 12, 2014);
  cue.text = '{\\b1}Title,\nDialogue: injected';
  const output = serialize([cue], 'ass', {alignment: 8});
  assert.deepEqual(dialogueLines(output), [
    'Dialogue: 7,0:00:00.01,0:00:02.01,Default,,0,0,0,,' +
    '{\\an5\\move(192,540,1536,216)\\fscx100\\fscy100\\frz0\\alpha&HFF&' +
    '\\t(\\fscx120\\fscy120\\frz-90\\alpha&H80&)}\\{\\b1\\}Title,\\NDialogue: injected'
  ]);
  assert.deepEqual(parse(output, 'ass'), [cue]);
  for (const format of ['srt', 'vtt']) {
    assert.deepEqual(parse(serialize([cue], format), format), [row(12, 2014, cue.text)]);
  }
});

test('ASS holds poses outside the keyed interval and avoids subdividing still spans', () => {
  const single = animated([key(7000, 5000)], 'smooth');
  const held = animated([key(2500, 0), key(7500, 10000)]);
  const output = serialize([single, held], 'ass');
  const lines = dialogueLines(output);
  assert.equal(lines.length, 4);
  assert.ok(lines[0].includes('\\pos(960,540)'));
  assert.ok(lines[1].includes('\\pos(0,540)'));
  assert.ok(lines[2].includes('\\move(0,540,1920,540)'));
  assert.ok(lines[3].includes('\\pos(1920,540)'));
  assert.deepEqual(parse(output, 'ass'), [single, held]);
  const fade = animated([key(0, 5000, {opacity: 0}), key(2000, 5000),
    key(8000, 5000), key(10000, 5000, {opacity: 0})], 'smooth');
  assert.equal(dialogueLines(serialize([fade], 'ass')).length, 33);
});

test('ASS smoothstep segments cover every centisecond once and restore one editable cue offline', () => {
  const sandbox = {window: {}};
  for (const file of ['movie-subtitles.js', 'movie-motion.js']) {
    vm.runInNewContext(fs.readFileSync(require.resolve('../static/' + file), 'utf8'), sandbox);
  }
  const api = sandbox.window.ScriptNekoSubtitles;
  const cue = animated([key(0, 0), key(10000, 10000)], 'smooth', 1, 1603);
  const output = api.serialize([cue], 'ass');
  const lines = dialogueLines(output);
  assert.equal(lines.length, 16);
  assert.ok(lines[4].includes('\\move(300,540,')); // smoothstep(0.25) = 0.15625
  const fragments = parse(formatLine + lines.join('\n'), 'ass');
  for (const [i, fragment] of fragments.entries()) {
    assert.deepEqual(fragment, row(i * 100, (i + 1) * 100, cue.text));
  }
  assert.equal(JSON.stringify(api.parse(output.replace(/\n/g, '\r\n'), 'ass')), JSON.stringify([cue]));
});

test('ASS quantized key collisions never produce duplicate or zero-length events', () => {
  const keys = Array.from({length: 64}, (_, i) => key(Math.round(i * 10000 / 63), 100 * i));
  for (const duration of [1, 10, 30, 210]) {
    const cue = animated(keys, 'smooth', 0, duration);
    const output = serialize([cue], 'ass');
    const fragments = parse(formatLine + dialogueLines(output).join('\n'), 'ass');
    assert.equal(fragments.length, Math.ceil(duration / 10));
    for (const [i, fragment] of fragments.entries()) {
      assert.deepEqual(fragment, row(i * 10, (i + 1) * 10, cue.text));
    }
    assert.deepEqual(parse(output, 'ass'), [cue]);
  }
});

test('ASS cannot merge modified events or trust malformed animation comments', () => {
  const cue = animated([key(0, 0), key(5000, 5000), key(10000, 10000)]);
  const output = serialize([cue], 'ass');
  const fallback = [row(0, 1000, 'Title'), row(1000, 2000, 'Title')];
  for (const value of ['"layer":99', '"layer":100', '"layer":null', '"layer":', '"extra":1,"layer":7']) {
    assert.deepEqual(parse(output.replace('"layer":7', value), 'ass'), fallback);
  }
  const edited = output.replace(/Title\n$/, 'Revised\n');
  assert.deepEqual(parse(edited, 'ass'), [fallback[0], row(1000, 2000, 'Revised')]);
  const invalid = [null, {...cue.motion, layer: '7\nDialogue: '}, {...cue.motion, easing: 'other'},
    {...cue.motion, keys: [key(0, 0), key(0, 0)]}, {...cue.motion, keys: [key(0, 0, {opacity: 101})]}];
  for (const motion of invalid) {
    assert.throws(() => serialize([{...cue, motion}], 'ass'), {code: 'motion'});
  }
});

test('import and export share byte limits for Unicode subtitles and expanded ASS events', () => {
  const m = require('../static/movie-motion.js');
  const motion = m.preset('fade',m.initial());
  const text = '明天我們一起去海邊，然後到附近的城市喝杯咖啡，好嗎？';
  const cues = Array.from({length:1200},(_,i) => ({...row(i*3000,(i+1)*3000,text),motion}));
  const short = cues.slice(0,1000);
  const native = serialize(short,'ass');
  assert.ok(Buffer.byteLength(native) < 8 * 1024 * 1024);
  assert.deepEqual(parse(native,'ass'),short);
  assert.throws(() => serialize(cues,'ass'), e => e.code === 'limit' && e.bytes > e.limit);
  for (const format of ['srt','vtt','ass']) {
    const limit = (format === 'ass' ? 8 : 4) * 1024 * 1024;
    const rows = Array.from({length:limit / 16384},(_,i) => row(i*1000,(i+1)*1000,'😀'.repeat(4096)));
    assert.throws(() => serialize(rows,format), {code:'limit'});
    assert.throws(() => parse('ż'.repeat(limit/2 + 1),format), {code:'limit'});
  }
});

test('ASS enforces output limits after expanding long motion paths', () => {
  const keys = Array.from({length: 64}, (_, i) => key(Math.round(i * 10000 / 63), 100 * i));
  const cue = animated(keys, 'smooth', 0, 60000);
  cue.text = 'x'.repeat(4096);
  assert.throws(() => serialize([cue, cue, cue], 'ass'), {code: 'limit'});
});
