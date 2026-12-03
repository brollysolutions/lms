// Progressive enhancement for the public landing page. Everything is readable
// without this script: all FAQ answers and portal previews are in the HTML.
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const YELLOW = '#FFD500', INK = '#111111';

// Navigation: solid bar after scrolling, burger menu on small screens.
const nav = $('[data-nav]'), menu = $('[data-menu]'), burger = $('[data-menu-toggle]');
let scrolled = false, menuOpen = false;
function paintNav() {
  nav.style.background = scrolled || menuOpen ? 'rgba(17,17,17,.9)' : 'transparent';
  nav.style.boxShadow = scrolled ? '0 10px 30px -12px rgba(0,0,0,.45)' : 'none';
  nav.style.padding = `${scrolled ? 10 : 22}px 0`;
}
function setMenu(open) {
  menuOpen = open;
  menu.style.display = open ? 'flex' : 'none';
  burger.setAttribute('aria-expanded', String(open));
  burger.textContent = open ? '✕' : '☰';
  paintNav();
}
burger.addEventListener('click', () => setMenu(!menuOpen));
$$('[data-menu-close]').forEach(link => link.addEventListener('click', () => setMenu(false)));

// "Inside the portal" tabs.
const tabs = $$('[data-tab]'), panels = $$('[data-tab-panel]');
function showTab(index, animate) {
  tabs.forEach((tab, i) => {
    const on = i === index;
    tab.setAttribute('aria-selected', String(on));
    tab.style.background = on ? YELLOW : 'transparent';
    tab.style.color = on ? INK : 'rgba(255,255,255,.82)';
    tab.style.borderColor = on ? YELLOW : 'rgba(255,255,255,.2)';
  });
  panels.forEach((panel, i) => { panel.style.display = i === index ? 'grid' : 'none'; });
  if (animate && !reduced) {
    panels[index].animate([{ opacity: 0.15, transform: 'translateY(12px)' }, { opacity: 1, transform: 'none' }],
      { duration: 450, easing: 'cubic-bezier(.2,.7,.2,1)' });
  }
}
tabs.forEach((tab, i) => tab.addEventListener('click', () => showTab(i, true)));
showTab(0, false);

// FAQ accordion: one answer open at a time.
const faqs = $$('[data-faq-toggle]');
function showFaq(index) {
  faqs.forEach((button, i) => {
    const open = i === index, icon = button.lastElementChild;
    button.setAttribute('aria-expanded', String(open));
    button.nextElementSibling.style.gridTemplateRows = open ? '1fr' : '0fr';
    icon.style.background = open ? YELLOW : '#F5F5F5';
    icon.style.transform = open ? 'rotate(45deg)' : 'none';
  });
}
faqs.forEach((button, i) => button.addEventListener('click', () =>
  showFaq(button.getAttribute('aria-expanded') === 'true' ? -1 : i)));
showFaq(0);

