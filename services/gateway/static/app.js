const state = {
  token: localStorage.getItem("orderflow_token") || "",
  user: null,
  products: [],
  cart: {}, // productId -> quantity
  pollTimer: null,
};

const fmtMoney = (v) =>
  Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || "Erro na requisição.");
  }
  return data;
}

async function refreshHealth() {
  try {
    const data = await api("/api/health");
    const bar = document.getElementById("health-bar");
    const pills = [
      `<span class="health-pill up">Gateway: UP</span>`,
      ...Object.entries(data.nodes).map(([k, v]) => {
        const cls = v.status === "UP" ? "up" : "down";
        const label = k.replace("_", " ").toUpperCase();
        return `<span class="health-pill ${cls}" title="${v.protocol} (${v.target})">${label}: ${v.status}</span>`;
      }),
    ];
    bar.innerHTML = pills.join("");
  } catch {
    document.getElementById("health-bar").innerHTML =
      `<span class="health-pill down">Gateway indisponível</span>`;
  }
}

async function refreshProducts() {
  const data = await api("/api/products");
  state.products = data.products;
  renderProducts();
  renderCart();
}

function renderProducts() {
  const container = document.getElementById("products-list");
  container.innerHTML = state.products
    .map(
      (p) => `
      <div class="product-item">
        <div>
          <h4>${p.name}</h4>
          <p>${p.description}</p>
        </div>
        <div class="product-meta">
          <strong>${fmtMoney(p.price)}</strong>
          <span class="muted">Estoque: ${p.stock}</span>
        </div>
        <button class="btn-secondary" ${p.stock <= 0 ? "disabled" : ""} onclick="addToCart(${p.id})">
          + Adicionar
        </button>
      </div>`
    )
    .join("");
}

window.addToCart = (productId) => {
  const prod = state.products.find((p) => p.id === productId);
  if (!prod) return;
  const current = state.cart[productId] || 0;
  if (current < prod.stock) {
    state.cart[productId] = current + 1;
    renderCart();
  }
};

window.removeFromCart = (productId) => {
  if (!state.cart[productId]) return;
  state.cart[productId] -= 1;
  if (state.cart[productId] <= 0) delete state.cart[productId];
  renderCart();
};

function renderCart() {
  const box = document.getElementById("cart-items");
  const entries = Object.entries(state.cart);
  let total = 0;

  if (entries.length === 0) {
    box.innerHTML = "Nenhum item selecionado.";
    document.getElementById("cart-total").textContent = fmtMoney(0);
    document.getElementById("submit-order-btn").disabled = true;
    return;
  }

  box.innerHTML = entries
    .map(([pid, qty]) => {
      const p = state.products.find((x) => x.id === Number(pid));
      if (!p) return "";
      const sub = p.price * qty;
      total += sub;
      return `
        <div class="cart-row">
          <span>${qty}x ${p.name} (${fmtMoney(sub)})</span>
          <button class="btn-ghost" onclick="removeFromCart(${p.id})">Remover</button>
        </div>`;
    })
    .join("");

  document.getElementById("cart-total").textContent = fmtMoney(total);
  document.getElementById("submit-order-btn").disabled = false;
}

async function refreshOrders() {
  if (!state.token) return;
  const data = await api("/api/orders");
  const container = document.getElementById("orders-list");
  if (!data.orders.length) {
    container.innerHTML = `<p class="muted">Nenhum pedido criado ainda.</p>`;
    return;
  }
  container.innerHTML = data.orders
    .map(
      (o) => `
      <div class="order-card">
        <div class="order-top">
          <strong>Pedido #${o.id} • ${fmtMoney(o.total_amount)}</strong>
          <span class="status-badge status-${o.status}">${o.status}</span>
        </div>
        <div class="muted">
          Cliente: ${o.user_email} • Método: ${o.payment_method}
          ${o.processed_by ? `• Nó worker: <strong>${o.processed_by}</strong>` : ""}
        </div>
        <div class="muted" style="margin-top:4px">${o.notes}</div>
      </div>`
    )
    .join("");
}

