(function(){
    var SPRINT_DATA = __SPRINT_DATA__;
    var ORDER = ["Ambuj Lal", "Vishal Vishwaroop", "Aayushi Sinha", "Smriti Satyanarayana", "Anubhuti Khare", "Austin Lai", "Arpit Agrawal", "Abhijeet Sharma", "Richard Black", "Krishnamoorthy Hegde", "Ashok Nayak", "Ashutosh Bhadauriya", "Amrutha Bhat", "Sinchana V", "Deena Kiran MK", "Satyam Kumar Thakur", "Divya Shree H S", "Sayanta Banerjee", "Aswin Animon", "Geertjan Wielenga"];
    var sel = document.getElementById('sprintSelect');
    var svg = document.getElementById('sprintChart');
    var note = document.getElementById('sprintTotalNote');

    Object.keys(SPRINT_DATA).forEach(function(key){
      var opt = document.createElement('option');
      opt.value = key;
      opt.textContent = SPRINT_DATA[key].label;
      sel.appendChild(opt);
    });
    sel.value = Object.keys(SPRINT_DATA)[Object.keys(SPRINT_DATA).length - 1];

    function esc(s){ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;'); }

    function render(key){
      var sprint = SPRINT_DATA[key];
      var rows = ORDER.map(function(name){
        var v = sprint.data[name] || [0,0,0,[0,0,0,0]];
        return { name: name, done: v[0], added: v[1], carried: v[2], carriedBuckets: v[3]||[0,0,0,0], total: v[0]+v[1]+v[2] };
      });
      var maxTotal = Math.max.apply(null, rows.map(function(r){ return r.total; }));
      var grandTotal = rows.reduce(function(s,r){ return s+r.total; }, 0);

      var W = 1010, padL = 190, padR = 60, rowH = 22, gap = 8, padT = 10;
      var plotW = W - padL - padR;
      var H = padT + rows.length*(rowH+gap);
      var scale = function(v){ return maxTotal ? (v/maxTotal*plotW) : 0; };

      var parts = [];
      var y = padT;
      rows.forEach(function(r){
        var x = padL;
        var wDone = scale(r.done), wAdded = scale(r.added), wCarried = scale(r.carried);
        parts.push('<text class="wl-name" x="'+(padL-12)+'" y="'+(y+rowH/2+4).toFixed(1)+'" text-anchor="end">'+esc(r.name)+'</text>');
        parts.push('<rect class="wl-seg wl-done" x="'+x.toFixed(1)+'" y="'+y+'" width="'+wDone.toFixed(1)+'" height="'+rowH+'" rx="3"><title>'+esc(r.name)+' — Resolved in sprint: '+r.done+'</title></rect>');
        x += wDone;
        parts.push('<rect class="wl-seg wl-wip" x="'+x.toFixed(1)+'" y="'+y+'" width="'+wAdded.toFixed(1)+'" height="'+rowH+'"><title>'+esc(r.name)+' — Added in sprint, still open: '+r.added+'</title></rect>');
        x += wAdded;
        parts.push('<rect class="wl-seg wl-todo" x="'+x.toFixed(1)+'" y="'+y+'" width="'+wCarried.toFixed(1)+'" height="'+rowH+'" rx="3"><title>'+esc(r.name)+' — Carried over, still open: '+r.carried+'</title></rect>');
        x += wCarried;
        parts.push('<text class="wl-total" x="'+(x+8).toFixed(1)+'" y="'+(y+rowH/2+4).toFixed(1)+'">'+r.total+'</text>');
        y += rowH+gap;
      });

      svg.setAttribute('viewBox', '0 0 '+W+' '+H);
      svg.innerHTML = parts.join('');
      note.textContent = grandTotal + ' items in scope · ' + sprint.range;
    }

    sel.addEventListener('change', function(){ render(sel.value); });
    render(sel.value);
  })();
