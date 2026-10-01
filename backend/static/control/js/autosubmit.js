// Submit a form as soon as a [data-autosubmit] control changes (e.g. the users status toggle). CSP-safe: no inline JS.
document.querySelectorAll('[data-autosubmit]').forEach((input) => {
  input.addEventListener('change', () => input.form.requestSubmit());
});