async function refreshEvents() {
  const data = await api("/api/events?limit=25");
  const container = document.getElementById("events-list");
  if (!data.events.length) {
    container.innerHTML = `<p class="muted">Aguardando eventos no barramento ZeroMQ...</p>`;
    return;
  }
  container.innerHTML = data.events
    .map(
      (ev) => `
      <div class="event-card">
        <div class="order-top">
          <span class="event-topic">${ev.topic}</span>
          <span class="muted">${ev.node_id}</span>
        </div>
        <div>${ev.summary}</div>
      </div>`
    )
    .join("");
}

function setAuthUI(authenticated) {
  document.getElementById("auth-section").classList.toggle("hidden", authenticated);
  document.getElementById("app-section").classList.toggle("hidden", !authenticated);
  document.getElementById("user-pill").classList.toggle("hidden", !authenticated);

  if (authenticated && state.user) {
    document.getElementById("user-label").textContent = `${state.user.name} (${state.user.email})`;
    refreshProducts();
    refreshOrders();
    refreshEvents();
    if (!state.pollTimer) {
      state.pollTimer = setInterval(() => {
        refreshHealth();
        refreshOrders();
        refreshEvents();
        refreshProducts();
      }, 2000);
    }
  } else if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

async function bootstrapSession() {
  refreshHealth();
  if (!state.token) {
    setAuthUI(false);
    return;
  }
  try {
    const data = await api("/api/auth/me");
    state.user = data.user;
    setAuthUI(true);
  } catch {
    state.token = "";
    localStorage.removeItem("orderflow_token");
    setAuthUI(false);
  }
}

// ---------- Eventos de UI ----------

document.getElementById("tab-login").addEventListener("click", () => {
  document.getElementById("tab-login").classList.add("active");
  document.getElementById("tab-register").classList.remove("active");
  document.getElementById("login-form").classList.remove("hidden");
  document.getElementById("register-form").classList.add("hidden");
});

document.getElementById("tab-register").addEventListener("click", () => {
  document.getElementById("tab-register").classList.add("active");
  document.getElementById("tab-login").classList.remove("active");
  document.getElementById("register-form").classList.remove("hidden");
  document.getElementById("login-form").classList.add("hidden");
});

document.getElementById("demo-fill-btn").addEventListener("click", () => {
  document.getElementById("login-email").value = "demo@orderflow.dev";
  document.getElementById("login-password").value = "demo123";
});

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = document.getElementById("auth-msg");
  msg.textContent = "";
  try {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email: document.getElementById("login-email").value,
        password: document.getElementById("login-password").value,
      }),
    });
    state.token = data.token;
    state.user = data.user;
    localStorage.setItem("orderflow_token", data.token);
    setAuthUI(true);
  } catch (err) {
    msg.className = "feedback err";
    msg.textContent = err.message;
  }
});

document.getElementById("register-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = document.getElementById("auth-msg");
  msg.textContent = "";
  try {
    const data = await api("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("reg-name").value,
        email: document.getElementById("reg-email").value,
        password: document.getElementById("reg-password").value,
      }),
    });
    state.token = data.token;
    state.user = data.user;
    localStorage.setItem("orderflow_token", data.token);
    setAuthUI(true);
  } catch (err) {
    msg.className = "feedback err";
    msg.textContent = err.message;
  }
});

document.getElementById("logout-btn").addEventListener("click", () => {
  state.token = "";
  state.user = null;
  state.cart = {};
  localStorage.removeItem("orderflow_token");
  setAuthUI(false);
});

document.getElementById("refresh-products-btn").addEventListener("click", refreshProducts);

document.getElementById("submit-order-btn").addEventListener("click", async () => {
  const msg = document.getElementById("order-msg");
  msg.textContent = "";
  const items = Object.entries(state.cart).map(([product_id, quantity]) => ({
    product_id: Number(product_id),
    quantity,
  }));
  const payment_method = document.getElementById("payment-method").value;
  try {
    const data = await api("/api/orders", {
      method: "POST",
      body: JSON.stringify({ payment_method, items }),
    });
    state.cart = {};
    renderCart();
    msg.className = "feedback ok";
    msg.textContent = `Pedido #${data.order.id} enviado para a fila ZeroMQ! Aguarde o worker processar...`;
    refreshOrders();
    refreshProducts();
    refreshEvents();
  } catch (err) {
    msg.className = "feedback err";
    msg.textContent = err.message;
  }
});

bootstrapSession();
