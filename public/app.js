/* 〈딱 한 바퀴 / Close the Loop〉 — v4.1
 * GenRank.com API v2 오프라인 스냅샷에서 미리 정제한 public/data/puzzles.json · data/insights.json만 읽는다.
 * 브라우저에서 API를 호출하지 않는다.
 * v4: 오늘의 판(KST 날짜 결정적 시드) · localStorage 푼 판 수/연속일 · 완성 뒤 다음 행동 3가지 ·
 *     화면에 GenRank.com 원문 URL 직접 표시 · 데이터 로드 실패/빈 필터 안내 · 결과 복사에 /play/{id}/ 절대 URL.
 * v4.1: 느린 응답·타임아웃 UI — fetchJsonWithTimeout(AbortController, 10초 타임아웃) + 지연 안내 타이머(1.5초 초과 시
 *       "데이터를 불러오는 데 시간이 걸리고 있어요. 잠시만 기다려 주세요…" 인라인 문구) · 타임아웃/네트워크 오류 시
 *       "응답이 너무 늦거나 연결이 불안정해요." + `다시 시도` 버튼으로 복구.
 * SSG 개별 페이지(/play/{id}/)에서는 window.__GENRANK_BOOT__ = { dataUrl, puzzleId } 로 시작 판을 지정한다.
 */
