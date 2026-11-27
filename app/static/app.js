/* Etkinlik Evrakı — istemci tarafı.
 * Kişisel veriler (katılımcılar, gözetmen, konuşmacılar, özgeçmişler) localStorage'a
 * YAZILMAZ. Sunucudan gelen veriler DOM'a yalnızca textContent ile eklenir (XSS'e karşı).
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
  const MAX_CV_BYTES = 5 * 1024 * 1024;
  const CV_EXT = /\.(pdf|docx|png|jpe?g|webp)$/i;
  const IMG = (name) => `/static/img/${name}`;

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const state = { csrf: "", csv: null, mapping: {}, previewed: false, pdf: false, amacTouched: false };

  // ---------------------------------------------------------------- yardımcılar
  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  const MASCOT_FOR = { error: "soru.webp", warn: "soru.webp", ok: "parti.webp" };

  function showAlert(kind, title, items, mascot) {
    const box = el("div", undefined, `alert ${kind}`);
    const img = el("img");
    img.src = IMG(mascot || MASCOT_FOR[kind]);
    img.alt = "";
    const body = el("div");
    body.appendChild(el("strong", title));
    if (items && items.length) {
      const ul = el("ul");
      items.forEach((t) => ul.appendChild(el("li", t)));
      body.appendChild(ul);
    }
    box.append(img, body);
    $("#alerts").appendChild(box);
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function clearAlerts() { $("#alerts").replaceChildren(); }

  function formatSize(bytes) {
    return bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
  }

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
      if (res.status === 413) detail = "Gönderilen dosyalar çok büyük.";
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

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",", 2)[1] || "");
      reader.onerror = () => reject(new Error("Dosya okunamadı."));
      reader.readAsDataURL(file);
    });
  }

  // ---------------------------------------------------------------- form verisi
  const form = () => $("#event-form");

  function fieldValue(name) {
    const f = form().elements[name];
    return f ? f.value : "";
  }

  function setFieldValue(name, value) {
    const f = form().elements[name];
    if (f && typeof value === "string") f.value = value;
  }

  function saveNonPersonal() {
    const data = {};
    PERSISTED.forEach((k) => { data[k] = fieldValue(k); });
    if (!state.amacTouched) data.amac = "";  // otomatik metin saklanmaz, yeniden üretilir
    safeStorage((s) => s.setItem(STORAGE_KEY, JSON.stringify(data)));
  }

  function restoreNonPersonal() {
    const raw = safeStorage((s) => s.getItem(STORAGE_KEY));
    if (!raw) return;
    try {
      const data = JSON.parse(raw);
      PERSISTED.forEach((k) => setFieldValue(k, data[k]));
      state.amacTouched = Boolean(data.amac);
      $("#amac-reset").hidden = !state.amacTouched;
    } catch (_) { /* bozuk kayıt: yok say */ }
  }

  function supervisor() {
    return { ad_soyad: $("#g_ad").value.trim(), telefon: $("#g_tel").value.trim(), tc: $("#g_tc").value.trim() };
  }

  async function speakers() {
    const rows = $$("#speakers .speaker");
    return Promise.all(rows.map(async (row) => {
      const o = { ege_mensubu: $(".ege", row).checked };
      $$("input[data-k]", row).forEach((i) => { o[i.dataset.k] = i.value.trim(); });
      const file = row._cvFile;
      if (file && !o.ege_mensubu) {
        o.cv = { filename: file.name.slice(-120), content_b64: await readFileAsBase64(file) };
      }
      return o;
    }));
  }

  async function eventPayload() {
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
      konusmacilar: await speakers(),
      dilekce_tarihi: fieldValue("dilekce_tarihi"),
      yk_index: Number(fieldValue("yk_index") || 0),
      gozetmen_var: $("#gozetmen_var").checked,
      gozetmen: $("#gozetmen_var").checked ? supervisor() : {},
    };
  }

  // ---------------------------------------------------------------- konuşmacılar
  function renumberSpeakers() {
    const rows = $$("#speakers .speaker");
    rows.forEach((row, i) => { $(".speaker-no", row).textContent = `${i + 1}. konuşmacı`; });
    $("#no-speakers").hidden = rows.length > 0;
    $("#add-speaker").disabled = rows.length >= 10;
  }

  function addSpeaker() {
    const node = $("#speaker-tpl").content.firstElementChild.cloneNode(true);
    const zone = $(".cv-zone", node);
    const label = $(".cv-label", node);
    $(".remove", node).addEventListener("click", () => { node.remove(); renumberSpeakers(); });
    $(".ege", node).addEventListener("change", (e) => node.classList.toggle("internal", e.target.checked));
    $(".cv", node).addEventListener("change", (e) => {
      const file = e.target.files[0];
      node._cvFile = null;
      zone.classList.remove("has-file");
      label.textContent = "Özgeçmiş ekle (PDF, Word veya ekran görüntüsü)";
      if (!file) return;
      if (!CV_EXT.test(file.name)) { showAlert("error", "Özgeçmiş PDF, Word (.docx) veya ekran görüntüsü (PNG/JPG) olmalı."); e.target.value = ""; return; }
      if (file.size > MAX_CV_BYTES) { showAlert("error", "Özgeçmiş dosyası en fazla 5 MB olabilir."); e.target.value = ""; return; }
      node._cvFile = file;
      zone.classList.add("has-file");
      label.textContent = `✓ ${file.name} (${formatSize(file.size)})`;
    });
    setupDropzone(zone);
    $("#speakers").appendChild(node);
    renumberSpeakers();
    $("input[data-k]", node).focus();
  }

  function setupDropzone(zone) {
    ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, () => zone.classList.add("drag")));
    ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, () => zone.classList.remove("drag")));
  }

  // ---------------------------------------------------------------- amaç önizleme
  let purposeTimer;
  function schedulePurpose() {
    clearTimeout(purposeTimer);
    purposeTimer = setTimeout(async () => {
      if (state.amacTouched) return;  // kullanıcı metni kendisi düzenlediyse dokunma
      const adi = fieldValue("etkinlik_adi").trim();
      const yer = fieldValue("yer").trim();
      if (!adi || !yer) { $("#amac").value = ""; return; }
      try {
        const res = await api("POST", "/api/purpose", { etkinlik_adi: adi, yer });
        if (!state.amacTouched) $("#amac").value = (await res.json()).amac || "";
      } catch (_) { /* otomatik metin kritik değil */ }
    }, 400);
  }

  // ---------------------------------------------------------------- CSV
  async function onCsvChange() {
    state.csv = null;
    state.mapping = {};
    state.previewed = false;
    $("#mapping").hidden = true;
    $("#preview").hidden = true;
    const zone = $("#csv").closest(".dropzone");
    zone.classList.remove("has-file");
    $("#csv-label").textContent = "CSV dosyası seç";
    const file = $("#csv").files[0];
    if (!file) return;
    clearAlerts();
    if (!/\.csv$/i.test(file.name)) { showAlert("error", "Yalnızca .csv dosyaları kabul edilir."); $("#csv").value = ""; return; }
    if (file.size > MAX_CSV_BYTES) { showAlert("error", "CSV dosyası çok büyük (en fazla 2 MB)."); $("#csv").value = ""; return; }
    state.csv = { filename: file.name.slice(-120), content_b64: await readFileAsBase64(file) };
    zone.classList.add("has-file");
    $("#csv-label").textContent = `✓ ${file.name}`;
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
    const blocks = Math.max(1, Math.ceil(data.count / 30));
    let summary = `${data.count} katılımcı · katılım formu ${blocks} blok (her blok 30 kişi)`;
    if (data.duplicates_removed) summary += ` · ${data.duplicates_removed} tekrar çıkarıldı`;
    $("#preview-summary").textContent = summary;
    $("#preview").hidden = !state.csv;
  }

  async function runPreview({ quiet = false } = {}) {
    if (!quiet) clearAlerts();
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
  }

  // ---------------------------------------------------------------- indirme
  function filenameFrom(res, fallback) {
    const cd = res.headers.get("Content-Disposition") || "";
    const utf8 = /filename\*=UTF-8''([^;]+)/.exec(cd);
    if (utf8) { try { return decodeURIComponent(utf8[1]); } catch (_) { /* düz ada dön */ } }
    const m = /filename="([^"]+)"/.exec(cd);
    return m ? m[1] : fallback;
  }

  function saveBlob(blob, name) {
    const url = URL.createObjectURL(blob);
    const a = el("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }

  function missingCvWarnings() {
    return $$("#speakers .speaker")
      .map((row, i) => (!$(".ege", row).checked && !row._cvFile && $("input[data-k]", row).value.trim() ? `${i + 1}. konuşmacı için özgeçmiş eklenmedi.` : null))
      .filter(Boolean);
  }

  async function download(output) {
    clearAlerts();
    const busy = $("#busy");
    busy.hidden = false;
    try {
      if (!state.previewed) await runPreview({ quiet: true });
      const res = await api("POST", "/api/generate", {
        event: await eventPayload(),
        csv: output.startsWith("bilgilendirme") ? null : state.csv,
        mapping: state.mapping,
        sort_by_name: $("#sort_by_name").checked,
        output,
      });
      const name = filenameFrom(res, "etkinlik-evraki");
      saveBlob(await res.blob(), name);
      const notes = [];
      if (output.startsWith("dilekce") || output.startsWith("bilgilendirme")) notes.push(...missingCvWarnings());
      if (output === "dilekce_docx" && $$("#speakers .speaker").some((r) => r._cvFile)) {
        notes.push("Word dilekçeye özgeçmişler eklenmez; özgeçmişler için PDF dilekçeyi kullanın.");
      }
      showAlert("ok", `Hazır! ${name} indirildi.`, notes);
      saveNonPersonal();
    } catch (err) {
      handleError(err);
    } finally {
      busy.hidden = true;
    }
  }

  function handleError(err) {
    if (err.status === 401) showLogin();
    showAlert("error", err.message || "Bir hata oluştu.", err.items || []);
  }

  async function loadDemoCsv() {
    const res = await fetch("/api/demo/example-csv", { credentials: "same-origin" });
    if (!res.ok) { showAlert("error", "Örnek liste yüklenemedi."); return; }
    const file = new File([await res.blob()], "katilimcilar.example.csv", { type: "text/csv" });
    const dt = new DataTransfer();
    dt.items.add(file);
    $("#csv").files = dt.files;
    await onCsvChange();
    $("#sec-katilimci").scrollIntoView({ behavior: "smooth" });
  }

  // ---------------------------------------------------------------- oturum
  function showLogin() {
    $("#login-view").hidden = false;
    $("#event-form").hidden = true;
    $("#logout").hidden = true;
    $("#mobile-bar").hidden = true;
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
    $("#event-form").hidden = true;
    $("#mobile-bar").hidden = true;
    clearAlerts();
    showAlert("ok", "Görüşmek üzere!", [], "baybay.webp");
    setTimeout(() => window.location.reload(), 1200);
  }

  function watchDownloadSection() {
    if (!("IntersectionObserver" in window)) return;
    const bar = $("#mobile-bar");
    new IntersectionObserver((entries) => {
      entries.forEach((e) => { bar.hidden = e.isIntersecting || $("#event-form").hidden; });
    }, { threshold: 0.1 }).observe($("#sec-indir"));
  }

  async function startApp(authRequired) {
    const cfg = await (await api("GET", "/api/config")).json();
    $("#club-name").textContent = cfg.topluluk_adi;
    const sel = $("#yk_index");
    sel.replaceChildren();
    cfg.yonetim_kurulu.forEach((m) => sel.appendChild(new Option(`${m.ad} — ${m.gorev}`, String(m.index))));
    $("#dilekce_tarihi").value = cfg.today;
    restoreNonPersonal();
    state.pdf = cfg.pdf_available;
    $$('[data-output$="_pdf"]').forEach((b) => {
      b.disabled = !state.pdf;
      if (!state.pdf) b.title = "Sunucuda PDF üretimi kapalı";
    });
    $("#pdf-hint").textContent = state.pdf
      ? "Telefondan doğrudan yazdırmak için PDF'i seçin. Değişiklik yapmak isterseniz Word'ü indirin."
      : "Bu sunucuda PDF üretimi kapalı; şimdilik Word (.docx) olarak indirebilirsiniz.";
    if (cfg.demo) {
      $("#demo-banner").hidden = false;
      $("#demo-csv").addEventListener("click", loadDemoCsv);
    }
    if (!cfg.demo && cfg.warnings.length) showAlert("warn", cfg.using_example ? "Örnek yapılandırma kullanılıyor" : "Yapılandırma uyarıları", cfg.warnings);
    $("#login-view").hidden = true;
    $("#event-form").hidden = false;
    $("#mobile-bar").hidden = false;
    $("#logout").hidden = !authRequired;
    renumberSpeakers();
    schedulePurpose();
    watchDownloadSection();
  }

  async function init() {
    try {
      const s = await (await api("GET", "/api/session")).json();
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
    $("#gozetmen_var").addEventListener("change", (e) => { $("#gozetmen-fields").hidden = !e.target.checked; state.previewed = false; });
    $("#csv").addEventListener("change", onCsvChange);
    setupDropzone($("#csv").closest(".dropzone"));
    $("#sort_by_name").addEventListener("change", () => { state.previewed = false; if (state.csv) runPreview().catch(handleError); });
    $$("[data-output]").forEach((b) => b.addEventListener("click", () => download(b.dataset.output)));
    $("#event-form").addEventListener("submit", (e) => e.preventDefault());
    ["etkinlik_adi", "yer"].forEach((id) => $(`#${id}`).addEventListener("input", schedulePurpose));
    $("#amac").addEventListener("input", (e) => {
      state.amacTouched = e.target.value.trim() !== "";
      $("#amac-reset").hidden = !state.amacTouched;
      if (!state.amacTouched) schedulePurpose();
    });
    $("#amac-reset").addEventListener("click", () => {
      state.amacTouched = false;
      $("#amac-reset").hidden = true;
      saveNonPersonal();
      schedulePurpose();
    });
    $("#event-form").addEventListener("change", (e) => {
      if (PERSISTED.includes(e.target.name)) saveNonPersonal();
    });
    init();
  });
})();
