// ADR-041 home page: the muted loop videos play only while on screen, and never for viewers who ask for less motion.
const videos = [...document.querySelectorAll('[data-home-video]')];
const still = window.matchMedia('(prefers-reduced-motion: reduce)');

function settle(video, visible) {
  if (still.matches || !visible) video.pause();
  else video.play().catch(() => {}); // autoplay may be refused (battery saver): the poster frame stays
}

if (videos.length) {
  const watcher = 'IntersectionObserver' in window
    ? new IntersectionObserver((entries) => entries.forEach((e) => settle(e.target, e.isIntersecting)), { threshold: 0.2 })
    : null;
  videos.forEach((video) => (watcher ? watcher.observe(video) : settle(video, true)));
  still.addEventListener?.('change', () => videos.forEach((video) => settle(video, !still.matches)));
}
