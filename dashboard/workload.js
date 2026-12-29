function wlShow(which){
    document.getElementById('wl-2026').style.display = (which === '2026') ? '' : 'none';
    document.getElementById('wl-all').style.display = (which === 'all') ? '' : 'none';
    document.querySelectorAll('.wl-toggle-btn').forEach(function(b){
      b.classList.toggle('active', b.getAttribute('data-wl') === which);
    });
  }
