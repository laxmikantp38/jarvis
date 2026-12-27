"""Every script ever run in a page, as fixed strings. No tool takes JavaScript.

Values go in as arguments, never pasted into the source.
"""

from __future__ import annotations

# Added to every page: a link to anything but a web page (mailto:, ms-settings:, an app's own
# scheme) is not followed, so no external program is offered.
BLOCK_EXTERNAL_LINKS = """
(() => {
  const web = /^(https?|javascript|blob|data|about):/i;
  const stop = (e) => {
    const a = e.target && e.target.closest ? e.target.closest('a[href], area[href]') : null;
    if (a && a.href && !web.test(a.href)) { e.preventDefault(); e.stopImmediatePropagation(); }
  };
  window.addEventListener('click', stop, true);
  window.addEventListener('auxclick', stop, true);
})();
"""

BODY_TEXT = "(limit) => (document.body ? document.body.innerText : '').slice(0, limit)"

SCROLL = """
(direction) => {
  const before = Math.round(window.scrollY);
  const page = Math.round(window.innerHeight * 0.85);
  if (direction === 'top') window.scrollTo(0, 0);
  else if (direction === 'bottom') window.scrollTo(0, document.documentElement.scrollHeight);
  else window.scrollBy(0, direction === 'up' ? -page : page);
  return before;
}
"""
SCROLL_Y = "() => Math.round(window.scrollY)"

# What an element really is, read before it is clicked or typed into.
ELEMENT_FACTS = """
(el) => {
  const cut = (v) => (v || '').toString().replace(/\\s+/g, ' ').trim().slice(0, 160);
  const form = el.form || el.closest('form');
  const link = el.closest('a[href]');
  const tag = el.tagName.toLowerCase();
  const type = (el.getAttribute('type') || '').toLowerCase();
  const sensitive = form && form.querySelector(
    'input[type=password], input[autocomplete^="cc-"], input[autocomplete="one-time-code"]');
  const submits = !!form && ((tag === 'button' && (type === '' || type === 'submit')) ||
    (tag === 'input' && (type === 'submit' || type === 'image')));
  const value = tag === 'input' && ['submit', 'button', 'reset'].includes(type) ? el.value : '';
  return {
    tag, type,
    shown: cut(el.innerText || value),
    aria: cut(el.getAttribute('aria-label')),
    title: cut(el.getAttribute('title')),
    name: cut(el.getAttribute('name')),
    id: cut(el.id),
    placeholder: cut(el.getAttribute('placeholder')),
    autocomplete: cut(el.getAttribute('autocomplete')),
    label: cut(Array.from(el.labels || []).map((l) => l.innerText).join(' ')),
    href: link ? link.href : '',
    editable: el.isContentEditable ? 'yes' : '',
    secret_form: submits && sensitive ? 'yes' : '',
  };
}
"""

# Signs that the site is stopping us: a captcha frame, a bot check, a player error.
BLOCK_FACTS = """
() => {
  const seen = (e) => {
    const r = e.getBoundingClientRect();
    return r.width > 40 && r.height > 40;
  };
  const bot = new RegExp(
    'recaptcha/(api2|enterprise)/(anchor|bframe)|hcaptcha[.]com|challenges[.]cloudflare');
  const captcha = Array.from(document.querySelectorAll('iframe[src]')).some(
    (f) => bot.test(f.src) && seen(f));
  const error = Array.from(document.querySelectorAll(
    'ytd-player-error-message-renderer, .ytp-error, yt-playability-error-supported-renderers'))
    .filter(seen).map((e) => e.innerText).join(' ');
  const text = (document.body ? document.body.innerText : '');
  return { captcha: captcha ? 'yes' : '', error: error.slice(0, 500), length: String(text.length),
           text: text.slice(0, 3000), title: document.title || '' };
}
"""

# YouTube's result list, in the order shown. Adverts are marked, channels and shorts not listed.
YOUTUBE_RESULTS = """
() => {
  const rows = [];
  const items = document.querySelectorAll(
    'ytd-video-renderer, ytd-playlist-renderer, ytd-radio-renderer, yt-lockup-view-model');
  for (const item of Array.from(items).slice(0, 60)) {
    const link = item.querySelector(
      'a#video-title[href], h3 a[href*="/watch?"], a[href*="/watch?v="]');
    if (!link) continue;
    const url = new URL(link.href, location.href);
    const heading = item.querySelector('#video-title, h3');
    const channel = item.querySelector(
      'ytd-channel-name #text, #channel-name a, yt-content-metadata-view-model a, ' +
      'yt-content-metadata-view-model span');
    rows.push({
      video: url.searchParams.get('v') || '',
      playlist: url.searchParams.get('list') || '',
      title: (heading && (heading.getAttribute('title') || heading.innerText)) || link.title || '',
      channel: (channel && channel.textContent) || '',
      ad: item.closest('ytd-ad-slot-renderer, ytd-promoted-sparkles-web-renderer') ? 'yes' : '',
    });
  }
  return rows;
}
"""

# The page's main player.
PLAYER_STATE = """
() => {
  const video = document.querySelector('#movie_player video') || document.querySelector('video');
  if (!video) return { present: false };
  const player = document.querySelector('#movie_player');
  const heading = document.querySelector('ytd-watch-metadata h1, h1.title, h1');
  const owner = document.querySelector(
    'ytd-watch-metadata ytd-channel-name a, #owner ytd-channel-name a');
  return {
    present: true,
    paused: video.paused,
    ended: video.ended,
    time: video.currentTime,
    volume: Math.round(video.volume * 100),
    muted: video.muted,
    ad: !!(player && player.classList.contains('ad-showing')),
    title: heading ? heading.innerText.trim() : '',
    channel: owner ? owner.innerText.trim() : '',
  };
}
"""

# One action on the player: play, pause, volume (0-100) or muted (true/false).
PLAYER_DO = """
async ([what, value]) => {
  const video = document.querySelector('#movie_player video') || document.querySelector('video');
  if (!video) return false;
  const player = document.querySelector('#movie_player');
  if (what === 'play') { try { await video.play(); } catch (e) { return false; } }
  if (what === 'pause') video.pause();
  if (what === 'volume') {
    if (player && player.setVolume) player.setVolume(value);
    video.volume = value / 100;
  }
  if (what === 'muted') {
    if (player && player.mute) { value ? player.mute() : player.unMute(); }
    video.muted = value;
  }
  return true;
}
"""

ANY_PLAYING = """
() => Array.from(document.querySelectorAll('video, audio'))
  .some((m) => !m.paused && !m.ended && m.currentTime > 0)
"""