// Scroll-driven effects.
const journey = $('[data-ref="journey"]'), fillBar = $('[data-ref="fill"]');
const dots = $$('[data-node-dot]'), motivation = $$('[data-mot]');
function updateJourney() {
  const rect = journey.getBoundingClientRect();
  const progress = Math.max(0, Math.min(1, (window.innerHeight * 0.7 - rect.top) / (rect.height * 0.6)));
  fillBar.style.width = `${(progress * 100).toFixed(1)}%`;
  dots.forEach((dot, i) => {
    const on = progress >= i / Math.max(1, dots.length - 1) - 0.02;
    dot.style.background = on ? YELLOW : '#FFFFFF';
    dot.style.borderColor = on ? INK : '#EBEBEB';
    dot.style.transform = on ? 'scale(1.06)' : 'none';
    dot.style.boxShadow = on ? '0 0 0 8px rgba(255,213,0,.22)' : 'none';
  });
}
function updateMotivation() {
  if (reduced) return;
  const centre = window.innerHeight / 2;
  motivation.forEach(line => {
    const rect = line.getBoundingClientRect();
    const distance = Math.abs(rect.top + rect.height / 2 - centre) / (window.innerHeight * 0.5);
    line.style.opacity = Math.max(0.22, 1 - distance * 0.9).toFixed(2);
  });
}
function revealPass(all) {
  if (reduced) return;
  $$('[data-reveal]:not([data-rv-done])').forEach(el => {
    const inView = all || el.getBoundingClientRect().top < window.innerHeight * 0.92;
    if (!el.hasAttribute('data-rv-init')) {
      el.setAttribute('data-rv-init', '');
      if (inView) { el.setAttribute('data-rv-done', ''); return; }
      const delay = (Number(el.getAttribute('data-reveal')) || 0) * 90;
      el.style.opacity = '0';
      el.style.transform = 'translateY(28px)';
      el.style.transition = `opacity .8s cubic-bezier(.2,.7,.2,1) ${delay}ms, transform .8s cubic-bezier(.2,.7,.2,1) ${delay}ms`;
      return;
    }
    if (inView) { el.style.opacity = '1'; el.style.transform = 'none'; el.setAttribute('data-rv-done', ''); }
  });
}
function onScroll() {
  const next = window.scrollY > 24;
  if (next !== scrolled) { scrolled = next; paintNav(); }
  updateJourney(); updateMotivation(); revealPass();
}
window.addEventListener('scroll', onScroll, { passive: true });
window.addEventListener('resize', onScroll, { passive: true });
onScroll();

// Progress bars in the hero preview.
setTimeout(() => $$('[data-bar]').forEach(bar => { bar.style.width = bar.getAttribute('data-bar'); }), reduced ? 0 : 500);

if (!reduced) {
  $$('[data-float]').forEach((el, i) => el.animate([{ translate: '0 0' }, { translate: '0 -10px' }],
    { duration: 2800 + i * 500, direction: 'alternate', iterations: Infinity, easing: 'ease-in-out' }));

  // Pointer effects: hero tilt, magnetic buttons, card spotlight.
  const hero = $('[data-hero]'), tilt = $('[data-ref="tilt"]');
  let lastMagnet = null, lastSpot = null;
  document.addEventListener('mousemove', event => {
    const heroRect = hero.getBoundingClientRect();
    if (event.clientY >= heroRect.top && event.clientY <= heroRect.bottom) {
      const x = (event.clientX - heroRect.left) / heroRect.width - 0.5;
      const y = (event.clientY - heroRect.top) / heroRect.height - 0.5;
      tilt.style.transform = `rotateY(${x * 10}deg) rotateX(${-y * 8}deg)`;
    }
    const target = event.target instanceof Element ? event.target : null;
    const magnet = target && target.closest('[data-magnetic]');
    if (lastMagnet && lastMagnet !== magnet) lastMagnet.style.transform = '';
    if (magnet) {
      const rect = magnet.getBoundingClientRect();
      magnet.style.transition = 'transform .2s ease-out';
      magnet.style.transform = `translate(${(event.clientX - rect.left - rect.width / 2) * 0.15}px, ${(event.clientY - rect.top - rect.height / 2) * 0.25}px)`;
    }
    lastMagnet = magnet;
    const card = target && target.closest('[data-spot]');
    if (lastSpot && lastSpot !== card) $('[data-spot-layer]', lastSpot).style.opacity = '0';
    if (card) {
      const rect = card.getBoundingClientRect(), layer = $('[data-spot-layer]', card);
      const tint = card.getAttribute('data-dark') === 'true' ? 'rgba(255,213,0,.18)' : 'rgba(17,17,17,.06)';
      layer.style.background = `radial-gradient(340px circle at ${event.clientX - rect.left}px ${event.clientY - rect.top}px, ${tint}, transparent 60%)`;
      layer.style.opacity = '1';
    }
    lastSpot = card;
  });
  document.addEventListener('mouseleave', () => { tilt.style.transform = ''; });
}
