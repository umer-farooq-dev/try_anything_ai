// Submit a form as soon as a [data-autosubmit] control changes (privacy toggles). CSP-safe: no inline JS.
document.querySelectorAll('[data-autosubmit]').forEach((input) => {
  input.addEventListener('change', () => input.form.requestSubmit());
});
