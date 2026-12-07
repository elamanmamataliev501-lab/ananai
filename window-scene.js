// The two transparent frame grids share one camera position and ground line.
const entrance = { file: 'teddy-hf-entrance.webp', frames: 64, columns: 8, fps: 12 };
const idle = { file: 'teddy-hf-idle.webp', frames: 50, columns: 8, fps: 12 };
const walkSeconds = 3.5;

function animateWindow(scene) {
  const canvas = scene.querySelector('canvas');
  const pen = canvas.getContext('2d');
  if (!pen || !('IntersectionObserver' in window)) return;
  const poster = scene.querySelector('.window-bear');
  const toggle = scene.querySelector('.window-motion');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const visitKey = 'ananai_teddy_entrance_v3';
  let entered = false;
  let paused = false;
  try {
    entered = sessionStorage.getItem(visitKey) === '1';
    paused = sessionStorage.getItem('ananai_window_paused') === '1';
  } catch {}
  let visible = false;
  let active = null;
  let elapsed = 0;
  let since = null;
  let timer;
  let posterTimer;
  const loads = new Map();
  scene.style.setProperty('--walk-time', walkSeconds + 's');

  function load(clip) {
    if (loads.has(clip)) return;
    loads.set(clip, 'loading');
    const image = new Image();
    image.onload = () => {
      loads.set(clip, image);
      update();
    };
    image.onerror = () => {
      loads.set(clip, 'failed');
      update();
    };
    image.src = new URL('./assets/' + clip.file, import.meta.url).href;
  }

  function select(clip) {
    scene.classList.remove('is-expecting');
    active = clip;
    elapsed = 0;
    since = null;
    canvas.hidden = !clip;
    poster.hidden = Boolean(clip);
    scene.dataset.scene = clip === entrance ? 'entrance' : clip === idle ? 'idle' : 'fallback';
    if (!clip) return;
    const image = loads.get(clip);
    canvas.width = image.naturalWidth / clip.columns;
    canvas.height = image.naturalHeight / Math.ceil(clip.frames / clip.columns);
    draw(0);
  }

  function draw(frame) {
    const w = canvas.width, h = canvas.height;
    const x = (frame % active.columns) * w;
    const y = Math.floor(frame / active.columns) * h;
    pen.clearRect(0, 0, w, h);
    pen.drawImage(loads.get(active), x, y, w, h, 0, 0, w, h);
  }

  function playFrame() {
    const time = elapsed + performance.now() - since;
    const frameTime = 1000 / active.fps;
    const frame = Math.floor(time / frameTime);
    if (active === entrance && frame >= entrance.frames) {
      entered = true;
      try { sessionStorage.setItem(visitKey, '1'); } catch {}
      select(null);
      update();
      return;
    }
    draw(frame % active.frames);
    timer = setTimeout(playFrame, Math.max(1, (frame + 1) * frameTime - time));
  }

  function stopClock() {
    clearTimeout(timer);
    if (since !== null) elapsed += performance.now() - since;
    since = null;
  }

  function update() {
    const enabled = !reduced.matches && !navigator.connection?.saveData;
    const playing = enabled && visible && !document.hidden && !paused;
    scene.classList.toggle('is-animated', enabled);
    scene.classList.toggle('is-playing', playing);
    toggle.hidden = !enabled;
    toggle.setAttribute('aria-pressed', String(paused));
    toggle.title = paused ? 'Продолжить анимацию' : 'Приостановить анимацию';

    if (!playing) {
      stopClock();
      scene.classList.remove('is-expecting');
      if (!enabled) {
        clearTimeout(posterTimer);
        select(null);
      }
      return;
    }
    if (!active) {
      const clip = entered ? idle : entrance;
      load(clip);
      const source = loads.get(clip);
      if (source instanceof HTMLImageElement) {
        clearTimeout(posterTimer);
        scene.classList.remove('is-expecting');
        select(clip);
        if (clip === entrance) load(idle);
      } else if (clip === entrance && source === 'failed') {
        clearTimeout(posterTimer);
        select(null);
        entered = true;
        update();
        return;
      } else if (clip === entrance && !posterTimer) {
        scene.classList.add('is-expecting');
        // Leave a complete, usable window on a slow connection.
        posterTimer = setTimeout(() => scene.classList.remove('is-expecting'), 3500);
      } else if (clip === idle) {
        scene.dataset.scene = 'fallback';
      }
    }
    if (active && since === null) {
      since = performance.now();
      playFrame();
    }
  }

  toggle.addEventListener('click', () => {
    paused = !paused;
    try { sessionStorage.setItem('ananai_window_paused', paused ? '1' : '0'); } catch {}
    update();
  });
  document.addEventListener('visibilitychange', update);
  reduced.addEventListener('change', update);
  navigator.connection?.addEventListener('change', update);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    update();
  }).observe(scene);
  update();
}

const scene = document.querySelector('.shop-window');
if (scene) animateWindow(scene);
