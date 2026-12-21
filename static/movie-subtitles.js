// SPDX-License-Identifier: GPL-3.0-only
/**
 * Offline plain-text subtitle interchange. Render cue.text with textContent.
 * Cue identifiers, positions, WebVTT metadata and original styles are discarded.
 * SRT and VTT retain literal angle brackets and escape them on export. Blank
 * lines within a cue are ambiguous in these two formats and are rejected.
 * ASS reads Dialogue events. It restores verified ScriptNeko motion blocks,
 * drops other overrides and comments, rejects vector drawings,
 * treats both break escapes as newlines, and exports one
 * 1920x1080 style. Times round to centiseconds with a minimum 10 ms duration.
 * Literal ASS escape sequences such as backslash + N cannot be exported
 * unambiguously. Escaped braces target libass-compatible players.
 */
(function (root) {
  'use strict';

  const maxBytes = format => (kind(format) === 'ass' ? 8 : 4) * 1024 * 1024;
  // Count UTF-8 bytes without allocating a second copy of an animated track.
  function utf8Size(value) {
    let bytes = 0;
    for (const char of value) {
      const code = char.codePointAt(0);
      bytes += code < 128 ? 1 : code < 2048 ? 2 : code < 65536 ? 3 : 4;
    }
    return bytes;
  }
  function checkSize(bytes, limit) {
    if (bytes > limit) throw Object.assign(new Error('Subtitle file size limit'), {code:'limit', bytes, limit});
    return bytes;
  }
  const MAX_CUES = 10000;
  const MAX_TEXT = 4096;
  const MAX_LINES = 300000;
  const MAX_TIME = 100 * 3600000 - 1;
  const CONTROLS = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]/u;
  const EVENTS = 'Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text';

  function fail(code, line) {
    const error = new Error('Invalid subtitles (' + code + ')');
    error.code = code;
    if (line != null) error.line = line;
    throw error;
  }

  function kind(format) {
    if (typeof format !== 'string') fail('format');
    const value = format.toLowerCase().replace(/^\./, '');
    if (!['srt', 'vtt', 'ass'].includes(value)) fail('format');
    return value;
  }

  function cue(start, end, text, line) {
    if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) ||
        start < 0 || end <= start || end > MAX_TIME) fail('range', line);
    if (typeof text !== 'string' || !text.trim() || CONTROLS.test(text)) fail('text', line);
    text = text.replace(/\r\n?/g, '\n');
    if (text.length > MAX_TEXT * 2 || Array.from(text).length > MAX_TEXT) fail('limit', line);
    return {start_ms: start, end_ms: end, text};
  }

  function ordered(rows) {
    if (!rows.length) fail('empty');
    return rows.sort((a, b) => a.start_ms - b.start_ms);
  }

  function time(value, format, line) {
    const pattern = format === 'ass' ? /^(\d{1,2}):([0-5]\d):([0-5]\d)\.(\d{2})$/ :
      format === 'srt' ? /^(\d{1,2}):([0-5]\d):([0-5]\d)[,.](\d{3})$/ :
        /^(?:(\d{2}):)?([0-5]\d):([0-5]\d)\.(\d{3})$/;
    const match = pattern.exec(value);
    if (!match) fail('timing', line);
    return Number(match[1] || 0) * 3600000 + Number(match[2]) * 60000 +
      Number(match[3]) * 1000 + Number(match[4]) * (format === 'ass' ? 10 : 1);
  }

  const entities = {amp: '&', lt: '<', gt: '>', nbsp: '\u00a0', lrm: '\u200e', rlm: '\u200f'};
  function parseBlocks(lines, format, rows) {
    const vtt = format === 'vtt';
    let pos = 0;
    if (vtt) {
      if (!/^WEBVTT(?:[ \t].*)?$/.test(lines[0]) || lines[0].includes('-->')) fail('header', 1);
      while (pos < lines.length && lines[pos].trim()) {
        if (lines[pos].includes('-->')) fail('header', pos + 1);
        pos++;
      }
    }
    while (pos < lines.length) {
      if (!lines[pos].trim()) { pos++; continue; }
      const start = pos;
      while (pos < lines.length && lines[pos].trim()) pos++;
      const first = lines[start].trim();
      if (vtt && /^(?:NOTE(?:[ \t].*)?|STYLE|REGION)$/.test(first)) continue;
      const id = vtt ? !first.includes('-->') : /^\d+$/.test(first);
      const at = start + Number(id);
      if (at >= pos) fail('timing', start + 1);
      const timing = /^(\S+)[ \t]+-->[ \t]+(\S+)(?:[ \t]+(.*))?$/.exec(lines[at].trim());
      if (!timing || (timing[3] && (!vtt || timing[3].includes('-->')))) fail('timing', at + 1);
      const from = time(timing[1], format, at + 1);
      const to = time(timing[2], format, at + 1);
      for (let i = at + 1; i < pos; i++) {
        if (lines[i].includes('-->') && (vtt || /^\s*\d+:\d+:\d+[,.]\d+\s+-->/.test(lines[i]))) {
          fail('timing', i + 1);
        }
      }
      const text = lines.slice(at + 1, pos).join('\n')
        .replace(/&(amp|lt|gt|nbsp|lrm|rlm);/g, (_, key) => entities[key]);
      if (rows.length >= MAX_CUES) fail('limit', at + 1);
      rows.push(cue(from, to, text, at + 1));
    }
  }

  function dialogueText(raw, line) {
    let result = '';
    for (let i = 0; i < raw.length; i++) {
      if (raw[i] === '{') {
        const end = raw.indexOf('}', i + 1);
        if (end < 0) fail('ass', line);
        const block = raw.slice(i + 1, end);
        if (block.includes('{') || /\\p\s*[1-9]/i.test(block)) fail('ass', line);
        i = end;
      } else if (raw[i] === '\\' && /[Nnh{}]/.test(raw[i + 1] || '')) {
        const escape = raw[++i];
        result += escape === 'h' ? '\u00a0' : /[Nn]/.test(escape) ? '\n' : escape;
      } else {
        result += raw[i];
      }
    }
    return result;
  }

  function parseAss(lines, rows) {
    let events = false, found = false;
    let columns = EVENTS.toLowerCase().split(', ');
    for (let i = 0; i < lines.length; i++) {
      const row = lines[i].trimStart();
      if (!row || row.startsWith(';')) continue;
      if (row.startsWith('[')) {
        events = row.trim().toLowerCase() === '[events]';
        if (events) found = true;
        continue;
      }
      if (!events) continue;
      const colon = row.indexOf(':');
      if (colon < 0) fail('ass', i + 1);
      const tag = row.slice(0, colon).trim().toLowerCase();
      const value = row.slice(colon + 1).trimStart();
      if (tag === 'format') {
        if (value.length > 1024) fail('ass', i + 1);
        columns = value.toLowerCase().split(',').map(s => s.trim());
        if (!columns.includes('start') || !columns.includes('end') ||
            columns[columns.length - 1] !== 'text' || columns.includes('') ||
            new Set(columns).size !== columns.length) fail('ass', i + 1);
      } else if (tag === 'comment' && columns.join(', ') === EVENTS.toLowerCase()) {
        i = restoreMotion(lines, i, rows);
      } else if (tag === 'dialogue') {
        const fields = [];
        let begin = 0;
        for (let j = 1; j < columns.length; j++) {
          const comma = value.indexOf(',', begin);
          if (comma < 0) fail('ass', i + 1);
          fields.push(value.slice(begin, comma).trim());
          begin = comma + 1;
        }
        const start = time(fields[columns.indexOf('start')], 'ass', i + 1);
        const end = time(fields[columns.indexOf('end')], 'ass', i + 1);
        if (rows.length >= MAX_CUES) fail('limit', i + 1);
        rows.push(cue(start, end, dialogueText(value.slice(begin), i + 1), i + 1));
      }
    }
    if (!found) fail('header', 1);
  }

  function parse(text, format) {
    format = kind(format);
    if (typeof text !== 'string') fail('input');
    const limit = maxBytes(format);
    checkSize(text.length, limit);
    checkSize(utf8Size(text), limit);
    const lines = text.replace(/^\uFEFF/, '').split(/\r\n?|\n/, MAX_LINES + 1);
    if (lines.length > MAX_LINES) fail('limit');
    for (let i = 0; i < lines.length; i++) {
      if (CONTROLS.test(lines[i])) fail('input', i + 1);
    }
    const rows = [];
    if (format === 'ass') parseAss(lines, rows);
    else parseBlocks(lines, format, rows);
    return ordered(rows);
  }

  function styleHeader(style = {}) {
    if (style === null || typeof style !== 'object' || Array.isArray(style)) fail('style');
    const {
      fontFamily = 'Arial', fontSize = 48, color = '#FFFFFF', outlineColor = '#000000',
      outline = 2, shadow = 0, bold = false, italic = false, alignment = 2, marginV = 48
    } = style;
    function colorCode(value) {
      if (typeof value !== 'string' || !/^#[0-9a-f]{6}$/i.test(value)) fail('style');
      return '&H00' + (value.slice(5) + value.slice(3, 5) + value.slice(1, 3)).toUpperCase();
    }
    if (typeof fontFamily !== 'string' || !/^[\p{L}\p{M}\p{N} ._()+-]{1,80}$/u.test(fontFamily) ||
        !fontFamily.trim() || typeof bold !== 'boolean' || typeof italic !== 'boolean' ||
        !Number.isFinite(fontSize) || fontSize < 1 || fontSize > 500 ||
        ![outline, shadow].every(n => Number.isFinite(n) && n >= 0 && n <= 100) ||
        !Number.isInteger(alignment) || alignment < 1 || alignment > 9 ||
        !Number.isInteger(marginV) || marginV < 0 || marginV > 1080) fail('style');
    const foreground = colorCode(color);
    return [
      '[Script Info]', 'ScriptType: v4.00+', 'PlayResX: 1920', 'PlayResY: 1080',
      'ScaledBorderAndShadow: yes', 'WrapStyle: 0', '', '[V4+ Styles]',
      'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
      'Style: ' + ['Default', fontFamily.trim(), fontSize, foreground, foreground,
        colorCode(outlineColor), '&H80000000', bold ? -1 : 0, italic ? -1 : 0, 0, 0,
        100, 100, 0, 0, 1, outline, shadow, alignment, 48, 48, marginV, 1].join(','),
      '', '[Events]', 'Format: ' + EVENTS, ''
    ].join('\n');
  }

  function stamp(ms, format) {
    const pad = n => String(n).padStart(2, '0');
    const hours = Math.floor(ms / 3600000);
    const base = (format === 'ass' ? hours : pad(hours)) + ':' +
      pad(Math.floor(ms / 60000) % 60) + ':' + pad(Math.floor(ms / 1000) % 60);
    return base + (format === 'srt' ? ',' : '.') +
      (format === 'ass' ? pad((ms % 1000) / 10) : String(ms % 1000).padStart(3, '0'));
  }

  function motionAPI() {
    return root?.ScriptNekoMotion || (typeof module !== 'undefined' && module.exports ?
      require('./movie-motion.js') : undefined);
  }

  function assText(text) {
    if (/\\[Nnh]/.test(text)) fail('text');
    return text.replace(/[{}]/g, '\\$&').replace(/\n/g, '\\N').replace(/\u00a0/g, '\\h');
  }

  function animationTags(a, b) {
    const decimal = n => Math.round(n * 1000) / 1000;
    const point = p => [decimal(p.x * 1920 / 10000), decimal(p.y * 1080 / 10000)].join(',');
    const from = point(a), to = point(b);
    const placement = from === to ? '\\pos(' + from + ')' : '\\move(' + from + ',' + to + ')';
    function appearance(p) {
      // ASS Z angles are counterclockwise and alpha measures transparency.
      const scale = decimal(p.scale);
      const alpha = Math.round((100 - p.opacity) * 255 / 100).toString(16).padStart(2, '0').toUpperCase();
      return '\\fscx' + scale + '\\fscy' + scale + '\\frz' + decimal(-p.rotation) + '\\alpha&H' + alpha + '&';
    }
    const initial = appearance(a), final = appearance(b);
    return '{\\an5' + placement + initial + (initial === final ? '' : '\\t(' + final + ')') + '}';
  }

  // ASS supports one constant-speed move per event. Quantize shared boundaries
  // once so adjacent pieces cannot gap, overlap or have zero duration.
  function* assEvents(row) {
    const text = assText(row.text);
    const start = Math.min(Math.round(row.start_ms / 10) * 10, MAX_TIME - 19);
    const end = Math.max(start + 10, Math.min(Math.round(row.end_ms / 10) * 10, MAX_TIME - 9));
    const interval = (a, b) => stamp(a, 'ass') + ',' + stamp(b, 'ass');
    if (!row.motion) {
      yield 'Dialogue: 0,' + interval(start, end) + ',Default,,0,0,0,,' + text;
      return;
    }
    const {motion} = row;
    const {sample} = motionAPI();
    // Store only the editable coordinates and original millisecond timing.
    // The following standard Dialogue events play without ScriptNeko.
    const metadata = JSON.stringify([row.start_ms, row.end_ms, motion]);
    yield 'Comment: 0,' + interval(start, end) + ',Default,ScriptNekoMotion1,0,0,0,,' + metadata;
    const ticks = (end - start) / 10;
    const anchors = new Map([[0, 0]]);
    if (motion.keys.length > 1) {
      for (const {t} of motion.keys) {
        const tick = Math.round(t * ticks / 10000);
        if (tick > 0 && tick < ticks) anchors.set(tick, t);
      }
    }
    anchors.set(ticks, 10000);
    let previousTick = 0, previousTime = 0, at = start;
    let before = sample(motion, 0);
    for (const [tick, t] of anchors) {
      if (!tick) continue;
      const endpoint = sample(motion, t);
      const moving = Object.keys(before).some(field => before[field] !== endpoint[field]);
      const steps = motion.easing === 'smooth' && moving ? Math.min(16, tick - previousTick) : 1;
      for (let i = 1; i <= steps; i++) {
        const offset = Math.round(i * (tick - previousTick) / steps);
        const until = start + (previousTick + offset) * 10;
        const after = i === steps ? endpoint :
          sample(motion, previousTime + (t - previousTime) * offset / (tick - previousTick));
        yield 'Dialogue: ' + motion.layer + ',' + interval(at, until) + ',Default,,0,0,0,,' +
          animationTags(before, after) + text;
        before = after;
        at = until;
      }
      previousTick = tick;
      previousTime = t;
    }
  }

  // Comments are untrusted. Regenerate and compare every line before merging,
  // so stale or forged metadata cannot erase externally edited dialogue.
  function restoreMotion(lines, index, rows) {
    const marker = ',Default,ScriptNekoMotion1,0,0,0,,';
    const comment = lines[index];
    if (comment.length > 8192 || !comment.includes(marker)) return index;
    let data;
    try { data = JSON.parse(comment.slice(comment.indexOf(marker) + marker.length)); }
    catch { return index; }
    if (!Array.isArray(data) || data.length !== 3 || !motionAPI()?.valid(data[2])) return index;
    const first = lines[index + 1] || '';
    if (first.length > MAX_TEXT * 4 + 512 || !first.startsWith('Dialogue: ')) return index;
    const end = first.indexOf('}');
    if (end < 0) return index;
    let restored, cursor = index;
    try {
      restored = cue(data[0], data[1], dialogueText(first.slice(end + 1), index + 2), index + 2);
      restored.motion = data[2];
      for (const event of assEvents(restored)) {
        if (lines[cursor++] !== event) return index;
      }
    } catch { return index; }
    if (rows.length >= MAX_CUES) fail('limit', index + 1);
    rows.push(restored);
    return cursor - 1;
  }

  function serialize(cues, format, style) {
    format = kind(format);
    if (!Array.isArray(cues)) fail('input');
    if (cues.length > MAX_CUES) fail('limit');
    const limit = maxBytes(format);
    let budget = 0;
    const rows = [];
    for (const row of cues) {
      if (!row || typeof row !== 'object') fail('input');
      const value = cue(row.start_ms, row.end_ms, row.text);
      if (format === 'ass' && row.motion !== undefined) {
        if (!motionAPI()?.valid(row.motion)) fail('motion');
        value.motion = row.motion;
      }
      budget = checkSize(budget + utf8Size(value.text), limit);
      rows.push(value);
    }
    const header = format === 'ass' ? styleHeader(style) : format === 'vtt' ? 'WEBVTT\n\n' : '';
    const out = [header];
    let size = utf8Size(header), lines = header.split('\n').length;
    function append(block, count) {
      size = checkSize(size + utf8Size(block), limit);
      lines += count;
      if (lines > MAX_LINES) fail('limit');
      out.push(block);
    }
    for (const [index, row] of ordered(rows).entries()) {
      if (format === 'ass') {
        for (const event of assEvents(row)) append(event + '\n', 1);
      } else {
        const parts = row.text.split('\n');
        if (parts.some(part => !part.trim())) fail('text');
        const text = row.text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        const block = (format === 'srt' ? String(index + 1) + '\n' : '') +
          stamp(row.start_ms, format) + ' --> ' + stamp(row.end_ms, format) + '\n' + text + '\n\n';
        append(block, parts.length + (format === 'srt' ? 3 : 2));
      }
    }
    return out.join('');
  }

  const api = Object.freeze({parse, serialize, maxBytes});
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.ScriptNekoSubtitles = api;
})(typeof window !== 'undefined' ? window : null);
