// Only the random request key and the cart fingerprint survive a page reload.
const pendingKey = 'ananai_pending_order_v1';
let pending;
try { pending = JSON.parse(sessionStorage.getItem(pendingKey)); } catch {}

export function pendingOrder() {
  return pending?.key && typeof pending.cart === 'string' ? pending : null;
}

export function rememberOrder(value) {
  pending = value;
  try {
    if (value) sessionStorage.setItem(pendingKey, JSON.stringify(value));
    else sessionStorage.removeItem(pendingKey);
  } catch {}
}

export async function fingerprint(value) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(value)));
  return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
}

export function setupOrderInbox({readPage, isOwner, imageUrl, formatPrice}) {
  const dialog = document.getElementById('ordersDialog');
  const list = document.getElementById('ownerOrdersList');
  const status = document.getElementById('ownerOrdersStatus');
  const next = document.getElementById('ordersOlder');
  const back = document.getElementById('ordersNewer');
  const cursors = [null];
  let cursorIndex = 0, nextCursor = null, ticket = 0, lastData = '';
  const dateFormat = new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Asia/Bishkek', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'
  });

  function tag(name, text) {
    const element = document.createElement(name);
    if (text != null) element.textContent = text;
    return element;
  }

  function orderCard(order) {
    const card = tag('details');
    card.dataset.order = order.id;
    const customer = order.customer;
    const when = dateFormat.format(new Date(order.created_at));
    const total = formatPrice(order.total) + (order.unpriced_units ? ' + по запросу' : '');
    card.append(tag('summary', '№ ' + order.id + ' · ' + customer.name + ' · ' + total),
      tag('p', when + ' (Бишкек) · ' + order.units + ' шт.'),
      tag('p', [customer.phone, customer.city, customer.method, customer.address, customer.point].filter(Boolean).join(' · ')));
    if (customer.comment) card.append(tag('p', customer.comment));
    for (const item of order.items) {
      const row = tag('div');
      row.className = 'order-entry';
      const src = imageUrl(item.image);
      if (src) {
        const img = tag('img');
        img.loading = 'lazy'; img.alt = ''; img.src = src;
        row.append(img);
      }
      const info = tag('div');
      const variant = [item.color, item.size && 'размер ' + item.size].filter(Boolean).join(', ');
      info.append(tag('strong', item.name + (item.art ? ' · ' + item.art : '')),
        tag('small', variant), tag('small', item.quantity + ' шт. · ' +
          (item.price > 0 ? formatPrice(item.quantity * item.price) : 'цена по запросу')));
      row.append(info); card.append(row);
    }
    return card;
  }

  async function load() {
    const current = ++ticket;
    const currentCursor = cursors[cursorIndex];
    try {
      const rows = await readPage(currentCursor);
      if (current !== ticket || !isOwner() || !dialog.open) return;
      const data = JSON.stringify(rows);
      if (data !== lastData) {
        const expanded = new Set(Array.from(list.querySelectorAll('details[open]'), d => d.dataset.order));
        const cards = rows.slice(0, 20).map(order => {
          const card = orderCard(order); card.open = expanded.has(String(order.id)); return card;
        });
        list.replaceChildren(...cards);
        lastData = data;
      }
      nextCursor = rows.length > 20 ? rows[19].id : null;
      back.disabled = cursorIndex === 0;
      next.disabled = nextCursor == null;
      status.textContent = rows.length ? '' : 'Заказов пока нет.';
    } catch {
      if (current === ticket && dialog.open && isOwner()) status.textContent = 'Не удалось загрузить заказы. Нажмите «Обновить».';
    }
  }

  function reset() {
    ++ticket; cursors.splice(1); cursorIndex = 0; nextCursor = null; lastData = '';
    list.replaceChildren(); status.textContent = ''; next.disabled = true; back.disabled = true;
  }

  document.getElementById('ownerOrders').onclick = () => {
    if (!isOwner()) return;
    reset(); dialog.showModal(); status.textContent = 'Загружаем заказы…'; void load();
  };
  document.getElementById('ordersRefresh').onclick = load;
  back.onclick = () => { if (cursorIndex > 0) { cursorIndex--; void load(); } };
  next.onclick = () => {
    if (nextCursor == null) return;
    cursors[++cursorIndex] = nextCursor; nextCursor = null; next.disabled = true; void load();
  };
  dialog.addEventListener('close', reset);
  return () => { if (dialog.open && isOwner() && cursorIndex === 0) void load(); };
}
