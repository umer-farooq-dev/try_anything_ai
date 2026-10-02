// Signup wall (P5-T12): shown when the server answers GUEST_LIMIT_SIGNUP_REQUIRED, or when a page dispatches
// `ta:signup-wall`. Texts are rendered server-side from translation keys in partials/signup_wall.html.

import { track } from './analytics.js';

const wall = document.getElementById('signup-wall');

export function showSignupWall(reason = 'limit') {
  if (!wall) return;
  track('SIGNUP_WALL_SHOWN', { properties: { reason } });
  new window.bootstrap.Modal(wall).show();
}

document.addEventListener('ta:signup-wall', (event) => showSignupWall(event.detail?.reason));
