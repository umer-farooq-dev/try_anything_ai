// Ask before submitting forms marked [data-confirm="message"] (e.g. delete admin). CSP-safe: no inline JS.
document.querySelectorAll('form[data-confirm]').forEach((form) => {
  form.addEventListener('submit', (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});
