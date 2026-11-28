/* Geliştirici paneli: topluluklar, durumlar ve kullanım sayıları.
 * Sunucu verisi DOM'a yalnızca textContent ile eklenir. */
(() => {
  "use strict";

  const $ = (s) => document.querySelector(s);
  let csrf = "";
  const STATUS = { active: "Aktif", pending: "Onay bekliyor", disabled: "Kapalı" };

  function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }

  function alertBox(kind, text) {
    const box = el("div", undefined, `alert ${kind}`);
    box.appendChild(el("strong", text));
    $("#alerts").replaceChildren(box);
  }

  async function api(method, url, body) {
    const opts = { method, credentials: "same-origin", headers: {} };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRF-Token"] = csrf;
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    if (!res.ok) {
      let msg = `İstek başarısız (${res.status}).`;
      try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; } catch (_) { /* */ }
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return res;
  }

  const fmt = (iso) => (iso ? new Date(`${iso}Z`).toLocaleString("tr-TR", { dateStyle: "medium", timeStyle: "short" }) : "—");

  function actionButton(label, onClick, cls = "btn small") {
    const b = el("button", label, cls);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }

  function contactCell(r) {
    const td = el("td", undefined, "contact-cell");
    if (!r.contact_name && !r.contact) { td.textContent = "—"; return td; }
    td.appendChild(el("strong", r.contact_name || "—"));
    if (r.contact_role) td.appendChild(el("div", r.contact_role, "hint"));
    if (r.contact) {
      const a = el("a", r.contact);
      a.href = `mailto:${r.contact}`;
      td.appendChild(el("div")).appendChild(a);
    }
    if (r.contact_phone) {
      const a = el("a", r.contact_phone);
      a.href = `tel:${r.contact_phone.replace(/\s/g, "")}`;
      td.appendChild(el("div")).appendChild(a);
    }
    return td;
  }

  async function setStatus(id, status) {
    await api("POST", `/api/dev/communities/${id}/status`, { status });
    await load();
  }

  async function remove(row) {
    if (!window.confirm(`"${row.name}" ve tüm kayıtları kalıcı olarak silinsin mi?`)) return;
    await api("DELETE", `/api/dev/communities/${row.id}`, {});
    await load();
  }

  async function load() {
    const data = await (await api("GET", "/api/dev/communities")).json();
    $("#dev-persist-warn").hidden = data.persistent;
    const tbody = $("#dev-rows");
    tbody.replaceChildren();
    let total = 0;
    data.communities.forEach((r) => {
      total += r.total;
      const tr = el("tr");
      const name = el("td");
      name.append(el("strong", r.name), el("div", r.slug, "hint"));
      const st = el("td");
      st.appendChild(el("span", STATUS[r.status] || r.status, `status-pill ${r.status}`));
      tr.append(name, st, el("td", String(r.total)), el("td", String(r.last30)),
        el("td", fmt(r.last_used)), el("td", fmt(r.created_at)), contactCell(r));
      const actions = el("td");
      if (r.status !== "active") actions.appendChild(actionButton("Onayla", () => setStatus(r.id, "active").catch(fail), "btn small primary"));
      if (r.status === "active") actions.appendChild(actionButton("Kapat", () => setStatus(r.id, "disabled").catch(fail)));
      actions.appendChild(actionButton("Sil", () => remove(r).catch(fail), "btn small ghost danger"));
      tr.appendChild(actions);
      tbody.appendChild(tr);
    });
    const pending = data.communities.filter((r) => r.status === "pending").length;
    $("#dev-summary").textContent = `${data.communities.length} topluluk · ${pending} onay bekliyor · toplam ${total} belge`;
    $("#dev-login").hidden = true;
    $("#dev-panel").hidden = false;
  }

  function fail(err) {
    if (err.status === 401) { $("#dev-panel").hidden = true; $("#dev-login").hidden = false; }
    alertBox("error", err.message);
  }

  async function login(ev) {
    ev.preventDefault();
    try {
      await api("POST", "/api/dev/login", { password: $("#dev-password").value });
      $("#dev-password").value = "";
      csrf = (await (await api("GET", "/api/session")).json()).csrf;
      $("#alerts").replaceChildren();
      await load();
    } catch (err) {
      fail(err);
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    $("#dev-login-form").addEventListener("submit", login);
    csrf = (await (await api("GET", "/api/session")).json()).csrf;
    try { await load(); } catch (_) { $("#dev-login").hidden = false; }
  });
})();
