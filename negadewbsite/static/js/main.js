(function () {
  'use strict';

  // Dropdown menus (categories, account)
  document.querySelectorAll('[data-dropdown-toggle]').forEach(function (btn) {
    btn.addEventListener('click', function (e) {
      e.stopPropagation();
      var dropdown = btn.closest('.dropdown');
      var wasOpen = dropdown.classList.contains('open');

      document.querySelectorAll('.dropdown.open').forEach(function (d) {
        d.classList.remove('open');
        var t = d.querySelector('[data-dropdown-toggle]');
        if (t) t.setAttribute('aria-expanded', 'false');
      });

      if (!wasOpen) {
        dropdown.classList.add('open');
        btn.setAttribute('aria-expanded', 'true');
      }
    });
  });

  document.addEventListener('click', function (e) {
    if (!e.target.closest('.dropdown')) {
      document.querySelectorAll('.dropdown.open').forEach(function (d) {
        d.classList.remove('open');
        var t = d.querySelector('[data-dropdown-toggle]');
        if (t) t.setAttribute('aria-expanded', 'false');
      });
    }
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      document.querySelectorAll('.dropdown.open').forEach(function (d) {
        d.classList.remove('open');
        var t = d.querySelector('[data-dropdown-toggle]');
        if (t) t.setAttribute('aria-expanded', 'false');
      });
    }
  });

  // Mobile menu toggle
  var mobileToggle = document.querySelector('[data-mobile-toggle]');
  var mobileMenu = document.querySelector('[data-mobile-menu]');
  if (mobileToggle && mobileMenu) {
    mobileToggle.addEventListener('click', function () {
      mobileMenu.classList.toggle('open');
    });
  }

  // Dismissible flash messages + auto-fade
  document.querySelectorAll('[data-dismiss-alert]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var alertBox = btn.closest('.alert');
      if (alertBox) alertBox.remove();
    });
  });

  document.querySelectorAll('.messages-container .alert').forEach(function (el) {
    setTimeout(function () {
      el.style.transition = 'opacity 0.4s ease';
      el.style.opacity = '0';
      setTimeout(function () { el.remove(); }, 400);
    }, 5000);
  });

  // CAPTCHA refresh button
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-captcha-refresh]');
    if (!btn) return;
    var widget = btn.closest('.captcha-widget');
    var img = widget && widget.querySelector('.captcha-image');
    var input = widget && widget.querySelector('input');
    if (!img) return;
    var base = img.getAttribute('src').split('?')[0];
    img.setAttribute('src', base + '?r=' + Date.now());
    if (input) input.value = '';
  });

  // Quantity +/- steppers on product detail
  document.querySelectorAll('[data-qty-minus], [data-qty-plus]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var wrap = btn.closest('.qty-control');
      if (!wrap) return;
      var input = wrap.querySelector('input[type="number"]');
      if (!input) return;
      var current = parseInt(input.value, 10) || 1;
      var min = parseInt(input.min, 10) || 1;
      var max = parseInt(input.max, 10) || 999;
      if (btn.hasAttribute('data-qty-plus')) {
        input.value = Math.min(max, current + 1);
      } else {
        input.value = Math.max(min, current - 1);
      }
    });
  });
})();
