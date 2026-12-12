/* Start here. Talks only to the server it came from: one Server-Sent Events connection (/events). The server pushes the
   view when a data file changes. Every string that came from a file is put on the page with textContent (never as
   HTML). */
(function () {
  'use strict';

  var S = { start: null, project: '', query: '', hit: '', openNeeds: {}, openReview: {}, es: null };

  // ------------------------------------------------------------------ small helpers
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); return n; }

  // ------------------------------------------------------------------ the address bar
  // '#start' is All, '#start/<project>' is one project. Anything else is All.
  function readHash() {
    var h = (location.hash || '').replace(/^#/, '');
    try { h = decodeURIComponent(h); } catch (e) { /* a broken %xx: read it as written */ }
    return h.indexOf('start/') === 0 ? h.slice(6) : '';
  }

  // ------------------------------------------------------------------ the live connection
  function connect() {
    if (S.es) { S.es.close(); S.es = null; }
    var es = new EventSource('/events');
    S.es = es;
    es.onopen = function () { setConn('ok', 'live'); };
    es.onerror = function () { setConn('bad', 'reconnecting'); };
    es.addEventListener('update', function (ev) {
      if (S.es !== es) return;
      var d;
      try { d = JSON.parse(ev.data); } catch (e) { return; }
      setConn('ok', 'live');
      if (d.start) { S.start = d.start; renderStart(); }
    });
  }
  function setConn(cls, text) { var c = $('conn'); c.className = 'conn ' + cls; c.textContent = text; }

  // ------------------------------------------------------------------ the Start here view
  // Text from files is put on the page with textContent only. A link is made only for an https address (checked in
  // safeLink).
  function safeLink(url, text) {
    var a = el('a', null, text);
    if (/^https:\/\//.test(url)) { a.href = url; a.rel = 'noopener noreferrer'; a.target = '_blank'; }
    return a;
  }
  function addLinked(parent, text) {
    String(text).split(' ').forEach(function (w, i) {
      if (i) parent.appendChild(document.createTextNode(' '));
      if (/^https:\/\//.test(w)) parent.appendChild(safeLink(w, 'open page'));
      else parent.appendChild(document.createTextNode(w));
    });
  }
  function day(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    return isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit' });
  }
  function liRow(list, parts) {
    var li = el('li');
    parts.forEach(function (p) { if (p) li.appendChild(p); });
    list.appendChild(li);
    return li;
  }
  function span(cls, text) { return el('span', cls, text); }

  // The stale banner: state.json says when it was last updated and after how many hours that is too old.
  function renderStale(st) {
    var stale = $('start-stale');
    stale.hidden = true;
    if (st && st.updated) {
      var t = new Date(st.updated), hrs = (Date.now() - t.getTime()) / 36e5;
      if (!isNaN(hrs) && hrs > st.stale_hours) {
        stale.hidden = false;
        stale.textContent = 'state.json was last updated ' + day(st.updated) + ', more than ' + st.stale_hours + ' hours ago. Time to bring it up to date.';
      }
    }
  }

  // The page has a sidebar of projects and one page at a time : All, one project, or the search results.
  // S.project is the chosen project ('' is All, kept in the address bar), S.query the text in the search box.
  function renderStart() {
    var d = S.start;
    var box = clear($('start-sources'));
    $('start-cols').hidden = !d;
    if (!d) { box.textContent = 'The Start here view is not available from this server.'; return; }
    d.sources.forEach(function (s) {
      var line = el('div');
      line.appendChild(el('b', null, s.name + ': '));
      line.appendChild(document.createTextNode(s.status === 'ok'
        ? 'read ' + day(s.read) + (s.modified ? ', file changed ' + day(s.modified) : '')
        : (s.note || s.status) + (s.read ? ' (looked ' + day(s.read) + ')' : '')));
      box.appendChild(line);
    });
    renderStale(d.state);
    var m = startModel(d);
    if (S.project && !m.by[S.project]) {            // a name in the address bar that is not on the list: All
      S.project = '';
      history.replaceState(null, '', startHash());
    }
    renderSide(m);
    var searching = !!S.query.trim();
    $('start-results').hidden = !searching;
    $('start-all').hidden = searching || !!S.project;
    $('start-project').hidden = searching || !S.project;
    clear($('start-results'));
    clear($('start-project'));
    renderAll(m);
    if (searching) renderResults(m);
    else if (S.project) renderProject(m, S.project);
  }

  // Everything sorted by project. The fixed order comes from the server (d.projects); an item with no known project
  // is Unsorted, one with two shows under both.
  function startModel(d) {
    var st = d.state, order = d.projects || [], by = {}, labels = {};
    order.forEach(function (p) { labels[p.id] = p.label; by[p.id] = { needs: [], todo: [], review: [], running: [], loose: [] }; });
    function homes(list) {
      var known = (list || []).filter(function (p) { return by[p]; });
      return known.length ? known : ['unsorted'];
    }
    function file(key, data, list, kind) {
      var x = { key: key, data: data, at: homes(list) };
      x.at.forEach(function (p) { if (by[p]) by[p][kind].push(x); });
      return x;
    }
    var m = { d: d, st: st, order: order, by: by, labels: labels, needs: [], issues: [], running: [], loose: [] };
    ((st && st.needs_you) || []).forEach(function (n, i) { m.needs.push(file('need:' + (n.id || 'n' + i), n, n.projects, 'needs')); });
    d.issues.forEach(function (n) { m.issues.push(file('issue:' + n.number, n, n.projects, n.review ? 'review' : 'todo')); });
    (d.running || []).forEach(function (n) { m.running.push(file('run:' + n.name, n, n.projects, 'running')); });
    d.loose.forEach(function (n) { m.loose.push(file('loose:' + n.id, n, n.homes, 'loose')); });
    return m;
  }
  function isEmpty(g) { return !(g.needs.length || g.todo.length || g.review.length || g.running.length || g.loose.length); }
  // "also api" on a project page (pid given), or every project it belongs to elsewhere.
  function ptags(parent, m, x, pid) {
    var list = x.at.filter(function (p) { return p !== pid; });
    if (list.length) parent.appendChild(span('ptag', (pid ? 'also ' : '') + list.map(function (p) { return m.labels[p] || p; }).join(', ')));
  }

  function startHash() { return '#start' + (S.project ? '/' + encodeURIComponent(S.project) : ''); }
  function clearSearch() { S.query = ''; $('start-search').value = ''; }
  function chooseProject(pid) {
    clearSearch();
    S.project = pid;
    S.hit = '';
    history.replaceState(null, '', startHash());
    renderStart();
    window.scrollTo(0, 0);
  }
  // A search match was clicked: open its project (the chosen one if it is there), unfold it and scroll to it.
  function openItem(x) {
    var pid = x.at.indexOf(S.project) >= 0 ? S.project : x.at[0];
    if (x.key.indexOf('need:') === 0) S.openNeeds[x.key] = true;
    if (x.data.review) S.openReview[pid] = true;
    chooseProject(pid);
    S.hit = x.key;
    renderStart();
    Array.prototype.forEach.call($('start-project').querySelectorAll('[data-key]'), function (n) {
      if (n.getAttribute('data-key') === x.key) n.scrollIntoView({ block: 'center' });
    });
  }

  function renderSide(m) {
    document.documentElement.style.setProperty('--head', document.querySelector('header.top').offsetHeight + 'px');
    var rows = [{ id: '', label: 'All', needs: m.needs.length, todo: m.issues.filter(function (x) { return !x.data.review; }).length, empty: false }];
    m.order.forEach(function (p) {
      var g = m.by[p.id];
      rows.push({ id: p.id, label: p.label, needs: g.needs.length, todo: g.todo.length, empty: isEmpty(g) });
    });
    var nav = clear($('start-nav'));
    var sel = clear($('start-select'));
    rows.forEach(function (r) {
      var b = el('button', 'side-row' + (r.empty ? ' dim' : ''));
      b.type = 'button';
      b.setAttribute('data-project', r.id);
      if (r.id === S.project) b.setAttribute('aria-current', 'page');
      b.title = r.label + ': ' + r.needs + ' need you, ' + r.todo + ' to do';
      b.appendChild(span('name', r.label));
      b.appendChild(span('cnt', r.needs + ' / ' + r.todo));
      b.addEventListener('click', function () { chooseProject(r.id); });
      nav.appendChild(b);
      var o = el('option', null, r.label + ' (' + r.needs + ' need you, ' + r.todo + ' to do)');
      o.value = r.id;
      sel.appendChild(o);
    });
    sel.value = S.project;
  }

  function needCard(m, x, pid) {
    var n = x.data;
    var det = el('details', 'start-card');
    det.setAttribute('data-key', x.key);
    if (S.hit === x.key) det.classList.add('hit');
    det.open = !!S.openNeeds[x.key];                 // all start folded
    det.addEventListener('toggle', function () { S.openNeeds[x.key] = det.open; });
    var sum = el('summary', null, (n.id ? n.id + '  ' : '') + n.title + ' ');
    ptags(sum, m, x, pid);
    det.appendChild(sum);
    var p1 = el('p'); addLinked(p1, n.why); det.appendChild(p1);
    var p2 = el('p'); p2.appendChild(el('b', null, 'My recommendation: ')); addLinked(p2, n.recommend); det.appendChild(p2);
    var p3 = el('p', 'm'); p3.appendChild(el('b', null, 'If you wait: ')); addLinked(p3, n.wait); det.appendChild(p3);
    return det;
  }
  function row(list, x) {
    var li = el('li', S.hit === x.key ? 'hit' : null);
    li.setAttribute('data-key', x.key);
    list.appendChild(li);
    return li;
  }
  function issueList(m, items, pid) {
    var ul = el('ul', 'plain');
    items.forEach(function (x) {
      var i = x.data, li = row(ul, x);
      li.appendChild(i.url ? safeLink(i.url, '#' + i.number) : document.createTextNode('#' + i.number));
      li.appendChild(document.createTextNode(' ' + i.title + ' '));
      li.appendChild(span('st', i.status));
      ptags(li, m, x, pid);
    });
    return ul;
  }
  function runList(m, ul, items, pid) {
    items.forEach(function (x) {
      var r = x.data, li = row(ul, x);
      li.appendChild(el('b', null, r.name + ' '));
      li.appendChild(document.createTextNode(r.what + ' '));
      li.appendChild(span('st', (r.state || '').toUpperCase()));
      ptags(li, m, x, pid);
      li.appendChild(document.createElement('br'));
      li.appendChild(span('m', ((r.since || '') + ' ' + (r.task ? 'task ' + r.task + '; ' : '') + (r.note || '')).trim()));
    });
    return ul;
  }
  function looseList(m, items, pid) {
    var ul = el('ul', 'plain');
    items.forEach(function (x) {
      var e = x.data, li = row(ul, x);
      li.appendChild(el('b', null, e.id + ' '));
      li.appendChild(span('m', day(e.time) + ' - ' + e.repo + ' - ' + e.source));
      ptags(li, m, x, pid);
      li.appendChild(document.createElement('br'));
      li.appendChild(document.createTextNode(e.text));
      li.appendChild(document.createElement('br'));
      li.appendChild(span('m', 'Suggestion: ' + e.suggest));
    });
    return ul;
  }
  function decidedRow(list, x) {
    var li = el('li');
    li.appendChild(span('m', x.date + ' '));
    li.appendChild(el('b', null, x.q + ': '));
    li.appendChild(document.createTextNode(x.a));
    list.appendChild(li);
  }

  function renderProject(m, pid) {
    var box = $('start-project'), g = m.by[pid], d = m.d;
    box.setAttribute('data-project', pid);
    box.appendChild(el('h2', 'page-title', m.labels[pid]));
    if (!m.st) box.appendChild(el('div', 'empty', d.state_note));
    if (d.issues_note) box.appendChild(el('div', 'small-note', d.issues_note));
    function part(name, title, items) {
      var sec = el('section', 'part');
      sec.setAttribute('data-part', name);
      sec.appendChild(el('h3', null, title + ' (' + items.length + ')'));
      box.appendChild(sec);
      return sec;
    }
    if (g.needs.length) {
      var ns = part('needs', 'Needs you', g.needs);
      g.needs.forEach(function (x) { ns.appendChild(needCard(m, x, pid)); });
    }
    if (g.todo.length) part('todo', 'To do', g.todo).appendChild(issueList(m, g.todo, pid));
    if (g.running.length) part('running', 'Running', g.running).appendChild(runList(m, el('ul', 'plain'), g.running, pid));
    if (g.loose.length) part('loose', 'Loose ends', g.loose).appendChild(looseList(m, g.loose, pid));
    if (g.review.length) {
      var rd = el('details', 'proj-review');
      rd.setAttribute('data-part', 'review');
      rd.open = !!S.openReview[pid];
      rd.addEventListener('toggle', function () { S.openReview[pid] = rd.open; });
      rd.appendChild(el('summary', null, 'Waiting for you to close (' + g.review.length + ')'));
      rd.appendChild(issueList(m, g.review, pid));
      box.appendChild(rd);
    }
    if (isEmpty(g)) box.appendChild(el('div', 'empty', 'Nothing here for this project.'));
  }

  function renderAll(m) {
    var d = m.d, st = m.st;
    // Top 3 right now (only when state.json has a `top` list)
    var top = (st && st.top) || [];
    $('start-top-wrap').hidden = !top.length;
    var tb = clear($('start-top'));
    top.forEach(function (t) {
      var li = el('li');
      li.appendChild(el('b', null, t.title));
      if (t.ref) li.appendChild(span('m', '  ' + t.ref));
      if (t.why) { li.appendChild(document.createElement('br')); var w = span('m'); addLinked(w, t.why); li.appendChild(w); }
      tb.appendChild(li);
    });
    // Counts by project; the name and every count open that project
    $('start-state-note').textContent = st ? '' : d.state_note;
    $('start-projects-note').textContent = d.projects_note;
    $('start-issues-note').textContent = d.issues_note || (d.issues.length + ' open in ' + d.issues_label + '.');
    var body = clear(document.querySelector('#start-table tbody'));
    m.order.forEach(function (p) {
      var g = m.by[p.id], tr = el('tr', isEmpty(g) ? 'dim' : null);
      tr.setAttribute('data-project', p.id);
      [p.label, g.needs.length, g.todo.length, g.running.length, g.loose.length, g.review.length].forEach(function (v, i) {
        var td = el('td', i ? 'num' : null);
        var b = el('button', 'link' + (v === 0 ? ' zero' : ''), v);
        b.type = 'button';
        b.addEventListener('click', function () { chooseProject(p.id); });
        td.appendChild(b);
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    var ln = d.loose.length
      ? d.loose.length + ' loose ends open. Things that came up and were never written down. Sort them into issues, decisions or nothing.'
      : d.loose_note;
    if (d.checkpoint) ln += ' Last checkpoint ' + day(d.checkpoint.time) + ', ' + d.checkpoint.repo + ': ' + d.checkpoint.note;
    $('start-loose-note').textContent = ln;
    // Running now, every project
    var rb = clear($('start-running'));
    if (!m.running.length) rb.appendChild(el('li', 'empty', st ? 'No run is open and nothing is listed as running.' : d.state_note));
    runList(m, rb, m.running, '');
    $('start-runs-note').textContent = d.runs_note;
    $('start-infra').textContent = st ? st.infra_note : '';
    // Decided: one list for all projects, newest first
    var list = clear($('start-decided'));
    $('decided-count').textContent = st ? st.decided.length + ' decided, newest first' : '';
    if (!st) list.appendChild(el('li', 'empty', d.state_note));
    else st.decided.forEach(function (x) { decidedRow(list, x); });
    // Log
    $('start-log-note').textContent = d.log_note;
    var gb = clear($('start-log'));
    d.log.forEach(function (r) {
      var li = el('li');
      li.appendChild(span('m', r.date + ' '));
      li.appendChild(el('b', null, r.who + ' '));
      li.appendChild(document.createTextNode(r.what));
      if (r.where) { li.appendChild(document.createTextNode(' ')); var w = span('m'); addLinked(w, r.where); li.appendChild(w); }
      gb.appendChild(li);
    });
    // Where things are, and the links
    var wb = clear($('start-where'));
    if (!st) wb.appendChild(el('div', 'empty', d.state_note));
    else st.where.forEach(function (g) {
      wb.appendChild(el('h3', null, g.group));
      var ul = el('ul', 'plain');
      g.items.forEach(function (it) {
        var li = el('li');
        li.appendChild(el('b', null, it[0] + ' '));
        addLinked(li, it[1]);
        ul.appendChild(li);
      });
      wb.appendChild(ul);
    });
    var kb = clear($('start-links'));
    if (st) Object.keys(st.links).forEach(function (k) {
      var li = el('li'); li.appendChild(el('b', null, k + ' ')); li.appendChild(document.createTextNode(st.links[k])); kb.appendChild(li);
    });
  }

  // One search box over everything. Matches are grouped by kind; clicking one opens its project.
  function renderResults(m) {
    var box = $('start-results'), d = m.d, st = m.st;
    var q = S.query.trim().toLowerCase();
    function has() { return Array.prototype.join.call(arguments, '\n').toLowerCase().indexOf(q) >= 0; }
    var decided = (st && st.decided) || [];
    var found = [
      ['needs', 'Needs you', m.needs.filter(function (x) { var n = x.data; return has(n.id, n.title, n.why, n.recommend); }),
        function (n) { return (n.id ? n.id + '  ' : '') + n.title; }],
      ['issues', 'Issues', m.issues.filter(function (x) { return has('#' + x.data.number, x.data.title); }),
        function (n) { return '#' + n.number + ' ' + n.title; }],
      ['loose', 'Loose ends', m.loose.filter(function (x) { return has(x.data.id, x.data.text); }),
        function (n) { return n.id + '  ' + n.text; }],
      ['running', 'Running', m.running.filter(function (x) { return has(x.data.name, x.data.what); }),
        function (n) { return n.name + '  ' + n.what; }]];
    var hits = decided.filter(function (x) { return has(x.date, x.q, x.a); });
    box.appendChild(el('h2', 'page-title', 'Search results'));
    if (!st) box.appendChild(el('div', 'empty', d.state_note));
    if (d.issues_note) box.appendChild(el('div', 'small-note', d.issues_note));
    var any = hits.length;
    found.forEach(function (f) {
      if (!f[2].length) return;
      any += f[2].length;
      var sec = el('section', 'part');
      sec.setAttribute('data-found', f[0]);
      sec.appendChild(el('h3', null, f[1] + ' (' + f[2].length + ')'));
      var ul = el('ul', 'plain');
      f[2].forEach(function (x) {
        var li = el('li');
        li.setAttribute('data-match', x.key);
        var b = el('button', 'link', f[3](x.data));
        b.type = 'button';
        b.addEventListener('click', function () { openItem(x); });
        li.appendChild(b);
        if (x.data.status) li.appendChild(span('st', x.data.status));
        ptags(li, m, x, '');
        ul.appendChild(li);
      });
      sec.appendChild(ul);
      box.appendChild(sec);
    });
    if (!any) box.appendChild(el('div', 'empty', 'Nothing matches.'));
    if (st) {
      var sec = el('section', 'part');
      sec.setAttribute('data-found', 'decided');
      sec.appendChild(el('h3', null, 'Decided'));
      sec.appendChild(el('div', 'small-note found-count', hits.length + ' of ' + decided.length + ' decided match'));
      var ul = el('ul', 'plain');
      hits.forEach(function (x) { decidedRow(ul, x); });
      sec.appendChild(ul);
      box.appendChild(sec);
    }
  }

  // ------------------------------------------------------------------ start
  $('start-search').addEventListener('input', function (ev) { S.query = ev.target.value; S.hit = ''; renderStart(); });
  $('start-select').addEventListener('change', function (ev) { chooseProject(ev.target.value); });
  window.addEventListener('hashchange', function () {
    S.project = readHash(); S.hit = ''; clearSearch();
    renderStart();
  });
  window.addEventListener('resize', function () { if (S.start) renderSide(startModel(S.start)); });
  setInterval(function () { if (S.start) renderStale(S.start.state); }, 60000);   // the banner needs no push to appear

  S.project = readHash();
  renderStart();                                  // says 'not available' until the server sends the view
  connect();
})();