(function () {
  'use strict';

  var BOOT = window.__GENRANK_BOOT__ || {};
  var DATA_URL = BOOT.dataUrl || 'data/puzzles.json';
  var INSIGHTS_URL = BOOT.insightsUrl || DATA_URL.replace(/puzzles\.json(?:\?.*)?$/, 'insights.json');
  var FETCH_TIMEOUT_MS = BOOT.fetchTimeoutMs || 10000;   // 10초 넘으면 AbortController로 요청 중단
  var SLOW_NOTICE_MS = BOOT.slowNoticeMs || 1500;        // 1.5초 넘게 걸리면 느린 응답 안내 문구 표시
  var SVG_NS = 'http://www.w3.org/2000/svg';
  var VB = 640;
  var CX = 320;
  var CY = 320;
  var RING_R = 222;
  var PROGRESS_KEY = 'close-the-loop-progress-v1';
  var DAILY_SEED = 'close-the-loop:';
  var WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토'];

  var state = {
    data: null,
    puzzles: [],
    byId: {},
    q: {},
    current: null,
    ring: [],
    selected: null,
    history: [],
    hintLevel: 0,
    hintNodes: [],
    hintText: '',
    activeTab: 4,
    activeCategory: 'all',
    justSolved: false,
    copyTimer: null,
    bound: false,
    progress: { solved: {}, streak: 0, last: null, best: 0 },
    daily: null,
    insights: null
  };

  var adjCache = {};
  var $ = function (sel, root) { return (root || document).querySelector(sel); };

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function f1(x) { return Math.round(x * 10) / 10; }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  /* ---------- KST 날짜 · 오늘의 판(결정적 시드) · localStorage 기록 ---------- */

  function kstDate(ts) {
    var d = ts === undefined ? new Date() : new Date(ts);
    // UTC+9 고정(한국은 서머타임 없음) — 어느 시간대 브라우저에서도 같은 KST 날짜
    var k = new Date(d.getTime() + (9 * 60 + d.getTimezoneOffset()) * 60000);
    return {
      key: k.getFullYear() + '-' + pad2(k.getMonth() + 1) + '-' + pad2(k.getDate()),
      dow: k.getDay()
    };
  }

  function fnv1a(str) {
    var h = 0x811c9dc5;
    for (var i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return h >>> 0;
  }

  function dailyFor(dateKey, puzzles) {
    var list = puzzles || state.puzzles;
    if (!list || !list.length) return null;
    var idx = fnv1a(DAILY_SEED + dateKey) % list.length;
    return list[idx];
  }

  function defaultProgress() {
    return { solved: {}, streak: 0, last: null, best: 0 };
  }

  function readProgress() {
    try {
      var raw = window.localStorage.getItem(PROGRESS_KEY);
      if (!raw) return defaultProgress();
      var p = JSON.parse(raw);
      if (!p || typeof p !== 'object') return defaultProgress();
      return {
        solved: (p.solved && typeof p.solved === 'object') ? p.solved : {},
        streak: typeof p.streak === 'number' ? p.streak : 0,
        last: typeof p.last === 'string' ? p.last : null,
        best: typeof p.best === 'number' ? p.best : 0
      };
    } catch (e) {
      return defaultProgress();  // 사생활 모드·차단 시 조용히 동작
    }
  }

  function saveProgress() {
    try {
      window.localStorage.setItem(PROGRESS_KEY, JSON.stringify({
        solved: state.progress.solved,
        streak: state.progress.streak,
        last: state.progress.last,
        best: state.progress.best
      }));
    } catch (e) { /* 저장 불가 환경에서는 조용히 넘어간다 */ }
  }

  function effectiveStreak(prog) {
    if (!prog || !prog.last) return 0;
    var today = kstDate().key;
    var yest = kstDate(Date.now() - 86400000).key;
    if (prog.last === today || prog.last === yest) return prog.streak || 0;
    return 0;
  }

  function recordSolved(p) {
    var prog = state.progress;
    var today = kstDate().key;
    if (!prog.solved[p.id]) {
      prog.solved[p.id] = { date: today, moves: state.history.length };
    }
    if (prog.last !== today) {
      var yest = kstDate(Date.now() - 86400000).key;
      prog.streak = (prog.last === yest) ? (prog.streak || 0) + 1 : 1;
      prog.last = today;
    }
    if ((prog.streak || 0) > (prog.best || 0)) prog.best = prog.streak;
    saveProgress();
  }

  function renderProgress() {
    var prog = state.progress || defaultProgress();
    var d = kstDate();
    var dateEl = $('#daily-date');
    if (dateEl) {
      dateEl.textContent = d.key + ' (' + WEEKDAYS[d.dow] + ')';
      dateEl.setAttribute('datetime', d.key);
    }
    var solvedCount = Object.keys(prog.solved || {}).length;
    var sc = $('#solved-count'); if (sc) sc.textContent = String(solvedCount);
    var stc = $('#streak-count'); if (stc) stc.textContent = String(effectiveStreak(prog));
    var tc = $('#total-count'); if (tc) tc.textContent = String(state.puzzles.length);
    var btn = $('#btn-daily');
    if (btn && state.daily && state.current) {
      var isDaily = state.current.id === state.daily.id;
      btn.hidden = isDaily;
      btn.textContent = '오늘의 판 열기';
    }
  }

  /* ---------- 절대 URL (/play/{id}/) ---------- */

  function siteRootAbs() {
    var base = null;
    var link = document.querySelector('link[rel="canonical"]');
    var href = link ? (link.getAttribute('href') || '') : '';
    if (href) {
      try {
        var u = new URL(href, location.href);
        if (u.origin === location.origin) base = u.href;
      } catch (e) { base = null; }
    }
    if (!base) {
      var path = location.pathname;
      if (BOOT.puzzleId) path = path.replace(/play\/[^\/]+\/$/, '');
      if (path.charAt(path.length - 1) !== '/') path = path.replace(/[^\/]*$/, '');
      base = location.origin + path;
    }
    if (BOOT.puzzleId && base.indexOf(location.origin) === 0) {
      base = base.replace(/play\/[^\/]+\/$/, '');
    }
    if (base.charAt(base.length - 1) !== '/') base = base.replace(/[^\/]*$/, '');
    return base;
  }

  function puzzleAbsUrl(id) {
    return siteRootAbs() + 'play/' + encodeURIComponent(id) + '/';
  }

  function adjacency(p) {
    if (adjCache[p.id]) return adjCache[p.id];
    var m = new Map();
    (p.edges || []).forEach(function (e) {
      m.set(e.a + '|' + e.b, e.slugs);
      m.set(e.b + '|' + e.a, e.slugs);
    });
    adjCache[p.id] = m;
    return m;
  }

  // 숫자 뒤 조사: 1(일)·3(삼)·6(육)·7(칠)·8(팔)은 받침 있음, 2(이)·4(사)·5(오)·9(구)는 없음
  var NUM_BATCHIM = { 0: true, 1: true, 2: false, 3: true, 4: false, 5: false, 6: true, 7: true, 8: true, 9: false };
  function numJosa(num, withBatchim, withoutBatchim) {
    var last = Math.abs(num) % 10;
    return NUM_BATCHIM[last] ? withBatchim : withoutBatchim;
  }

  function question(slug) {
    return state.q[slug] || {
      slug: slug, text: slug, badge: [slug],
      url: 'https://www.genrank.com', weekStart: state.data.meta.weekStart
    };
  }

  /* ---------- 이분 매칭과 Hall 위반(충돌) 계산 ---------- */

  function maxMatching(cands, order) {
    var matchQ = new Map();      // slug -> gap index
    function aug(i, seen) {
      var list = cands[i];
      for (var k = 0; k < list.length; k++) {
        var q = list[k];
        if (seen.has(q)) continue;
        seen.add(q);
        if (!matchQ.has(q) || aug(matchQ.get(q), seen)) {
          matchQ.set(q, i);
          return true;
        }
      }
      return false;
    }
    order.forEach(function (i) { aug(i, new Set()); });
    var assign = new Array(cands.length).fill(null);
    matchQ.forEach(function (i, q) { assign[i] = q; });
    return { size: matchQ.size, assign: assign };
  }

  function minimalViolators(cands) {
    var n = cands.length;
    var viol = [];
    for (var mask = 1; mask < (1 << n); mask++) {
      var idx = [];
      var u = new Set();
      for (var i = 0; i < n; i++) {
        if (mask & (1 << i)) {
          idx.push(i);
          cands[i].forEach(function (s) { u.add(s); });
        }
      }
      if (u.size < idx.length) {
        viol.push({ mask: mask, gaps: idx, slugs: Array.from(u).sort() });
      }
    }
    return viol.filter(function (v) {
      return !viol.some(function (w) { return w.mask !== v.mask && (w.mask & v.mask) === w.mask; });
    });
  }

  function analyzeArrangement(p, ring) {
    var n = p.size;
    var adj = adjacency(p);
    var cands = [];
    var gaps = [];
    for (var i = 0; i < n; i++) {
      var a = ring[i];
      var b = ring[(i + 1) % n];
      var slugs = adj.get(a + '|' + b) || [];
      cands.push(slugs);
      gaps.push({ i: i, a: a, b: b, slugs: slugs });
    }
    var violators = minimalViolators(cands);
    var violGaps = new Set();
    violators.forEach(function (v) { v.gaps.forEach(function (g) { violGaps.add(g); }); });
    var order = [];
    for (var k = 0; k < n; k++) if (cands[k].length && !violGaps.has(k)) order.push(k);
    for (var k2 = 0; k2 < n; k2++) if (cands[k2].length && violGaps.has(k2)) order.push(k2);
    var matching = maxMatching(cands, order);

    gaps.forEach(function (g) {
      if (g.slugs.length === 0) {
        g.status = 'none';
        g.assigned = null;
        g.conflict = null;
      } else {
        var v = violators.find(function (x) { return x.gaps.indexOf(g.i) !== -1; });
        if (v) {
          g.status = 'conflict';
          g.conflict = v;
          g.assigned = v.slugs.length === 1 ? v.slugs[0] : null;
        } else {
          g.status = 'ok';
          g.conflict = null;
          g.assigned = matching.assign[g.i] || g.slugs[0];
        }
      }
    });

    return {
      ring: ring.slice(), n: n, gaps: gaps, violators: violators,
      matching: matching, complete: matching.size === n
    };
  }

  // 빨간 점선(충돌 간선) 수 = 실제 경합하는 틈의 수, 부족 질문 장수 = 충돌 틈 수 − 그 틈들이 나눠 쓰는 질문 장수
  function conflictSummary(analysis) {
    var gapSet = new Set();
    var qSet = new Set();
    analysis.violators.forEach(function (v) {
      if (!v.slugs.length) return;
      var hit = false;
      v.gaps.forEach(function (g) {
        if (analysis.gaps[g] && analysis.gaps[g].status === 'conflict') { gapSet.add(g); hit = true; }
      });
      if (hit) v.slugs.forEach(function (s) { qSet.add(s); });
    });
    var gapCount = gapSet.size;
    var questionCount = qSet.size;
    return { gapCount: gapCount, questionCount: questionCount, deficit: Math.max(0, gapCount - questionCount) };
  }

  /* ---------- 원형 SVG 보드 ---------- */

  function estimateEm(line) {
    var em = 0;
    for (var i = 0; i < line.length; i++) {
      var ch = line[i];
      if (/\s/.test(ch)) em += 0.34;
      else if (/[\uAC00-\uD7A3\u3131-\u318E]/.test(ch)) em += 1.0;
      else if (/[A-Z]/.test(ch)) em += 0.68;
      else if (/[a-z0-9]/.test(ch)) em += 0.56;
      else em += 0.42;
    }
    return em;
  }

  function fontSizeFor(lines, r, base) {
    var maxEm = Math.max.apply(null, lines.map(estimateEm).concat([1]));
    return Math.min(base, (2 * r - 18) / maxEm);
  }

  function point(pos, n) {
    var ang = -Math.PI / 2 + pos * 2 * Math.PI / n;
    return { x: CX + RING_R * Math.cos(ang), y: CY + RING_R * Math.sin(ang) };
  }

  function badgeMarkup(cx, cy, gapIndex, lines, kind) {
    var maxEm = Math.max.apply(null, lines.map(estimateEm).concat([1]));
    var fs = Math.min(15.5, (112 - 14) / maxEm);
    var w = Math.max(46, maxEm * fs + 14);
    var h = lines.length > 1 ? 40 : 26;
    var x = cx - w / 2;
    var y = cy - h / 2;
    var out = '<g class="badge badge--' + kind + '" data-gap="' + gapIndex + '">';
    out += '<text class="badge__no" x="' + f1(cx) + '" y="' + f1(y - 5) + '" text-anchor="middle">틈 ' + (gapIndex + 1) + '</text>';
    out += '<rect class="badge__box" x="' + f1(x) + '" y="' + f1(y) + '" width="' + f1(w) + '" height="' + h + '" rx="2"/>';
    var step = 16;
    var firstY = cy - (lines.length - 1) * step / 2;
    out += '<text class="badge__text" text-anchor="middle" font-size="' + f1(fs) + '">';
    lines.forEach(function (line, i) {
      out += '<tspan x="' + f1(cx) + '" y="' + f1(firstY + i * step + fs * 0.35) + '">' + esc(line) + '</tspan>';
    });
    out += '</text>';
    if (kind === 'conflict') {
      out += '<text class="badge__flag" x="' + f1(cx) + '" y="' + f1(y + h + 14) + '" text-anchor="middle">경합</text>';
    }
    out += '</g>';
    return out;
  }

  function centerText(analysis) {
    var none = analysis.gaps.some(function (g) { return g.status === 'none'; });
    if (none) return { label: '연결 부족', sub: '' };
    var s = conflictSummary(analysis);
    if (s.gapCount > 0) {
      return {
        label: s.gapCount + '곳 경합',
        sub: s.deficit > 0 ? s.deficit + '장 부족' : ''
      };
    }
    return { label: '연결 부족', sub: '' };
  }

  function renderBoard(analysis) {
    var svg = $('#board');
    var p = state.current;
    var n = p.size;
    var nodeR = n === 4 ? 62 : (n === 5 ? 56 : 50);
    var baseFont = n === 4 ? 27 : (n === 5 ? 24 : 20);
    var pts = [];
    for (var i = 0; i < n; i++) pts.push(point(i, n));

    var html = '';
    html += '<circle class="board__guide" cx="' + CX + '" cy="' + CY + '" r="' + RING_R + '"/>';

    // 1) 이웃 간선: 위치 i와 i+1 사이의 틈
    analysis.gaps.forEach(function (g) {
      var a = pts[g.i];
      var b = pts[(g.i + 1) % n];
      html += '<line class="edge edge--' + g.status + '" x1="' + f1(a.x) + '" y1="' + f1(a.y) +
        '" x2="' + f1(b.x) + '" y2="' + f1(b.y) + '"/>';
    });

    // 2) 질문 배지 (틈 중간)
    analysis.gaps.forEach(function (g) {
      var a = pts[g.i];
      var b = pts[(g.i + 1) % n];
      var mx = (a.x + b.x) / 2;
      var my = (a.y + b.y) / 2;
      var lines;
      if (g.status === 'ok') {
        lines = question(g.assigned).badge;
        html += badgeMarkup(mx, my, g.i, lines, 'ok');
      } else if (g.status === 'conflict') {
        lines = g.conflict.slugs.length === 1
          ? question(g.conflict.slugs[0]).badge
          : [g.conflict.slugs.length + '장 공유'];
        html += badgeMarkup(mx, my, g.i, lines, 'conflict');
      } else {
        html += badgeMarkup(mx, my, g.i, ['함께 나온', '답변 없음'], 'none');
      }
    });

    // 3) 노드 (브랜드)
    for (var pos = 0; pos < n; pos++) {
      var nodeIdx = state.ring[pos];
      var node = p.nodes[nodeIdx];
      var pt = pts[pos];
      var lines = node.lines && node.lines.length ? node.lines : [node.label];
      var fs = fontSizeFor(lines, nodeR, baseFont);
      var lh = fs * 1.16;
      var selected = state.selected === pos;
      var hinted = state.hintNodes.indexOf(nodeIdx) !== -1;
      var cls = 'node' + (selected ? ' is-selected' : '') + (hinted ? ' is-hint' : '');
      var aria = node.label + ', ' + (pos + 1) + '번 자리' + (selected ? ', 선택됨' : '');
      html += '<g class="' + cls + '" data-node="' + nodeIdx + '" data-pos="' + pos + '" role="button" tabindex="0" aria-pressed="' + (selected ? 'true' : 'false') + '" aria-label="' + esc(aria) + '">';
      if (hinted) {
        html += '<circle class="node__hint" cx="' + f1(pt.x) + '" cy="' + f1(pt.y) + '" r="' + (nodeR + 8) + '"/>';
      }
      html += '<circle class="node__disc" cx="' + f1(pt.x) + '" cy="' + f1(pt.y) + '" r="' + nodeR + '"/>';
      html += '<text class="node__label" text-anchor="middle" font-size="' + f1(fs) + '">';
      lines.forEach(function (line, li) {
        var ly = pt.y + (li - (lines.length - 1) / 2) * lh + fs * 0.35;
        html += '<tspan x="' + f1(pt.x) + '" y="' + f1(ly) + '">' + esc(line) + '</tspan>';
      });
      html += '</text></g>';
    }

    // 4) 가운데: 매칭 수·경합 틈 수·부족 질문 장수 또는 완성 도장
    if (analysis.complete) {
      html += '<g class="stamp' + (state.justSolved ? ' stamp--new' : '') + '" transform="rotate(-8 320 320)">';
      html += '<circle class="stamp__outer" cx="320" cy="320" r="70"/>';
      html += '<circle class="stamp__inner" cx="320" cy="320" r="61"/>';
      html += '<text class="stamp__big" x="320" y="316" text-anchor="middle">원 닫힘</text>';
      html += '<text class="stamp__small" x="320" y="338" text-anchor="middle">질문 ' + n + '장 · 한 번씩</text>';
      html += '</g>';
    } else {
      var ct = centerText(analysis);
      var conflictCls = ct.label.indexOf('경합') !== -1 ? ' center__label--conflict' : '';
      html += '<g class="center">';
      html += '<text class="center__num" x="320" y="296" text-anchor="middle">' + analysis.matching.size + ' / ' + n + '</text>';
      html += '<text class="center__label' + conflictCls + '" x="320" y="331" text-anchor="middle">' + esc(ct.label) + '</text>';
      if (ct.sub) {
        html += '<text class="center__sub" x="320" y="353" text-anchor="middle">' + esc(ct.sub) + '</text>';
      }
      html += '</g>';
    }

    svg.innerHTML = html;
    svg.setAttribute('aria-label', n + '칸 원형 보드. 연결 ' + analysis.matching.size + ' / ' + n + '. ' +
      '바꿀 이름 2개를 차례로 누릅니다.');
  }

  /* ---------- 상태 문장 ---------- */

  function statusMarkup(analysis) {
    var p = state.current;
    var n = p.size;
    var html = '';
    if (state.selected !== null) {
      var sel = p.nodes[state.ring[state.selected]];
      html += '<p class="status__pick"><strong>‘' + esc(sel.label) + '’</strong> 선택됨 — 바꿀 이름을 하나 더 고르세요.</p>';
    }
    if (analysis.complete) {
      html += '<p class="status__solved">틈마다 다른 질문이 꽂혔어요. <strong>질문 ' + n + '장이 한 번씩 쓰였어요.</strong></p>';
      return html;
    }
    analysis.violators.forEach(function (v) {
      if (v.slugs.length === 0) return;
      if (v.gaps.length === 2 && v.slugs.length === 1) {
        var slug = v.slugs[0];
        html += '<p class="status__conflict"><strong>틈 ' + (v.gaps[0] + 1) + '</strong>' + numJosa(v.gaps[0] + 1, '과', '와') +
          ' <strong>틈 ' + (v.gaps[1] + 1) + '</strong>' + numJosa(v.gaps[1] + 1, '이', '가') +
          ' 같은 질문 ‘' + esc(question(slug).text) + '’ 한 장을 같이 쓰고 있어요.</p>';
      } else {
        html += '<p class="status__conflict"><strong>틈 ' + v.gaps.map(function (g) { return g + 1; }).join('·') +
          '</strong>에 쓸 수 있는 질문이 ' + v.slugs.length + '장뿐이에요: ' +
          v.slugs.map(function (s) { return '‘' + esc(question(s).text) + '’'; }).join(', ') + '</p>';
      }
    });
    analysis.gaps.forEach(function (g) {
      if (g.status === 'none') {
        html += '<p class="status__none"><strong>틈 ' + (g.i + 1) + '</strong> · ' +
          esc(p.nodes[g.a].label) + ' — ' + esc(p.nodes[g.b].label) +
          ': 이 두 이름이 함께 나온 답변이 이번 주에는 없어요.</p>';
      }
    });
    if (!html) html = '<p class="status__idle">바꿀 이름 2개를 차례로 누르세요.</p>';
    return html;
  }

  /* ---------- 다음 행동 계산 (완성 뒤) ---------- */

  function conflictSlugs(p) {
    var set = {};
    ((p.initial && p.initial.conflict) || []).forEach(function (v) {
      (v.slugs || []).forEach(function (s) { set[s] = true; });
    });
    return Object.keys(set);
  }

  function primaryConflictSlug(p) {
    var cs = (p.initial && p.initial.conflict) || [];
    for (var i = 0; i < cs.length; i++) {
      if (cs[i].slugs && cs[i].slugs.length) return cs[i].slugs[0];
    }
    return String(p.conflictSlug || '').split('+')[0];
  }

  function sharesQuestion(q, slug) {
    if (conflictSlugs(q).indexOf(slug) !== -1) return true;
    return (q.edges || []).some(function (e) { return (e.slugs || []).indexOf(slug) !== -1; });
  }

  function sharedPuzzles(p) {
    var slug = primaryConflictSlug(p);
    return state.puzzles.filter(function (q) { return q.id !== p.id && sharesQuestion(q, slug); });
  }

  function pickSharedTarget(p, shared) {
    if (!shared || !shared.length) return null;
    var slug = primaryConflictSlug(p);
    var solved = (state.progress && state.progress.solved) || {};
    var best = shared[0], bestScore = -1;
    shared.forEach(function (q) {
      var s = 0;
      if (q.key === p.key) s += 8;
      if (conflictSlugs(q).indexOf(slug) !== -1) s += 4;
      if (!solved[q.id]) s += 2;
      if (q.featured) s += 1;
      if (s > bestScore) { bestScore = s; best = q; }
    });
    return best;
  }

  function nextStepTarget(p) {
    var solved = (state.progress && state.progress.solved) || {};
    var cur = p.minSwaps;
    function find(pred) {
      var cands = state.puzzles.filter(function (q) { return q.id !== p.id && pred(q); });
      if (!cands.length) return null;
      var best = null, bestScore = -1;
      cands.forEach(function (q) {
        var s = 0;
        if (q.key === p.key) s += 8;          // 같은 카테고리 우선
        if (!solved[q.id]) s += 4;            // 아직 안 푼 판 우선
        if (q.featured) s += 2;
        if (s > bestScore) { bestScore = s; best = q; }
      });
      return best;
    }
    if (cur < 2) {
      var t2 = find(function (q) { return q.minSwaps === 2; });
      if (t2) return { kind: 'step', puzzle: t2 };
    }
    if (cur < 3) {
      var t3 = find(function (q) { return q.minSwaps === 3; });
      if (t3) return { kind: 'step', puzzle: t3 };
    }
    var nx = find(function (q) { return !solved[q.id]; }) || find(function () { return true; });
    if (nx) return { kind: 'next', puzzle: nx };
    return null;
  }

  /* ---------- 근거 패널 · 배너 · 결과 복사 ---------- */

  function buildShareText() {
    var p = state.current;
    var cat = categoryShort(p);
    var moves = state.history.length;
    return '딱 한 바퀴 · ' + p.tier + ' ' + p.size + '칸(' + cat + ') · ' + moves + '회 완성\n' +
      '측정 주 ' + state.data.meta.weekStart + ' · 출처: GenRank.com\n' +
      puzzleAbsUrl(p.id);
  }

  function legacyCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.top = '0';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    try { ta.setSelectionRange(0, ta.value.length); } catch (e) { /* ignore */ }
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    document.body.removeChild(ta);
    return ok;
  }

  function copyToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; })
        .catch(function () { return legacyCopy(text); });
    }
    return Promise.resolve(legacyCopy(text));
  }

  function setCopyLabel(btn, label) {
    var main = btn.querySelector ? btn.querySelector('.action-btn__main') : null;
    if (main) main.textContent = label;
    else btn.textContent = label;
  }

  function copyResult(btn) {
    var text = buildShareText();
    copyToClipboard(text).then(function (ok) {
      if (state.copyTimer) clearTimeout(state.copyTimer);
      if (document.body.contains(btn)) {
        setCopyLabel(btn, ok ? '복사됨' : '복사 실패');
        btn.classList.toggle('is-copied', !!ok);
      }
      state.copyTimer = setTimeout(function () {
        state.copyTimer = null;
        if (document.body.contains(btn)) {
          setCopyLabel(btn, '결과 복사');
          btn.classList.remove('is-copied');
        }
      }, 1500);
    });
  }

  function renderEvidence(analysis) {
    var p = state.current;
    var n = p.size;
    var ev = $('#evidence');
    var info = $('#info');

    if (!analysis.complete) {
      ev.hidden = true;
      ev.innerHTML = '';
      info.hidden = false;
      return;
    }
    info.hidden = true;

    var items = analysis.gaps.map(function (g) {
      var q = question(g.assigned);
      var a = p.nodes[g.a];
      var b = p.nodes[g.b];
      var aHtml = a.url ? '<a href="' + esc(a.url) + '" target="_blank" rel="noopener">' + esc(a.label) + '</a>' : esc(a.label);
      var bHtml = b.url ? '<a href="' + esc(b.url) + '" target="_blank" rel="noopener">' + esc(b.label) + '</a>' : esc(b.label);
      return '<li class="evidence__item">' +
        '<p class="evidence__gap"><span class="evidence__no">틈 ' + (g.i + 1) + '</span> ' + aHtml + ' — ' + bHtml + '</p>' +
        '<p class="evidence__q"><a href="' + esc(q.url) + '" target="_blank" rel="noopener">' + esc(q.text) + '</a></p>' +
        '<p class="evidence__url">원문: <a href="' + esc(q.url) + '" target="_blank" rel="noopener">' + esc(q.url) + '</a></p>' +
        '<details class="evidence__more"><summary>원문 키·상세 보기</summary>' +
          '<p class="evidence__slug">질문 키 <code>' + esc(q.slug) + '</code></p>' +
          '<p class="evidence__slug">이름 키 ' + (a.slug ? '<code>' + esc(a.slug) + '</code>' : '—') + ' · ' +
            (b.slug ? '<code>' + esc(b.slug) + '</code>' : '—') + '</p>' +
          '<p class="evidence__links">질문 원문 페이지: <a href="' + esc(q.url) + '" target="_blank" rel="noopener">' +
            esc(q.url) + '</a></p>' +
        '</details>' +
        '</li>';
    }).join('');

    var pSlug = primaryConflictSlug(p);
    var pq = question(pSlug);
    var shared = sharedPuzzles(p);
    var sharedTarget = pickSharedTarget(p, shared);
    var nextStep = nextStepTarget(p);

    var actions = '<div class="next-actions" role="group" aria-label="완성 뒤 다음 행동">';
    if (nextStep) {
      var np = nextStep.puzzle;
      var sub = np.tier + ' ' + np.size + '칸 ' + categoryShort(np) + ' · 최소 ' + np.minSwaps + '수' +
        (nextStep.kind === 'next' ? ' · 다음 미해결 판' : '');
      actions += '<button type="button" class="btn btn--solid action-btn" id="btn-next-step" data-next-id="' + esc(np.id) + '">' +
        '<span class="action-btn__main">다음 단계 도전</span>' +
        '<span class="action-btn__sub">' + esc(sub) + '</span>' +
        '</button>';
    }
    if (sharedTarget) {
      actions += '<button type="button" class="btn action-btn" id="btn-shared-q" data-next-id="' + esc(sharedTarget.id) + '">' +
        '<span class="action-btn__main">같은 질문이 얽힌 다른 판 보기</span>' +
        '<span class="action-btn__sub">‘' + esc(pq.text) + '’ · ' + shared.length + '판</span>' +
        '</button>';
    } else {
      actions += '<button type="button" class="btn action-btn" id="btn-shared-q" disabled>' +
        '<span class="action-btn__main">같은 질문이 얽힌 다른 판 보기</span>' +
        '<span class="action-btn__sub">이 질문이 얽힌 다른 판은 없어요</span>' +
        '</button>';
    }
    actions += '<a class="btn action-btn" id="link-q-rank" href="' + esc(pq.url) + '" target="_blank" rel="noopener">' +
      '<span class="action-btn__main">GenRank 원문 질문에서 브랜드 순위 비교</span>' +
      '<span class="action-btn__sub">' + esc(pq.text) + '</span>' +
      '</a>';
    actions += '<button type="button" class="btn action-btn" id="btn-copy">' +
      '<span class="action-btn__main">결과 복사</span>' +
      '<span class="action-btn__sub">/play/' + esc(p.id) + '/ 주소 포함</span>' +
      '</button>';
    actions += '</div>';
    actions += '<p class="next-url">GenRank.com 원문 질문: <a href="' + esc(pq.url) + '" target="_blank" rel="noopener">' +
      esc(pq.url) + '</a></p>';

    ev.innerHTML =
      '<div class="banner banner--ev" id="banner" role="status">' +
        '<p class="banner__eyebrow">완성</p>' +
        '<p class="banner__title" id="banner-title">원이 닫혔어요.</p>' +
        '<p class="banner__text" id="banner-text">질문 ' + n + '장이 한 번씩 쓰였어요. 틈마다 다른 질문이 꽂혔어요.</p>' +
      '</div>' +
      actions +
      '<div class="panel__head">' +
        '<h2>완성 · 근거</h2>' +
        '<p class="panel__count">측정 주 ' + esc(state.data.meta.weekStart) + '</p>' +
      '</div>' +
      '<p class="evidence__lead">질문 ' + n + '장이 한 번씩 쓰였어요.</p>' +
      '<p class="evidence__context">실제 AI가 한 답변에 함께 언급한 조합이에요.</p>' +
      '<ol class="evidence__list">' + items + '</ol>' +
      '<p class="evidence__note">같은 측정 주(<strong>' + esc(state.data.meta.weekStart) +
        '</strong>)의 단일 AI 답변 안에서 두 이름이 함께 나온 질문만 꽂았습니다.</p>' +
      '<p class="evidence__source">출처: <a href="' + esc(state.data.meta.source.url) + '" target="_blank" rel="noopener">GenRank.com</a>' +
        ' · <a href="' + esc(p.categoryUrl) + '" target="_blank" rel="noopener">' + esc(p.categoryName) + ' 카테고리 원문</a>' +
        ' · 측정 주 ' + esc(p.weekStart) + '</p>' +
      '<p class="evidence__url">카테고리 원문: <a href="' + esc(p.categoryUrl) + '" target="_blank" rel="noopener">' +
        esc(p.categoryUrl) + '</a></p>';
    ev.hidden = false;
  }

  /* ---------- 판 고르기 ---------- */

  function categoryMeta(key) {
    return (state.data && state.data.meta.categories && state.data.meta.categories[key]) || null;
  }

  function categoryShort(p) {
    var m = categoryMeta(p.key);
    if (m && m.shortName) return m.shortName;
    return p.categoryName || p.key;
  }

  function startLabels(p) {
    return p.start.map(function (idx) { return p.nodes[idx].label; });
  }

  function puzzleTitle(p) {
    var names = startLabels(p);
    return p.tier + ' ' + p.size + '칸 ' + categoryShort(p) + ' — ' + names.join(' → ') + ' | 딱 한 바퀴';
  }

  function renderPicker() {
    var tiers = state.data.meta.tiers;
    var tabs = $('#tabs');
    var sizeList = state.puzzles.filter(function (p) { return p.size === state.activeTab; });
    var activeTier = tiers.find(function (t) { return t.size === state.activeTab; }) || { name: '', size: state.activeTab };

    tabs.innerHTML = tiers.map(function (t) {
      var on = t.size === state.activeTab;
      return '<button type="button" role="tab" class="tab' + (on ? ' is-active' : '') + '" data-size="' + t.size +
        '" aria-selected="' + (on ? 'true' : 'false') + '" tabindex="' + (on ? '0' : '-1') + '">' +
        '<span class="tab__name">' + esc(t.name) + '</span>' +
        '<span class="tab__sub">' + t.size + '칸 · ' + t.count + '</span></button>';
    }).join('');

    // 카테고리 필터: 전체 카테고리를 판 수와 함께 보여 준다(0판 카테고리는 안내 + 초기화 경로)
    var catOrder = Object.keys(state.data.meta.categories || {});
    var catBar = $('#cat-filter');
    if (catBar) {
      var chips = '<button type="button" class="cat-chip' + (state.activeCategory === 'all' ? ' is-active' : '') +
        '" data-cat="all" aria-pressed="' + (state.activeCategory === 'all' ? 'true' : 'false') + '">' +
        '전체<span class="cat-chip__n">' + sizeList.length + '</span></button>';
      chips += catOrder.map(function (k) {
        var n = sizeList.filter(function (p) { return p.key === k; }).length;
        var m = categoryMeta(k);
        var on = state.activeCategory === k;
        return '<button type="button" class="cat-chip' + (on ? ' is-active' : '') + (n === 0 ? ' is-empty' : '') +
          '" data-cat="' + esc(k) + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
          esc((m && m.shortName) || k) + '<span class="cat-chip__n">' + n + '</span></button>';
      }).join('');
      catBar.innerHTML = chips;
    }

    var list = sizeList.filter(function (p) {
      return state.activeCategory === 'all' || p.key === state.activeCategory;
    });
    var filterNote = state.activeCategory === 'all' ? '' : ' · ' +
      esc((categoryMeta(state.activeCategory) || {}).shortName || state.activeCategory);
    $('#picker-count').textContent = activeTier.name + ' ' + state.activeTab + '칸 · ' + list.length + '판' + filterNote;

    if (!list.length) {
      var catShort = (categoryMeta(state.activeCategory) || {}).shortName || '이 카테고리';
      $('#puzzle-list').innerHTML =
        '<li class="pz-empty" id="empty-filter">' +
          '<p class="pz-empty__title">' + esc(activeTier.name + ' ' + state.activeTab + '칸에는 ' + catShort + ' 판이 없어요.') + '</p>' +
          '<p class="pz-empty__text">이번 측정 주에 이 난이도까지 조건을 만족한 판이 없습니다. 다른 난이도 탭이나 전체 카테고리에서 골라 보세요.</p>' +
          '<button type="button" class="btn" id="btn-clear-filter">전체 카테고리 보기</button>' +
        '</li>';
      return;
    }

    var solved = (state.progress && state.progress.solved) || {};
    $('#puzzle-list').innerHTML = list.map(function (p, idx) {
      var on = state.current && p.id === state.current.id;
      var names = startLabels(p).join(' → ');
      return '<li><button type="button" class="pz' + (on ? ' is-current' : '') + '" data-id="' + esc(p.id) +
        '" aria-current="' + (on ? 'true' : 'false') + '">' +
        '<span class="pz__no">' + String(idx + 1).padStart(2, '0') + '</span>' +
        '<span class="pz__body">' +
          '<span class="pz__meta">' + esc(categoryShort(p)) + (p.featured ? ' · 대표' : '') +
            ' · 최소 ' + p.minSwaps + '수' + (solved[p.id] ? ' · 완료' : '') + '</span>' +
          '<span class="pz__names">' + esc(names) + '</span>' +
        '</span></button></li>';
    }).join('');
  }

  function renderChrome(analysis) {
    var p = state.current;
    $('#match-count').textContent = analysis.matching.size + ' / ' + p.size;
    $('#moves').textContent = String(state.history.length);
    $('#btn-undo').disabled = state.history.length === 0;
    $('#btn-reset').disabled = state.history.length === 0 && state.selected === null && !state.hintText;
    $('#btn-hint').disabled = analysis.complete;

    var hintEl = $('#hint-line');
    if (state.hintText && !analysis.complete) {
      hintEl.hidden = false;
      hintEl.innerHTML = '<span class="hint-line__tag">힌트</span> ' + esc(state.hintText);
    } else {
      hintEl.hidden = true;
      hintEl.innerHTML = '';
    }

    $('#status').innerHTML = statusMarkup(analysis);

    $('#info-tier').textContent = p.tier + ' · ' + p.size + '칸 · ' + p.categoryName;
    var catLink = $('#cat-link');
    catLink.href = p.categoryUrl;
    catLink.textContent = p.categoryName + ' 카테고리';

    document.title = puzzleTitle(p);
    renderProgress();
  }

  function renderAll(focus) {
    var analysis = analyzeArrangement(state.current, state.ring);
    renderBoard(analysis);
    renderChrome(analysis);
    renderEvidence(analysis);
    renderPicker();

    if (focus) {
      var el = null;
      if (focus.node !== undefined && focus.node !== null) el = $('#board [data-node="' + focus.node + '"]');
      else if (focus.id) el = $('#puzzle-list [data-id="' + focus.id + '"]');
      else if (focus.size) el = $('#tabs [data-size="' + focus.size + '"]');
      if (!el && (focus.id || focus.size)) el = $('#puzzle-list [data-id="' + state.current.id + '"]');
      if (el && el.focus) el.focus({ preventScroll: true });
    }
    return analysis;
  }

  /* ---------- 동작 ---------- */

  function clearHint() {
    state.hintLevel = 0;
    state.hintNodes = [];
    state.hintText = '';
  }

  function clearTransient() {
    clearHint();
    state.justSolved = false;
  }

  function loadPuzzle(p, opts) {
    opts = opts || {};
    state.current = p;
    state.ring = p.start.slice();
    state.selected = null;
    state.history = [];
    state.activeTab = p.size;
    if (state.activeCategory !== 'all' && state.activeCategory !== p.key) state.activeCategory = 'all';
    clearTransient();
    if (location.hash !== '#' + p.id) {
      try { history.replaceState(null, '', '#' + p.id); } catch (e) { /* file:// 등에서는 무시 */ }
    }
    renderAll(opts.focus || null);
  }

  function activateNode(pos) {
    var p = state.current;
    if (state.selected === null) {
      state.selected = pos;
      clearHint();
      state.justSolved = false;
      renderAll({ node: state.ring[pos] });
      return;
    }
    if (state.selected === pos) {
      state.selected = null;
      renderAll({ node: state.ring[pos] });
      return;
    }
    var before = analyzeArrangement(p, state.ring);
    var prevSolved = before.complete;
    var from = state.selected;
    var next = state.ring.slice();
    var tmp = next[from];
    next[from] = next[pos];
    next[pos] = tmp;
    state.history.push(state.ring.slice());
    state.ring = next;
    state.selected = null;
    clearHint();
    var after = analyzeArrangement(p, state.ring);
    state.justSolved = after.complete && !prevSolved;
    if (state.justSolved) recordSolved(p);
    renderAll({ node: state.ring[from] });  // 누른 이름을 따라간다 (그 이름은 from 자리로 이동)
  }

  // 현재 배치에서 완성까지 최소 교환 경로를 BFS로 찾는다 (n ≤ 6 → 상태 ≤ 720)
  function findShortestPath(p, ring, maxDepth) {
    var n = p.size;
    var seen = {};
    seen[ring.join(',')] = true;
    var queue = [{ ring: ring.slice(), path: [] }];
    while (queue.length) {
      var cur = queue.shift();
      if (cur.path.length > 0 && analyzeArrangement(p, cur.ring).complete) return cur.path;
      if (cur.path.length >= maxDepth) continue;
      for (var i = 0; i < n; i++) {
        for (var j = i + 1; j < n; j++) {
          var nxt = cur.ring.slice();
          var t = nxt[i]; nxt[i] = nxt[j]; nxt[j] = t;
          var key = nxt.join(',');
          if (seen[key]) continue;
          seen[key] = true;
          queue.push({ ring: nxt, path: cur.path.concat([[i, j]]) });
        }
      }
    }
    return null;
  }

  function hintStep() {
    var p = state.current;
    var analysis = analyzeArrangement(p, state.ring);
    if (analysis.complete) return;
    var path = findShortestPath(p, state.ring, 5);
    if (path && path.length) {
      var s = path[0];
      var nodeA = state.ring[s[0]];
      var nodeB = state.ring[s[1]];
      state.hintLevel = state.hintLevel === 0 ? 1 : 2;
      var tail = path.length > 1 ? ' (이 배치에서 최소 ' + path.length + '수)' : '';
      if (state.hintLevel === 1) {
        state.hintNodes = [nodeA];
        state.hintText = "‘" + p.nodes[nodeA].label + "’ 자리를 다른 이름과 바꿔 보세요." + tail;
      } else {
        state.hintNodes = [nodeA, nodeB];
        state.hintText = "‘" + p.nodes[nodeA].label + "’ ↔ ‘" + p.nodes[nodeB].label + "’ 자리를 바꿔 보세요." + tail;
      }
    } else {
      state.hintNodes = [];
      state.hintText = '지금 배치에서는 짧은 해법을 찾지 못했어요. 되돌리기로 처음 배치에 돌아가 보세요.';
    }
    renderAll({ node: state.hintNodes.length ? state.hintNodes[0] : null });
  }

  function undo() {
    if (!state.history.length) return;
    state.ring = state.history.pop();
    state.selected = null;
    clearTransient();
    renderAll({ node: state.ring[0] });
  }

  function reset() {
    state.ring = state.current.start.slice();
    state.history = [];
    state.selected = null;
    clearTransient();
    renderAll({ node: state.ring[0] });
  }

  function nextPuzzle() {
    if (!state.puzzles.length) return;
    var idx = state.puzzles.indexOf(state.current);
    var next = state.puzzles[(idx + 1) % state.puzzles.length];
    loadPuzzle(next, { focus: { id: next.id } });
  }

  function selectPuzzle(id) {
    var p = state.byId[id];
    if (!p) return;
    loadPuzzle(p, { focus: { id: p.id } });
  }

  function goNext(id) {
    var p = state.byId[id];
    if (!p) return;
    loadPuzzle(p, null);
    var game = document.querySelector('.game');
    if (game && game.scrollIntoView) {
      try { game.scrollIntoView({ block: 'start' }); } catch (e) { /* ignore */ }
    }
  }

  /* ---------- 데이터 로드 · 느린 응답 · 실패 안내 (v4.1) ---------- */

  var SLOW_TEXT = '데이터를 불러오는 데 시간이 걸리고 있어요. 잠시만 기다려 주세요…';
  var LATE_TEXT = '응답이 너무 늦거나 연결이 불안정해요.';
  var loadState = { seq: 0, slowTimer: null };
  var insightsState = { seq: 0, slowTimer: null };

  // 같은 요청이 겹쳐도 마지막 요청(seq)의 결과만 화면에 반영한다.
  function fetchJsonWithTimeout(url, timeoutMs) {
    var ctrl = (typeof AbortController === 'function') ? new AbortController() : null;
    var timer = null;
    if (ctrl) timer = setTimeout(function () { ctrl.abort(); }, timeoutMs);
    var clear = function () { if (timer) { clearTimeout(timer); timer = null; } };
    return fetch(url, { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) {
        if (!r.ok) { var he = new Error('HTTP ' + r.status); he.code = 'HTTP'; throw he; }
        return r.json().catch(function () { var pe = new Error('JSON parse'); pe.code = 'BAD_JSON'; throw pe; });
      }, function () {
        if (ctrl && ctrl.signal.aborted) {
          var te = new Error('timeout ' + Math.round(timeoutMs / 1000) + 's');
          te.code = 'TIMEOUT';
          throw te;
        }
        var ne = new Error('network');
        ne.code = 'NETWORK';
        throw ne;
      })
      .then(function (data) { clear(); return data; },
            function (err) { clear(); throw err; });
  }

  function loadStatusBox() {
    var box = document.getElementById('load-status');
    if (box) return box;
    var host = document.querySelector('.game');
    if (!host) return null;
    box = document.createElement('div');
    box.id = 'load-status';
    box.className = 'load-status';
    box.setAttribute('role', 'status');
    box.setAttribute('aria-live', 'polite');
    box.hidden = true;
    var before = document.getElementById('load-error');
    if (before && before.parentNode) before.parentNode.insertBefore(box, before);
    else host.appendChild(box);
    return box;
  }

  function showLoadStatus(text) {
    var box = loadStatusBox();
    if (!box) return;
    box.innerHTML = '<span class="load-status__text">' + esc(text) + '</span>';
    box.hidden = false;
  }

  function hideLoadStatus() {
    if (loadState.slowTimer) { clearTimeout(loadState.slowTimer); loadState.slowTimer = null; }
    var box = document.getElementById('load-status');
    if (box) { box.hidden = true; box.innerHTML = ''; }
  }

  function hideLoadError() {
    var box = $('#load-error');
    if (box) { box.hidden = true; box.innerHTML = ''; }
  }

  function showLoadError(err) {
    var box = $('#load-error');
    if (!box) return;
    var late = !!(err && (err.code === 'TIMEOUT' || err.code === 'NETWORK'));
    var detail = (late ? LATE_TEXT + ' ' : '') +
      '잠시 뒤 다시 시도해 주세요. 데이터 파일을 읽지 못해 보드를 열 수 없습니다.';
    box.innerHTML =
      '<p class="load-error__title">퍼즐 데이터를 불러오지 못했어요.</p>' +
      '<p class="load-error__text">' + detail +
      (err && err.message ? ' <span class="load-error__code">(' + esc(err.message) + ')</span>' : '') + '</p>' +
      '<button type="button" class="btn btn--solid" id="btn-retry">다시 시도</button>';
    box.hidden = false;
    var svg = $('#board'); if (svg) svg.innerHTML = '';
    var status = $('#status'); if (status) status.innerHTML = '';
    if (window.console && console.warn) console.warn('[딱 한 바퀴] 데이터 로드 실패:', err && err.message);
  }

  function loadData() {
    var seq = ++loadState.seq;
    hideLoadError();
    hideLoadStatus();
    loadState.slowTimer = setTimeout(function () {
      if (seq !== loadState.seq) return;
      showLoadStatus(SLOW_TEXT);
    }, SLOW_NOTICE_MS);
    fetchJsonWithTimeout(DATA_URL, FETCH_TIMEOUT_MS)
      .then(function (data) {
        if (seq !== loadState.seq) return;
        hideLoadStatus();
        init(data);
      })
      .catch(function (err) {
        if (seq !== loadState.seq) return;
        hideLoadStatus();
        showLoadError(err);
      });
  }

  /* ---------- 데이터 인사이트(insights.json) 확인 — 같은 타임아웃·지연 안내 ---------- */

  function insightsStatusBox() {
    var sec = document.getElementById('insights');
    if (!sec) return null;                      // 개별 판(/play/{id}/)에는 인사이트 섹션이 없다
    var box = document.getElementById('insights-status');
    if (box) return box;
    box = document.createElement('p');
    box.id = 'insights-status';
    box.className = 'load-status load-status--insights';
    box.setAttribute('role', 'status');
    box.setAttribute('aria-live', 'polite');
    box.hidden = true;
    var head = sec.querySelector('.insights__head');
    if (head && head.nextSibling) sec.insertBefore(box, head.nextSibling);
    else sec.appendChild(box);
    return box;
  }

  function hideInsightsStatus() {
    if (insightsState.slowTimer) { clearTimeout(insightsState.slowTimer); insightsState.slowTimer = null; }
    var box = document.getElementById('insights-status');
    if (box) { box.hidden = true; box.innerHTML = ''; box.classList.remove('is-error'); }
  }

  function loadInsights() {
    var box = insightsStatusBox();
    if (!box) return;
    hideInsightsStatus();
    var seq = ++insightsState.seq;
    insightsState.slowTimer = setTimeout(function () {
      if (seq !== insightsState.seq) return;
      box.classList.remove('is-error');
      box.innerHTML = '<span class="load-status__text">' + esc(SLOW_TEXT) + '</span>';
      box.hidden = false;
    }, SLOW_NOTICE_MS);
    fetchJsonWithTimeout(INSIGHTS_URL, FETCH_TIMEOUT_MS)
      .then(function (ins) {
        if (seq !== insightsState.seq) return;
        hideInsightsStatus();
        state.insights = ins;
      })
      .catch(function (err) {
        if (seq !== insightsState.seq) return;
        hideInsightsStatus();
        var late = !!(err && (err.code === 'TIMEOUT' || err.code === 'NETWORK'));
        box.classList.add('is-error');
        box.innerHTML = '<span class="load-status__text">' +
          esc(late ? LATE_TEXT : '데이터 인사이트를 새로 확인하지 못했어요.') +
          ' 아래 정적 내용은 그대로 볼 수 있습니다.</span>' +
          '<button type="button" class="btn btn--solid" id="btn-insights-retry">다시 시도</button>';
        box.hidden = false;
      });
  }

  /* ---------- 이벤트 연결 ---------- */

  function bindEvents() {
    if (state.bound) return;
    state.bound = true;
    var board = $('#board');
    board.addEventListener('click', function (e) {
      var g = e.target.closest ? e.target.closest('.node') : null;
      if (g) activateNode(parseInt(g.getAttribute('data-pos'), 10));
    });
    board.addEventListener('keydown', function (e) {
      var g = e.target.closest ? e.target.closest('.node') : null;
      if (!g) return;
      if (e.key === 'Enter' || e.key === ' ' || e.key === 'Spacebar') {
        e.preventDefault();
        activateNode(parseInt(g.getAttribute('data-pos'), 10));
      } else if (e.key === 'Escape' && state.selected !== null) {
        e.preventDefault();
        state.selected = null;
        renderAll({ node: state.ring[0] });
      }
    });

    $('#btn-hint').addEventListener('click', hintStep);
    $('#btn-undo').addEventListener('click', undo);
    $('#btn-reset').addEventListener('click', reset);

    var dailyBtn = $('#btn-daily');
    if (dailyBtn) dailyBtn.addEventListener('click', function () {
      if (state.daily) loadPuzzle(state.daily, null);
    });

    $('#tabs').addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('.tab') : null;
      if (!b) return;
      state.activeTab = parseInt(b.getAttribute('data-size'), 10);
      renderAll({ size: state.activeTab });
    });
    $('#tabs').addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      var tabs = Array.from($('#tabs').querySelectorAll('.tab'));
      var cur = tabs.indexOf(document.activeElement);
      if (cur === -1) return;
      e.preventDefault();
      var next = tabs[(cur + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
      state.activeTab = parseInt(next.getAttribute('data-size'), 10);
      renderAll({ size: state.activeTab });
    });

    $('#puzzle-list').addEventListener('click', function (e) {
      if (!e.target.closest) return;
      if (e.target.closest('#btn-clear-filter')) {
        state.activeCategory = 'all';
        renderAll({ size: state.activeTab });
        return;
      }
      var b = e.target.closest('.pz');
      if (!b || b.classList.contains('pz-empty')) return;
      selectPuzzle(b.getAttribute('data-id'));
    });

    var catFilter = $('#cat-filter');
    if (catFilter) {
      catFilter.addEventListener('click', function (e) {
        var b = e.target.closest ? e.target.closest('.cat-chip') : null;
        if (!b) return;
        state.activeCategory = b.getAttribute('data-cat') || 'all';
        renderAll({ size: state.activeTab });
      });
    }

    $('#evidence').addEventListener('click', function (e) {
      if (!e.target.closest) return;
      var copyBtn = e.target.closest('#btn-copy');
      if (copyBtn) { copyResult(copyBtn); return; }
      var nextBtn = e.target.closest('[data-next-id]');
      if (nextBtn) { goNext(nextBtn.getAttribute('data-next-id')); return; }
    });

    window.addEventListener('hashchange', function () {
      var id = decodeURIComponent(location.hash.replace(/^#/, ''));
      if (state.byId[id] && state.byId[id] !== state.current) loadPuzzle(state.byId[id], null);
    });
  }

  // 데이터 로드 성공 여부와 무관하게 먼저 붙는 정적 핸들러: 오류 화면의 '다시 시도' · 인사이트 '판 열기'
  function bindStaticEvents() {
    if (state.staticBound) return;
    state.staticBound = true;
    document.addEventListener('click', function (e) {
      if (!e.target.closest) return;
      if (e.target.closest('#btn-retry')) {
        hideLoadError();
        loadData();
        return;
      }
      if (e.target.closest('#btn-insights-retry')) {
        loadInsights();
        return;
      }
      var a = e.target.closest('[data-open-puzzle]');
      if (a && state.byId) {
        var id = a.getAttribute('data-open-puzzle');
        if (state.byId[id]) {
          e.preventDefault();
          goNext(id);
        }
      }
    });
  }

  function init(data) {
    state.data = data;
    state.puzzles = data.puzzles.slice();
    state.byId = {};
    state.puzzles.forEach(function (p) { state.byId[p.id] = p; });
    state.q = data.questions || {};
    state.progress = readProgress();
    state.daily = dailyFor(kstDate().key);

    bindEvents();

    var hashId = decodeURIComponent(location.hash.replace(/^#/, ''));
    var first = state.byId[hashId] || (BOOT.puzzleId && state.byId[BOOT.puzzleId]) || state.daily || state.puzzles[0];
    loadPuzzle(first, null);
  }

  bindStaticEvents();
  loadData();
  loadInsights();
})();
