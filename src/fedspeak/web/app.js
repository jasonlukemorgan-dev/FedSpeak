/* FedSpeak static page. Reads window.FEDSPEAK_DATA (data.js, written by `fedspeak export`).
 * Ported from the claude.ai mockup (2026-11-21). No framework: state lives in `state`, render() redraws
 * the page from it, and clicks are handled by one delegated listener reading data-act attributes.
 * Every number comes from the export; this file only draws. null means "no mentions": a gap, never zero.
 * Keywords, measures and event kinds all come from the data, so nothing here names one.
 */
(function () {
  'use strict';

  var D = window.FEDSPEAK_DATA;
  var app = document.getElementById('app');
  if (!D) {
    app.innerHTML = '<p class="state error">No data found. Run <code>uv run fedspeak</code> (or <code>uv run fedspeak export</code> after a run) and open output/site/index.html.</p>';
    return;
  }

  var PALETTE = ['#7C3AED', '#C2410C', '#1D4ED8', '#0F766E', '#BE185D', '#4D7C0F', '#0369A1', '#A21CAF'];
  var CHART_HEIGHT = 360;
  var ES_HEIGHT = 260;
  var ES_MIN_EPISODES = 2;  // the event average is drawn only where this many episodes have a value
  var Z_RANGE = 3;          // heatmap colour saturates at |z| = 3
  var NEUTRAL = [241, 239, 234], HOT = [194, 65, 12], COLD = [29, 78, 216];
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var LONG_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  var CONTEXT_WORDS = { clause: 'the clause around each mention', sentence: 'the sentence around each mention', window: 'a window of words around each mention' };

  var S = D.settings;
  var kws = D.keywords;
  var M = D.meetings.length;
  var measures = D.measures;
  var toneMeasures = measures.filter(function (m) { return m.tone; });
  var kinds = D.event_kinds.filter(function (k) { return D.events.some(function (e) { return e.kind === k.id; }); });

  // ---------- helpers ----------
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function mix(a, b, t) {
    var k = Math.max(0, Math.min(1, t));
    return 'rgb(' + a.map(function (v, i) { return Math.round(v + (b[i] - v) * k); }).join(',') + ')';
  }
  function zColor(z) { return z == null ? '#E6E3DC' : z >= 0 ? mix(NEUTRAL, HOT, z / Z_RANGE) : mix(NEUTRAL, COLD, -z / Z_RANGE); }
  function zText(z) { return z != null && Math.abs(z) / Z_RANGE > 0.55 ? '#FFFFFF' : '#17171B'; }
  function signed(x, d) {
    if (x == null) return 'n/a';
    var s = Math.abs(x).toFixed(d);
    if (+s === 0) return s;
    return (x > 0 ? '+' : '−') + s;
  }
  function plain(x, d) { return x == null ? 'n/a' : x.toFixed(d); }
  function parse(d) { var p = d.split('-'); return Date.UTC(+p[0], +p[1] - 1, +p[2]); }
  function shortDate(d) { var p = d.split('-'); return MONTHS[+p[1] - 1] + ' ' + p[0]; }
  function longDate(d) { var p = d.split('-'); return (+p[2]) + ' ' + LONG_MONTHS[+p[1] - 1] + ' ' + p[0]; }
  function niceStep(x) {
    var p = Math.pow(10, Math.floor(Math.log10(x)));
    var f = x / p;
    return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
  }
  function linePath(vals, xs, yOf, connect) {
    var d = '', pen = false;
    for (var i = 0; i < vals.length; i++) {
      var v = vals[i];
      if (v == null) { if (!connect) pen = false; continue; }
      d += (pen ? 'L' : 'M') + xs[i].toFixed(1) + ' ' + yOf(v).toFixed(1);
      pen = true;
    }
    return d;
  }
  function bandPath(lo, hi, xs, yOf) {
    var d = '', run = [];
    function flush() {
      if (!run.length) return;
      var pad = run.length === 1 ? 1.5 : 0;
      d += 'M' + run.map(function (i, k) { return (xs[i] - (k === 0 ? pad : 0)).toFixed(1) + ' ' + yOf(hi[i]).toFixed(1); }).join('L');
      d += 'L' + run.slice().reverse().map(function (i, k) { return (xs[i] + (k === 0 ? pad : 0)).toFixed(1) + ' ' + yOf(lo[i]).toFixed(1); }).join('L') + 'Z';
      run = [];
    }
    for (var i = 0; i < lo.length; i++) { if (lo[i] == null || hi[i] == null) flush(); else run.push(i); }
    flush();
    return d;
  }
  function yAxis(lo, hi, height, signedLabels) {
    var step = niceStep((hi - lo) / 4);
    var yOf = function (v) { return (1 - (v - lo) / (hi - lo)) * height; };
    var grid = [];
    for (var v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
      var isZero = Math.abs(v) < step / 1000;
      grid.push({ top: yOf(v), zero: isZero && signedLabels,
        label: signedLabels ? signed(isZero ? 0 : v, step < 0.1 ? 2 : 1) : plain(v, step < 1 ? 1 : 0) });
    }
    return { yOf: yOf, grid: grid };
  }
  function gridHtml(grid) {
    return grid.map(function (g) { return '<div class="gridline' + (g.zero ? ' zero' : '') + '" style="top:' + g.top.toFixed(1) + 'px"></div>'; }).join('');
  }
  function yLabelsHtml(grid) {
    return grid.map(function (g) { return '<span class="ylab" aria-hidden="true" style="top:' + (g.top - 8).toFixed(1) + 'px">' + esc(g.label) + '</span>'; }).join('');
  }
  function svg(width, height, inner) {
    return '<svg aria-hidden="true" width="' + width + '" height="' + height + '">' + inner + '</svg>';
  }
  function colorOf(i) { return PALETTE[i % PALETTE.length]; }
  function measureById(id) { return measures.find(function (m) { return m.id === id; }); }
  function scoreClass(v) { return v == null ? 'neu' : v < -0.05 ? 'neg' : v > 0.05 ? 'pos' : 'neu'; }

  // ---------- state ----------
  var state = {
    sel: M - 1, focus: 0, measure: measures[0].id, others: true, cw: 860,
    shown: {}, esKind: kinds.length ? kinds[0].id : null, esHi: null
  };
  kinds.forEach(function (k) { state.shown[k.id] = true; });

  function readHash() {
    var h = new URLSearchParams(location.hash.slice(1));
    var k = kws.indexOf(h.get('k'));
    if (k >= 0) state.focus = k;
    if (measureById(h.get('m'))) state.measure = h.get('m');
    var i = D.meetings.findIndex(function (m) { return m.d === h.get('d'); });
    if (i >= 0) state.sel = i;
  }
  function writeHash() {
    var h = 'k=' + encodeURIComponent(kws[state.focus]) + '&m=' + state.measure + '&d=' + D.meetings[state.sel].d;
    if (location.hash.slice(1) !== h) history.replaceState(null, '', '#' + h);
  }

  // ---------- sections ----------
  function controlsHtml() {
    var chips = kws.map(function (kw, i) {
      var on = i === state.focus;
      return '<button type="button" class="chip" data-act="focus" data-i="' + i + '" data-key="chip-' + i + '" aria-pressed="' + on + '"' +
        (on ? ' style="background:' + colorOf(i) + ';border-color:' + colorOf(i) + '"' : '') + '>' +
        '<span class="dot" aria-hidden="true" style="background:' + (on ? '#FFFFFF' : colorOf(i)) + '"></span>' + esc(kw) + '</button>';
    }).join('');
    var ms = measures.map(function (m) {
      return '<button type="button" data-act="measure" data-id="' + m.id + '" data-key="m-' + m.id + '" aria-pressed="' + (m.id === state.measure) + '">' + esc(m.label) + '</button>';
    }).join('') + D.missing_measures.map(function (m) {
      return '<button type="button" disabled title="Not in this run">' + esc(m.label) + ' (not run)</button>';
    }).join('');
    return '<section class="controls" aria-label="Controls">' +
      '<div class="field"><span class="label">Keyword</span><div class="chips">' + chips + '</div></div>' +
      '<div class="field"><span class="label">Measure</span><div class="seg" role="group" aria-label="Measure">' + ms + '</div></div>' +
      '<label class="check" style="align-self:flex-end"><input type="checkbox" data-act="others" data-key="others"' + (state.others ? ' checked' : '') + '>Show other keywords</label>' +
      '</section>';
  }

  function timelineHtml(ctx) {
    var cw = state.cw, H = CHART_HEIGHT;
    var measure = ctx.measure, isTone = measure.tone, focusKw = kws[state.focus];
    var ser = function (kw) { return D.series[kw][measure.id]; };
    var lo = 0, hi = 0;
    var take = function (arr) { arr.forEach(function (v) { if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }); };
    take(ser(focusKw).value);
    if (state.others) kws.forEach(function (kw, i) { if (i !== state.focus) take(ser(kw).trend); });
    if (isTone) { var pad = (hi - lo) * 0.08 || 0.1; lo = Math.max(-1, lo - pad); hi = Math.min(1, hi + pad); }
    else hi = hi * 1.05 || 1;
    var ax = yAxis(lo, hi, H, isTone), yOf = ax.yOf, xs = ctx.xs;

    var focusSer = ser(focusKw);
    var color = colorOf(state.focus);
    var others = state.others ? kws.map(function (kw, i) {
      return i === state.focus ? '' : '<path d="' + linePath(ser(kw).trend, xs, yOf, true) + '" fill="none" stroke="' + colorOf(i) + '" stroke-width="1.5" opacity="0.35" stroke-linejoin="round"/>';
    }).join('') : '';
    var band = isTone ? '<path d="' + bandPath(focusSer.trend_ci_low, focusSer.trend_ci_high, xs, yOf) + '" fill="' + color + '" opacity="0.14"/>' : '';
    var focusLines = band +
      '<path d="' + linePath(focusSer.value, xs, yOf, false) + '" fill="none" stroke="' + color + '" stroke-width="1" opacity="0.45" stroke-linejoin="round"/>' +
      '<path d="' + linePath(focusSer.trend, xs, yOf, true) + '" fill="none" stroke="' + color + '" stroke-width="2.75" stroke-linejoin="round" stroke-linecap="round"/>';

    var spans = D.events.filter(function (e) { return e.e && state.shown[e.kind]; }).map(function (e) {
      var l = ctx.xOfDate(e.d), r = ctx.xOfDate(e.e);
      return { label: e.label, left: l, width: Math.max(3, r - l) };
    }).filter(function (e) { return e.left < cw && e.left + e.width > 0; });
    var marks = D.events.filter(function (e) { return !e.e && state.shown[e.kind]; }).map(function (e) {
      var k = D.event_kinds.find(function (x) { return x.id === e.kind; });
      return '<span class="glyph" aria-hidden="true" title="' + esc(e.label) + '" style="left:' + xs[e.i].toFixed(1) + 'px;color:' + (k.glyph === '▲' ? '#9A3412' : '#1E3A8A') + '">' + esc(k.glyph) + '</span>';
    }).join('');

    var sel = state.sel, selVal = focusSer.value[sel], cx = xs[sel];
    var tip = shortDate(D.meetings[sel].d) + ' · ' + (selVal == null ? 'no mentions' : isTone ? signed(selVal, 2) : plain(selVal, 2));
    var tipShift = cx > cw - 110 ? 'translateX(calc(-100% - 6px))' : cx < 110 ? 'translateX(6px)' : 'translateX(-50%)';

    var legendBits = ['Thin line: each meeting', 'bold: ' + S.trend_window + '-meeting trend' + (isTone ? ', every mention pooled' : '')];
    if (isTone) legendBits.push('band: ' + Math.round(S.ci_level * 100) + '% interval on the trend');
    kinds.forEach(function (k) { if (state.shown[k.id]) legendBits.push((k.glyph ? k.glyph + ' ' : 'shaded: ') + k.legend); });
    legendBits.push('click to pick a meeting');

    var toggles = kinds.map(function (k) {
      return '<label class="check"><input type="checkbox" data-act="shown" data-id="' + k.id + '" data-key="shown-' + k.id + '"' + (state.shown[k.id] ? ' checked' : '') + '>' + esc(k.label) + '</label>';
    }).join('');

    return '<section class="card" aria-label="Timeline">' +
      '<div class="card-head"><div><h2>' + esc(measure.title) + ': ' + esc(focusKw) + '</h2><p class="note">' + esc(measure.unit) + '</p></div>' +
      '<p class="legend">' + esc(legendBits.join(' · ')) + '</p></div>' +
      (kinds.length ? '<div class="checks" role="group" aria-label="Events drawn on the timeline">' + toggles + '</div>' : '') +
      '<div class="chart">' +
        '<div class="strip" aria-hidden="true">' + spans.map(function (e) { return '<span style="left:' + e.left.toFixed(1) + 'px">' + esc(e.label) + '</span>'; }).join('') + '</div>' +
        '<div class="plot" data-plot style="height:' + H + 'px">' +
          spans.map(function (e) { return '<div class="shade" aria-hidden="true" style="left:' + e.left.toFixed(1) + 'px;width:' + e.width.toFixed(1) + 'px"></div>'; }).join('') +
          gridHtml(ax.grid) +
          svg(cw, H, others + focusLines) +
          '<div class="cursor" aria-hidden="true" style="left:' + cx.toFixed(1) + 'px"></div>' +
          (selVal == null ? '' : '<div class="marker" aria-hidden="true" style="left:' + cx.toFixed(1) + 'px;top:' + yOf(selVal).toFixed(1) + 'px;background:' + color + ';box-shadow:0 0 0 1px ' + color + '"></div>') +
          '<div class="tip" aria-hidden="true" style="left:' + cx.toFixed(1) + 'px;transform:' + tipShift + '">' + esc(tip) + '</div>' +
          marks +
          '<button type="button" class="hit" data-act="pick" data-key="plot" aria-label="Timeline. Click to pick the nearest meeting; left and right arrow keys step through meetings. Selected: ' + esc(tip) + '"></button>' +
        '</div>' +
        yLabelsHtml(ax.grid) +
        '<div class="xaxis" aria-hidden="true">' + ctx.years.map(function (y) { return '<span style="left:' + y.left.toFixed(1) + 'px;transform:translateX(-50%)">' + y.label + '</span>'; }).join('') + '</div>' +
      '</div></section>';
  }

  function eventsHtml(ctx) {
    if (!kinds.length) return '';
    var cw = state.cw, measure = ctx.measure, isTone = measure.tone, focusKw = kws[state.focus], color = colorOf(state.focus);
    var before = S.event_before, after = S.event_after, offs = S.event_offsets;
    var xOfOff = function (o) { return (o + before) / (before + after) * cw; };
    var offXs = offs.map(xOfOff);
    var esData = ((D.event_study[focusKw] || {})[measure.id]) || {};
    var kind = D.event_kinds.find(function (k) { return k.id === state.esKind; });
    var kindWord = kind.label.toLowerCase();
    var episodes = D.events.filter(function (e) { return e.kind === state.esKind; });
    var withData = episodes.filter(function (e) {
      var x = esData[e.label];
      return x && x.baseline != null && x.change.some(function (v) { return v != null; });
    });
    var avg = offs.map(function (_, j) {
      var sum = 0, n = 0;
      withData.forEach(function (e) { var v = esData[e.label].change[j]; if (v != null) { sum += v; n++; } });
      return n >= ES_MIN_EPISODES ? sum / n : null;
    });
    var lo = 0, hi = 0;
    withData.forEach(function (e) { esData[e.label].change.forEach(function (v) { if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }); });
    var pad = (hi - lo) * 0.08 || (isTone ? 0.1 : 0.5);
    var ax = yAxis(lo - pad, hi + pad, ES_HEIGHT, true);
    var hiLabel = withData.some(function (e) { return e.label === state.esHi; }) ? state.esHi : null;
    var lines = withData.map(function (e) {
      var on = e.label === hiLabel;
      return { on: on, html: '<path d="' + linePath(esData[e.label].change, offXs, ax.yOf, false) + '" fill="none" stroke="' + (on ? '#17171B' : color) +
        '" stroke-width="' + (on ? 2.25 : 1.25) + '" opacity="' + (hiLabel ? (on ? 1 : 0.18) : 0.4) + '" stroke-linejoin="round" stroke-linecap="round"/>' };
    }).sort(function (a, b) { return a.on - b.on; }).map(function (l) { return l.html; }).join('');
    var avgPath = '<path d="' + linePath(avg, offXs, ax.yOf, false) + '" fill="none" stroke="' + color + '" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>';
    var zeroX = xOfOff(0);
    var ticks = offs.filter(function (o) { return o % 4 === 0; }).map(function (o) {
      var shift = o === -before ? 'none' : o === after ? 'translateX(-100%)' : 'translateX(-50%)';
      return '<span style="left:' + xOfOff(o).toFixed(1) + 'px;transform:' + shift + ';color:' + (o === 0 ? '#17171B' : '#55555F') + '">' + (o === 0 ? 'event' : signed(o, 0)) + '</span>';
    }).join('');
    var kindButtons = kinds.map(function (k) {
      return '<button type="button" data-act="esKind" data-id="' + k.id + '" data-key="es-' + k.id + '" aria-pressed="' + (k.id === state.esKind) + '">' + esc(k.label) + '</button>';
    }).join('');
    var epButtons = episodes.map(function (e) {
      var x = esData[e.label], usable = withData.indexOf(e) >= 0, on = e.label === hiLabel;
      var where = e.lag === 0 ? 'at the ' + longDate(D.meetings[e.i].d) + ' meeting'
        : 'pinned to the ' + longDate(D.meetings[e.i].d) + ' meeting (' + Math.abs(e.lag) + (Math.abs(e.lag) === 1 ? ' day' : ' days') + (e.lag < 0 ? ' before' : ' after') + ')';
      var title = e.label + ', ' + longDate(e.d) + ', ' + where + (usable ? '' : '. Too few meetings with mentions before it to set a baseline (' + (x ? x.base_n : 0) + ' of ' + before + ').');
      return '<button type="button" class="episode' + (usable ? '' : ' off') + '" data-act="episode" data-label="' + esc(e.label) + '" data-key="ep-' + esc(e.label) + '" aria-pressed="' + on + '" title="' + esc(title) + '">' +
        esc(e.label) + '<span class="mono">' + (usable ? shortDate(e.d) : 'no baseline') + '</span></button>';
    }).join('');
    var empty = withData.length === 0 ? (episodes.length === 0 ? 'No ' + kindWord + ' in the analysed meetings.'
      : 'No episode has mentions of “' + focusKw + '” in enough of the ' + before + ' meetings before it to set a baseline.') : '';
    var unit = 'Change in ' + measure.title.toLowerCase() + ' from each episode’s own average over the ' + before + ' meetings before it';
    var note = 'Each thin line is one episode, ' + withData.length + ' of ' + episodes.length + ' ' + kindWord + ' with a baseline. Time counts meetings, not months; the event sits at the first meeting on or after its date. ' +
      'Bold: the plain average across episodes, drawn where at least ' + ES_MIN_EPISODES + ' have a value. ' +
      (isTone ? 'Tone baselines pool every mention in the ' + before + ' meetings. ' : '') +
      'A baseline needs a value in at least ' + S.event_min_baseline + ' of those meetings. Gaps are meetings without mentions. Click an episode to pick it out and open its event meeting.';

    return '<section class="card" aria-label="Around events">' +
      '<div class="card-head"><div><h2>Around events: ' + esc(focusKw) + '</h2><p class="note">' + esc(unit) + '</p></div>' +
      '<div class="seg" role="group" aria-label="Episode type" style="align-self:flex-end">' + kindButtons + '</div></div>' +
      '<div class="chart">' +
        '<div class="strip" aria-hidden="true" style="right:auto;width:' + zeroX.toFixed(1) + 'px"><span style="left:0">baseline: ' + before + ' meetings before</span></div>' +
        '<div class="plot" style="height:' + ES_HEIGHT + 'px">' +
          '<div class="shade base" aria-hidden="true" style="width:' + zeroX.toFixed(1) + 'px"></div>' +
          gridHtml(ax.grid) +
          '<div class="cursor" aria-hidden="true" style="left:' + zeroX.toFixed(1) + 'px"></div>' +
          svg(cw, ES_HEIGHT, lines + avgPath) +
          (empty ? '<div class="empty">' + esc(empty) + '</div>' : '') +
        '</div>' +
        yLabelsHtml(ax.grid) +
        '<div class="xaxis" aria-hidden="true">' + ticks + '</div>' +
      '</div>' +
      '<div class="episodes">' + epButtons + '</div>' +
      '<p class="small-note">' + esc(note) + '</p></section>';
  }

  function heatHtml(ctx) {
    var measure = ctx.measure;
    var rows = kws.map(function (kw, i) {
      var z = D.series[kw][measure.id].zscore;
      var cells = z.map(function (v, j) {
        return '<button type="button" class="cell" data-act="cell" data-i="' + i + '" data-j="' + j + '" data-key="cell-' + i + '-' + j + '" aria-label="' +
          esc(kw + ', ' + D.meetings[j].d + ', z ' + (v == null ? 'not available' : signed(v, 1))) + '" style="background:' + zColor(v) +
          (j === state.sel ? ';box-shadow:inset 0 0 0 2px #17171B' : '') + '"></button>';
      }).join('');
      return '<div class="heat-row"><span class="heat-name" style="font-weight:' + (i === state.focus ? 600 : 400) + '"><span class="dot small" aria-hidden="true" style="background:' + colorOf(i) + '"></span>' + esc(kw) + '</span><div class="cells">' + cells + '</div></div>';
    }).join('');
    var ranked = [];
    kws.forEach(function (kw, i) { D.series[kw][measure.id].zscore.forEach(function (v, j) { if (v != null) ranked.push({ v: v, i: i, j: j }); }); });
    ranked.sort(function (a, b) { return Math.abs(b.v) - Math.abs(a.v); });
    var unusual = ranked.slice(0, 8).map(function (r) {
      return '<button type="button" class="row-btn" data-act="cell" data-i="' + r.i + '" data-j="' + r.j + '" data-key="u-' + r.i + '-' + r.j + '">' +
        '<span class="mono">' + D.meetings[r.j].d + '</span><span class="kw"><span class="dot small" aria-hidden="true" style="background:' + colorOf(r.i) + '"></span>' + esc(kws[r.i]) + '</span>' +
        '<span class="pill" style="background:' + zColor(r.v) + ';color:' + zText(r.v) + '">z ' + signed(r.v, 1) + '</span></button>';
    }).join('');
    return '<section class="card" aria-label="Unusual meetings">' +
      '<div class="card-head"><div><h2>How unusual was each meeting?</h2><p class="note">' + esc(measure.label) + ': z-score against the previous ' + S.z_window + ' meetings, current meeting excluded.</p></div>' +
      '<div class="heat-scale" aria-hidden="true"><span>' + signed(-Z_RANGE, 1) + '</span><span class="bar"></span><span>' + signed(Z_RANGE, 1) + '</span>' +
      '<span style="display:inline-flex;align-items:center;gap:4px;margin-left:8px"><span class="none"></span>no baseline</span></div></div>' +
      '<div class="heat-wrap"><div class="heat">' + rows + '</div></div>' +
      '<h3 style="margin:20px 0 8px;font-size:14px">Most unusual meetings</h3><div class="unusual">' + unusual + '</div></section>';
  }

  function detailsHtml(ctx) {
    var sel = state.sel, meet = D.meetings[sel], focusKw = kws[state.focus];
    var tone = ctx.measure.tone ? ctx.measure : toneMeasures[0];
    var typeLabel = meet.t ? meet.t.charAt(0).toUpperCase() + meet.t.slice(1).replace(/_/g, ' ') + ' meeting' : 'Meeting';
    var rows = kws.map(function (kw, i) {
      var f = D.series[kw].frequency, t = tone ? D.series[kw][tone.id] : null;
      var n = f.n[sel], z = D.series[kw][ctx.measure.id].zscore[sel];
      var ci = !t ? '' : n === 0 ? 'no mentions' : t.ci_low[sel] == null ? 'too few to bound' : signed(t.ci_low[sel], 2) + ' to ' + signed(t.ci_high[sel], 2);
      return '<tr' + (i === state.focus ? ' class="on"' : '') + '>' +
        '<td><button type="button" class="kw-btn" data-act="focus" data-i="' + i + '" data-key="row-' + i + '" style="font-weight:' + (i === state.focus ? 600 : 400) + '"><span class="dot small" aria-hidden="true" style="background:' + colorOf(i) + '"></span>' + esc(kw) + '</button></td>' +
        '<td>' + n + '</td><td>' + plain(f.value[sel], 2) + '</td>' +
        (t ? '<td style="white-space:nowrap">' + (n === 0 ? 'n/a' : signed(t.value[sel], 2)) + '<span class="ci">' + ci + '</span></td>' : '') +
        '<td><span class="pill" style="font-size:12px;padding:2px 6px;background:' + zColor(z) + ';color:' + zText(z) + '">' + (z == null ? 'n/a' : signed(z, 1)) + '</span></td></tr>';
    }).join('');
    var raw = D.sentences[focusKw + '|' + sel] || [];
    var nFocus = D.series[focusKw].frequency.n[sel];
    var quotes = raw.map(function (s) {
      var v = tone ? s.scores[tone.id] : null;
      return '<figure class="quote"><span class="pill ' + scoreClass(v) + '">' + signed(v, 2) + '</span><blockquote>' + esc(s.pre) + '<mark>' + esc(s.mid) + '</mark>' + esc(s.post) + '</blockquote></figure>';
    }).join('');
    var toneName = tone ? tone.label.replace(/^Tone \((.*)\)$/, '$1') : '';
    var capped = S.sentences_per_side != null && raw.length < nFocus;
    var sentNote = nFocus === 0 ? 'No mentions in this meeting, so no tone is measured (shown as a gap, never as neutral).'
      : capped ? nFocus + ' mentions. Showing the ' + raw.length + ' clauses with the most negative and most positive tone' + (toneMeasures.length > 1 ? ' on each measure' : '') + '; scores shown are ' + toneName + '.'
      : nFocus + (nFocus === 1 ? ' mention' : ' mentions') + ', all shown (a clause holding the word twice appears once), scored by ' + toneName + '.';
    var arrow = function (d) { return '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + d + '"></path></svg>'; };
    return '<aside class="card details" aria-label="Meeting details">' +
      '<div class="details-head"><div><p class="label" style="margin:0">Selected meeting</p><h2>' + longDate(meet.d) + '</h2>' +
      '<p class="note">' + esc(typeLabel + (meet.r ? ' · minutes released ' + longDate(meet.r) : '')) + '</p></div>' +
      '<div class="nav"><button type="button" data-act="prev" data-key="prev" aria-label="Previous meeting"' + (sel <= 0 ? ' disabled' : '') + '>' + arrow('M15 18l-6-6 6-6') + '</button>' +
      '<button type="button" data-act="next" data-key="next" aria-label="Next meeting"' + (sel >= M - 1 ? ' disabled' : '') + '>' + arrow('M9 18l6-6-6-6') + '</button></div></div>' +
      '<div style="overflow-x:auto"><table><thead><tr><th scope="col">Keyword</th><th scope="col">Mentions</th><th scope="col">Per 1k</th>' +
      (tone ? '<th scope="col">' + esc(tone.short) + '</th>' : '') + '<th scope="col">z</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<div style="display:flex;flex-direction:column;gap:10px"><div><h3 style="display:flex;align-items:center;gap:8px"><span class="dot" aria-hidden="true" style="background:' + colorOf(state.focus) + '"></span>What the minutes said about ' + esc(focusKw) + '</h3>' +
      '<p class="note">' + esc(sentNote) + '</p></div>' + quotes + '</div></aside>';
  }

  function footerHtml() {
    var ctxWords = CONTEXT_WORDS[S.context_mode] || 'the text around each mention';
    return '<footer><p>Trend: the last ' + S.trend_window + ' meetings. For tone every mention in those meetings counts once, so a busy meeting outweighs a quiet one. ' +
      'Band: ' + Math.round(S.ci_level * 100) + '% bootstrap interval on that trend, drawn only with at least ' + S.ci_min_hits + ' mentions in the window; small samples still give intervals that are too narrow. ' +
      'The interval in the meeting table is for that meeting alone. A z-score from a word that is rarely used can be very large: read it as a ranking, not a probability. ' +
      'Tone scores ' + ctxWords + (S.exclude_keyword ? ', with the keyword itself left out' : '') + '.</p>' +
      '<p>Source: FOMC minutes from <a href="https://www.federalreserve.gov/monetarypolicy/fomc_historical.htm">federalreserve.gov</a>. ' +
      'Event dates: ' + D.events.length + ' episodes, each with its source in data/events.csv. Built by FedSpeak.</p></footer>';
  }

  // ---------- render ----------
  function context() {
    var cw = state.cw;
    var t0 = parse(D.meetings[0].d), t1 = parse(D.meetings[M - 1].d);
    var xOfDate = function (s) { return t1 === t0 ? cw / 2 : (parse(s) - t0) / (t1 - t0) * cw; };
    var xs = D.meetings.map(function (m) { return xOfDate(m.d); });
    var pxPerYear = cw / Math.max((t1 - t0) / (365.25 * 864e5), 1 / 12);
    var yStep = [1, 2, 3, 5, 10].find(function (s) { return s * pxPerYear >= 58; }) || 10;
    var y0 = +D.meetings[0].d.slice(0, 4), y1 = +D.meetings[M - 1].d.slice(0, 4);
    var years = [];
    for (var y = Math.ceil((y0 + 1) / yStep) * yStep; y <= y1; y += yStep) years.push({ label: String(y), left: xOfDate(y + '-01-01') });
    return { measure: measureById(state.measure), xOfDate: xOfDate, xs: xs, years: years };
  }

  function render() {
    var focusKey = document.activeElement && document.activeElement.getAttribute('data-key');
    var ctx = context();
    app.innerHTML = controlsHtml() +
      '<div class="columns"><div class="main-col">' + timelineHtml(ctx) + eventsHtml(ctx) + heatHtml(ctx) + '</div>' + detailsHtml(ctx) + '</div>' +
      footerHtml();
    if (focusKey) {
      var el = app.querySelector('[data-key="' + (window.CSS && CSS.escape ? CSS.escape(focusKey) : focusKey) + '"]');
      if (el) el.focus({ preventScroll: true });
    }
    writeHash();
    var plot = app.querySelector('[data-plot]');
    if (plot && plot.clientWidth > 0 && Math.abs(plot.clientWidth - state.cw) > 1) { state.cw = plot.clientWidth; render(); }
  }

  function set(patch) { Object.assign(state, patch); render(); }

  app.addEventListener('click', function (ev) {
    var t = ev.target.closest('[data-act]');
    if (!t || t.tagName === 'INPUT') return;
    var act = t.getAttribute('data-act');
    if (act === 'focus') set({ focus: +t.getAttribute('data-i') });
    else if (act === 'measure') set({ measure: t.getAttribute('data-id') });
    else if (act === 'esKind') set({ esKind: t.getAttribute('data-id'), esHi: null });
    else if (act === 'prev') set({ sel: Math.max(0, state.sel - 1) });
    else if (act === 'next') set({ sel: Math.min(M - 1, state.sel + 1) });
    else if (act === 'cell') set({ focus: +t.getAttribute('data-i'), sel: +t.getAttribute('data-j') });
    else if (act === 'episode') {
      var label = t.getAttribute('data-label');
      var e = D.events.find(function (x) { return x.label === label; });
      set(state.esHi === label ? { esHi: null } : { esHi: label, sel: e.i });
    } else if (act === 'pick') {
      var rect = t.getBoundingClientRect();
      var px = (ev.clientX - rect.left) * (state.cw / rect.width);
      var xs = context().xs, best = 0, bestDist = Infinity;
      xs.forEach(function (x, i) { var d = Math.abs(x - px); if (d < bestDist) { bestDist = d; best = i; } });
      set({ sel: best });
    }
  });
  app.addEventListener('change', function (ev) {
    var t = ev.target, act = t.getAttribute('data-act');
    if (act === 'others') set({ others: t.checked });
    else if (act === 'shown') { state.shown[t.getAttribute('data-id')] = t.checked; render(); }
  });
  app.addEventListener('keydown', function (ev) {
    if (ev.target.getAttribute('data-act') !== 'pick') return;
    if (ev.key === 'ArrowLeft') { ev.preventDefault(); set({ sel: Math.max(0, state.sel - 1) }); }
    else if (ev.key === 'ArrowRight') { ev.preventDefault(); set({ sel: Math.min(M - 1, state.sel + 1) }); }
  });
  window.addEventListener('hashchange', function () { readHash(); render(); });
  var resizeQueued = false;
  window.addEventListener('resize', function () {
    if (resizeQueued) return;
    resizeQueued = true;
    requestAnimationFrame(function () { resizeQueued = false; render(); });
  });

  // ---------- start ----------
  var mentions = 0;
  kws.forEach(function (kw) { D.series[kw].frequency.n.forEach(function (n) { mentions += n; }); });
  document.getElementById('tagline').textContent = 'How the Federal Reserve talks, meeting by meeting. FOMC minutes, ' +
    D.meetings[0].d.slice(0, 4) + ' to ' + D.meetings[M - 1].d.slice(0, 4) + '.';
  document.getElementById('counts').textContent = M + ' meetings · ' + mentions.toLocaleString('en-US') + ' keyword mentions';
  readHash();
  render();
})();
