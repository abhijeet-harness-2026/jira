(function(){
    // [key, summary, assignee, issuetype, priority, age_days, duedate]
    var ROWS = __ROWS__;;

    function ageBucket(d){
      if (d == null) return 0;
      if (d < 7) return 0;
      if (d < 30) return 1;
      if (d < 90) return 2;
      return 3;
    }
    var AGE_VAR = ['var(--c-age1)','var(--c-age2)','var(--c-age3)','var(--c-age4)'];

    function esc(s){ return String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
    function escAttr(s){ return esc(s).replace(/"/g,'&quot;'); }
    function fmtDue(s){
      if (!s) return '—';
      var d = new Date(s + 'T00:00:00Z');
      if (isNaN(d.getTime())) return s;
      return d.toLocaleDateString('en-US', { month:'short', day:'numeric', year:'numeric', timeZone:'UTC' });
    }

    var cardsEl = document.getElementById('btCards');
    var bodyEl = document.getElementById('btBody');
    var countEl = document.getElementById('btCount');
    var searchEl = document.getElementById('btSearch');
    var clearEl = document.getElementById('btClear');
    var ths = document.querySelectorAll('#backlog-tracker th[data-sort]');

    var byAssignee = {};
    ROWS.forEach(function(r){
      var a = r[2] || '(Unassigned)';
      if (!byAssignee[a]) byAssignee[a] = { name:a, count:0, buckets:[0,0,0,0] };
      byAssignee[a].count++;
      byAssignee[a].buckets[ageBucket(r[5])]++;
    });
    var assigneeList = Object.keys(byAssignee).map(function(k){ return byAssignee[k]; }).sort(function(x,y){ return y.count - x.count; });

    cardsEl.innerHTML = assigneeList.map(function(a){
      var segs = a.buckets.map(function(c,i){
        if (!c) return '';
        return '<span style="width:' + (c/a.count*100).toFixed(1) + '%;background:' + AGE_VAR[i] + '"></span>';
      }).join('');
      return '<div class="bt-card" data-assignee="' + escAttr(a.name) + '">' +
        '<div class="bt-card-name">' + esc(a.name) + '</div>' +
        '<div class="bt-card-count">' + a.count + '</div>' +
        '<div class="bt-card-bar">' + segs + '</div>' +
      '</div>';
    }).join('');

    var pickedAssignee = null;
    var searchTerm = '';
    var sortCol = 5, sortDir = -1;

    cardsEl.querySelectorAll('.bt-card').forEach(function(card){
      card.addEventListener('click', function(){
        var a = card.getAttribute('data-assignee');
        pickedAssignee = (pickedAssignee === a) ? null : a;
        clearEl.hidden = !pickedAssignee;
        cardsEl.querySelectorAll('.bt-card').forEach(function(c){ c.classList.toggle('active', c.getAttribute('data-assignee') === pickedAssignee); });
        render();
      });
    });
    clearEl.addEventListener('click', function(){
      pickedAssignee = null;
      clearEl.hidden = true;
      cardsEl.querySelectorAll('.bt-card').forEach(function(c){ c.classList.remove('active'); });
      render();
    });
    searchEl.addEventListener('input', function(){ searchTerm = searchEl.value.trim().toLowerCase(); render(); });
    ths.forEach(function(th){
      th.addEventListener('click', function(){
        var col = Number(th.getAttribute('data-sort'));
        if (sortCol === col) { sortDir = -sortDir; } else { sortCol = col; sortDir = 1; }
        render();
      });
    });

    function render(){
      var rows = ROWS.filter(function(r){
        if (pickedAssignee && r[2] !== pickedAssignee) return false;
        if (!searchTerm) return true;
        var hay = (r[0] + ' ' + r[1] + ' ' + r[2]).toLowerCase();
        return hay.indexOf(searchTerm) !== -1;
      });
      rows.sort(function(x,y){
        var a = x[sortCol], b = y[sortCol];
        if (a == null) a = sortCol === 5 ? -1 : '';
        if (b == null) b = sortCol === 5 ? -1 : '';
        if (typeof a === 'number' && typeof b === 'number') return (a - b) * sortDir;
        return String(a).localeCompare(String(b)) * sortDir;
      });
      bodyEl.innerHTML = rows.map(function(r){
        var bucket = ageBucket(r[5]);
        return '<tr>' +
          '<td class="key">' + esc(r[0]) + '</td>' +
          '<td class="bt-summary">' + esc(r[1]) + '</td>' +
          '<td class="owner">' + esc(r[2]) + '</td>' +
          '<td>' + esc(r[3]) + '</td>' +
          '<td><span class="proj-tag">' + esc(r[4] || '—') + '</span></td>' +
          '<td><i class="bt-age-dot" style="background:' + AGE_VAR[bucket] + '"></i>' + (r[5] != null ? r[5] + 'd' : '—') + '</td>' +
          '<td>' + fmtDue(r[6]) + '</td>' +
        '</tr>';
      }).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--ink-3);padding:20px;">No matching tickets.</td></tr>';

      countEl.textContent = rows.length + ' of ' + ROWS.length + ' tickets';

      ths.forEach(function(th){
        var old = th.querySelector('.bt-arrow');
        if (old) old.remove();
        if (Number(th.getAttribute('data-sort')) === sortCol) {
          var arrow = document.createElement('span');
          arrow.className = 'bt-arrow';
          arrow.textContent = sortDir === 1 ? '▲' : '▼';
          th.appendChild(arrow);
        }
      });
    }

    render();
  })();
