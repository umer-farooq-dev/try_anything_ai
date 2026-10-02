// Forms with data-confirm ask before submitting (e.g. cancelling a plan); the text is a translation key value.
document.addEventListener('submit', (event) => {
  const form = event.target.closest('form[data-confirm]');
  if (form && !window.confirm(form.dataset.confirm)) event.preventDefault();
});
