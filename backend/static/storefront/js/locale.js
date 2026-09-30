// Header switchers submit on change; the <noscript> button covers browsers without JavaScript.
for (const form of document.querySelectorAll('form.locale-switcher')) {
  for (const select of form.querySelectorAll('select')) {
    select.addEventListener('change', () => form.requestSubmit());
  }
}
