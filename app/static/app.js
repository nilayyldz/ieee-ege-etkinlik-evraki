/* Etkinlik Evrakı — istemci tarafı.
 * Kişisel veriler (katılımcılar, gözetmen, konuşmacılar) localStorage'a YAZILMAZ.
 * Sunucudan gelen veriler DOM'a yalnızca textContent ile eklenir (XSS'e karşı).
 */
(() => {
  "use strict";

  const STORAGE_KEY = "etkinlik-evraki:v1";
  // Yalnızca kişisel olmayan alanlar hatırlanır.
  const PERSISTED = [
    "etkinlik_adi", "etkinlik_turu", "il", "ilce", "kampus", "yer", "afis",
    "baslama_tarihi", "baslama_saati", "bitis_tarihi", "bitis_saati",
    "ulasim_konaklama", "amac",
  ];
  const MAX_CSV_BYTES = 2 * 1024 * 1024;

  const $ = (sel) => document.querySelector(sel);
  const state = { csrf: "", csv: null, mapping: {}, previewed: false };

  // ---------------------------------------------------------------- yardımcılar
  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  function showAlert(kind, title, items) {
    const box = el("div", undefined, `alert ${kind}`);
    box.appendChild(el("strong", title));
    if (items && items.length) {
      const ul = el("ul");
      items.forEach((t) => ul.appendChild(el("li", t)));
      box.appendChild(ul);
    }
    $("#alerts").appendChild(box);
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function clearAlerts() { $("#alerts").replaceChildren(); }

  async function api(method, url, body) {
    const opts = { method, credentials: "same-origin", headers: {} };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRF-Token"] = state.csrf;
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    if (!res.ok) {
      let detail = `İstek başarısız (${res.status}).`;
      let items = [];
      try {
        const data = await res.json();
        const d = data.detail;
        if (typeof d === "string") detail = d;
        else if (d && typeof d === "object") {
          detail = d.detail || detail;
          items = (d.hatalar || []).map((h) => `${h.alan}: ${h.mesaj}`);
        }
        if (data.hatalar) items = data.hatalar.map((h) => `${h.alan}: ${h.mesaj}`);
      } catch (_) { /* JSON değil */ }
      const err = new Error(detail);
      err.items = items;
      err.status = res.status;
      throw err;
    }
    return res;
  }

  function safeStorage(fn) {
    try { return fn(window.localStorage); } catch (_) { return undefined; }
  }

  // ---------------------------------------------------------------- form verisi
  const form = () => $("#event-form");

  function fieldValue(name) {
    const f = form().elements[name];
    if (!f) return "";
    if (f instanceof RadioNodeList) return f.value;
    return f.value;
  }

  function setFieldValue(name, value) {
    const f = form().elements[name];
    if (!f || value === undefined || value === null) return;
    f.value = value;
  }

  function saveNonPersonal() {
    const data = {};
    PERSISTED.forEach((k) => { data[k] = fieldValue(k); });
    safeStorage((s) => s.setItem(STORAGE_KEY, JSON.stringify(data)));
  }

  function restoreNonPersonal() {
    const raw = safeStorage((s) => s.getItem(STORAGE_KEY));
    if (!raw) return;
    try {
      const data = JSON.parse(raw);
      PERSISTED.forEach((k) => {
        if (typeof data[k] === "string") setFieldValue(k, data[k]);
      });
    } catch (_) { /* bozuk kayıt: yok say */ }
  }

  function speakers() {
    return [...document.querySelectorAll("#speakers .speaker")].map((row) => {
      const o = {};
      row.querySelectorAll("input[data-k]").forEach((i) => { o[i.dataset.k] = i.value.trim(); });
      return o;
    });
  }

  function supervisor() {
    return { ad_soyad: $("#g_ad").value.trim(), telefon: $("#g_tel").value.trim(), tc: $("#g_tc").value.trim() };
  }

  function eventPayload() {
    const opt = (v) => (v ? v : null);
    return {
      etkinlik_adi: fieldValue("etkinlik_adi").trim(),
      etkinlik_turu: fieldValue("etkinlik_turu").trim(),
      il: fieldValue("il").trim() || "İzmir",
      ilce: fieldValue("ilce").trim(),
      kampus: fieldValue("kampus") || "ici",
      yer: fieldValue("yer").trim(),
      afis: fieldValue("afis") === "1",
      baslama_tarihi: fieldValue("baslama_tarihi"),
      baslama_saati: opt(fieldValue("baslama_saati")),
      bitis_tarihi: opt(fieldValue("bitis_tarihi")),
      bitis_saati: opt(fieldValue("bitis_saati")),
      ulasim_konaklama: fieldValue("ulasim_konaklama").trim(),
      amac: fieldValue("amac").trim(),
      konusmacilar: speakers(),
      dilekce_tarihi: fieldValue("dilekce_tarihi"),
      yk_index: Number(fieldValue("yk_index") || 0),
      gozetmen_var: $("#gozetmen_var").checked,
      gozetmen: $("#gozetmen_var").checked ? supervisor() : {},
    };
  }

  // ---------------------------------------------------------------- konuşmacılar
  function addSpeaker() {
    const node = $("#speaker-tpl").content.firstElementChild.cloneNode(true);
    node.querySelector(".remove").addEventListener("click", () => { node.remove(); updateSpeakersHint(); });
    $("#speakers").appendChild(node);
    updateSpeakersHint();
    node.querySelector("input").focus();
  }

  function updateSpeakersHint() {
    const n = document.querySelectorAll("#speakers .speaker").length;
    $("#no-speakers").hidden = n > 0;
    $("#add-speaker").disabled = n >= 10;
  }

  // ---------------------------------------------------------------- amaç önizleme
  let purposeTimer;
  function schedulePurpose() {
    clearTimeout(purposeTimer);
    purposeTimer = setTimeout(async () => {
      const adi = fieldValue("etkinlik_adi").trim();
      const yer = fieldValue("yer").trim();
      if (!adi || !yer) { $("#amac-preview").textContent = "—"; return; }
      try {
        const res = await api("POST", "/api/purpose", { etkinlik_adi: adi, yer });
        const data = await res.json();
        $("#amac-preview").textContent = data.amac || "—";
      } catch (_) { /* önizleme kritik değil */ }
    }, 400);
  }

  // ---------------------------------------------------------------- CSV
  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",", 2)[1] || "");
      reader.onerror = () => reject(new Error("Dosya okunamadı."));
      reader.readAsDataURL(file);
    });
  }

  async function onCsvChange() {
    state.csv = null;
    state.mapping = {};
    state.previewed = false;
    $("#generate-btn").disabled = true;
    $("#mapping").hidden = true;
    const file = $("#csv").files[0];
    if (!file) return;
    clearAlerts();
    if (!/\.csv$/i.test(file.name)) { showAlert("error", "Yalnızca .csv dosyaları kabul edilir."); $("#csv").value = ""; return; }
    if (file.size > MAX_CSV_BYTES) { showAlert("error", "CSV dosyası çok büyük (en fazla 2 MB)."); $("#csv").value = ""; return; }
    state.csv = { filename: file.name.slice(-120), content_b64: await readFileAsBase64(file) };
    await runPreview();
  }

  function renderMapping(data) {
    const box = $("#mapping-fields");
    box.replaceChildren();
    data.fields.forEach((f) => {
      const wrap = el("div", undefined, "field");
      const id = `map-${f.key}`;
      const label = el("label", f.label);
      label.htmlFor = id;
      const sel = el("select");
      sel.id = id;
      sel.appendChild(new Option("(eşleştirme yok)", ""));
      data.headers.forEach((h) => sel.appendChild(new Option(h, h)));
      sel.value = data.mapping[f.key] || "";
      sel.addEventListener("change", () => {
        state.mapping[f.key] = sel.value;
        state.previewed = false;
        $("#generate-btn").disabled = true;
        runPreview();
      });
      wrap.append(label, sel);
      box.appendChild(wrap);
    });
    $("#mapping").hidden = false;
  }

  function renderPreview(data) {
    const tbody = $("#preview-rows");
    tbody.replaceChildren();
    data.rows.forEach((r) => {
      const tr = el("tr");
      [r.sira, r.ogrenci_no, r.tc, r.ad_soyad, r.bolum, r.telefon].forEach((v) => tr.appendChild(el("td", String(v))));
      tbody.appendChild(tr);
    });
    const pages = Math.max(1, Math.ceil(data.count / 30));
    let summary = state.csv
      ? `${data.count} katılımcı · katılım formu ${pages} blok (her blok 30 kişi)`
      : "CSV yüklenmedi: satırları boş, başlıkları dolu bir katılım formu üretilecek.";
    if (data.duplicates_removed) summary += ` · ${data.duplicates_removed} tekrar çıkarıldı`;
    $("#preview-summary").textContent = summary;
    $("#preview").hidden = false;
  }

  async function runPreview() {
    clearAlerts();
    try {
      const res = await api("POST", "/api/preview", {
        csv: state.csv,
        mapping: state.mapping,
        sort_by_name: $("#sort_by_name").checked,
        gozetmen: $("#gozetmen_var").checked ? supervisor() : null,
      });
      const data = await res.json();
      if (state.csv) renderMapping(data);
      renderPreview(data);
      if (data.warnings.length) showAlert("warn", "Uyarılar", data.warnings);
      state.previewed = true;
      $("#generate-btn").disabled = false;
    } catch (err) {
      handleError(err);
    }
  }

  // ---------------------------------------------------------------- üretim
  async function generate(ev) {
    ev.preventDefault();
    if (!state.previewed) { await runPreview(); if (!state.previewed) return; }
    clearAlerts();
    const btn = $("#generate-btn");
    btn.disabled = true;
    btn.textContent = "Hazırlanıyor…";
    try {
      const res = await api("POST", "/api/generate", {
        event: eventPayload(),
        csv: state.csv,
        mapping: state.mapping,
        sort_by_name: $("#sort_by_name").checked,
      });
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = el("a");
      a.href = url;
      a.download = "etkinlik-evraklari.zip";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      const notes = res.headers.get("X-Evrak-Notes") || "";
      showAlert("ok", "Belgeler indirildi.", notes.includes("pdf-failed") ? ["PDF dönüşümü başarısız oldu; yalnızca .docx dosyaları eklendi."] : []);
      saveNonPersonal();
    } catch (err) {
      handleError(err);
    } finally {
      btn.disabled = false;
      btn.textContent = "Belgeleri indir (.zip)";
    }
  }

  function handleError(err) {
    if (err.status === 401) { showLogin(); }
    showAlert("error", err.message || "Bir hata oluştu.", err.items || []);
  }

  // ---------------------------------------------------------------- oturum
  function showLogin() {
    $("#login-view").hidden = false;
    $("#event-form").hidden = true;
    $("#logout").hidden = true;
    $("#password").focus();
  }

  async function login(ev) {
    ev.preventDefault();
    clearAlerts();
    try {
      await api("POST", "/api/login", { password: $("#password").value });
      $("#password").value = "";
      await startApp(true);
    } catch (err) {
      showAlert("error", err.message);
    }
  }

  async function logout() {
    try { await api("POST", "/api/logout", {}); } catch (_) { /* yok say */ }
    window.location.reload();
  }

  async function startApp(authRequired) {
    const res = await api("GET", "/api/config");
    const cfg = await res.json();
    $("#club-name").textContent = cfg.topluluk_adi;
    const sel = $("#yk_index");
    sel.replaceChildren();
    cfg.yonetim_kurulu.forEach((m) => sel.appendChild(new Option(`${m.ad} — ${m.gorev}`, String(m.index))));
    $("#dilekce_tarihi").value = cfg.today;
    restoreNonPersonal();
    if (cfg.warnings.length) showAlert("warn", cfg.using_example ? "Örnek yapılandırma kullanılıyor" : "Yapılandırma uyarıları", cfg.warnings);
    if (!cfg.pdf_available) $("#generate-btn").title = "Sunucuda LibreOffice yok: yalnızca .docx üretilecek.";
    $("#login-view").hidden = true;
    $("#event-form").hidden = false;
    $("#logout").hidden = !authRequired;
    updateSpeakersHint();
    schedulePurpose();
  }

  async function init() {
    try {
      const res = await api("GET", "/api/session");
      const s = await res.json();
      state.csrf = s.csrf;
      if (s.auth_required && !s.authenticated) showLogin();
      else await startApp(s.auth_required);
    } catch (err) {
      showAlert("error", "Uygulama başlatılamadı.", [err.message]);
    }
  }

  // ---------------------------------------------------------------- olaylar
  document.addEventListener("DOMContentLoaded", () => {
    $("#login-form").addEventListener("submit", login);
    $("#logout").addEventListener("click", logout);
    $("#add-speaker").addEventListener("click", addSpeaker);
    $("#gozetmen_var").addEventListener("change", (e) => { $("#gozetmen-fields").hidden = !e.target.checked; });
    $("#csv").addEventListener("change", onCsvChange);
    $("#sort_by_name").addEventListener("change", () => { if (state.csv) runPreview(); });
    $("#preview-btn").addEventListener("click", runPreview);
    $("#event-form").addEventListener("submit", generate);
    ["etkinlik_adi", "yer"].forEach((id) => $(`#${id}`).addEventListener("input", schedulePurpose));
    $("#event-form").addEventListener("change", (e) => {
      if (PERSISTED.includes(e.target.name)) saveNonPersonal();
    });
    init();
  });
})();
