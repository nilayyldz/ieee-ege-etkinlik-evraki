/* Etkinlik Evrakı — istemci tarafı.
 * Kişisel veriler (katılımcılar, gözetmen, konuşmacılar, özgeçmişler) localStorage'a
 * YAZILMAZ. Sunucudan gelen veriler DOM'a yalnızca textContent ile eklenir (XSS'e karşı).
 */
(() => {
  "use strict";

  const OLD_STORAGE_KEY = "etkinlik-evraki:v1";  // eski sürümün kaydı: silinir
  const TAB_KEY = "etkinlik-evraki:sekme";  // sekme kapanınca silinir (sessionStorage)
  const MAX_CSV_BYTES = 2 * 1024 * 1024;
  const MAX_CV_BYTES = 5 * 1024 * 1024;
  const MAX_POSTER_BYTES = 10 * 1024 * 1024;
  const POSTER_EXT = /\.(pdf|png|jpe?g|webp)$/i;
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

  const MASCOT_FOR = { error: "icarus.webp", warn: "icarus.webp", ok: "icarus.webp" };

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

  // 24 saatlik saat alanı (AM/PM yok): "1830" → "18:30", "9" → "09:00"
  function normaliseTime(raw) {
    const v = raw.trim();
    if (!v) return "";
    let m = /^(\d{1,2})[:.\s]?(\d{2})?$/.exec(v);
    if (!m) return null;
    if (v.length === 3 && !/[:.\s]/.test(v)) m = [v, v.slice(0, 1), v.slice(1)];  // "930"
    const h = Number(m[1]);
    const min = m[2] === undefined ? 0 : Number(m[2]);
    if (h > 23 || min > 59) return null;
    return `${String(h).padStart(2, "0")}:${String(min).padStart(2, "0")}`;
  }

  function setupTime24(input) {
    input.addEventListener("input", () => {
      let v = input.value.replace(/[^\d:]/g, "");
      if (/^\d{3,4}$/.test(v) && v.length === 4) v = `${v.slice(0, 2)}:${v.slice(2)}`;
      if (v !== input.value) input.value = v;
      input.setCustomValidity("");
    });
    input.addEventListener("blur", () => {
      const t = normaliseTime(input.value);
      if (t === null) {
        input.setCustomValidity("Saati 24 saat biçiminde yazın, ör. 09:00 veya 18:30.");
        input.reportValidity();
      } else {
        input.value = t;
        input.setCustomValidity("");
        schedulePreview();
      }
    });
  }

  function setFieldValue(name, value) {
    const f = form().elements[name];
    if (f && typeof value === "string") f.value = value;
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
    const timeField = (name, label) => {
      const t = normaliseTime(fieldValue(name));
      if (t === null) throw new Error(`${label} 24 saat biçiminde olmalı (ör. 09:00, 18:30).`);
      return t || null;
    };
    return {
      etkinlik_adi: fieldValue("etkinlik_adi").trim(),
      etkinlik_turu: fieldValue("etkinlik_turu").trim(),
      il: fieldValue("il").trim() || "İzmir",
      ilce: fieldValue("ilce").trim(),
      kampus: fieldValue("kampus") || "ici",
      yer: fieldValue("yer").trim(),
      afis: fieldValue("afis") === "1",
      afis_dosya: fieldValue("afis") === "1" && state.posterFile
        ? { filename: state.posterFile.name.slice(-120), content_b64: await readFileAsBase64(state.posterFile) }
        : null,
      baslama_tarihi: fieldValue("baslama_tarihi"),
      baslama_saati: timeField("baslama_saati", "Başlama saati"),
      bitis_tarihi: opt(fieldValue("bitis_tarihi")),
      bitis_saati: timeField("bitis_saati", "Bitiş saati"),
      ulasim_konaklama: fieldValue("ulasim_konaklama").trim(),
      amac: fieldValue("amac").trim(),
      konusmacilar: await speakers(),
      dilekce_tarihi: fieldValue("dilekce_tarihi"),
      yk_index: fieldValue("yk_index") === "" ? null : Number(fieldValue("yk_index")),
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
      schedulePreview();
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
        schedulePreview();
      } catch (_) { /* otomatik metin kritik değil */ }
    }, 400);
  }

  // ---------------------------------------------------------------- CSV
  async function onCsvChange() {
    state.csv = null;
    state.listRows = [];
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

  function renderCsvPreview(data) {
    state.listRows = state.csv ? data.rows : [];
    schedulePreview();
    const tbody = $("#preview-rows");
    tbody.replaceChildren();
    data.rows.forEach((r) => {
      const tr = el("tr");
      [r.sira, r.ogrenci_no, r.tc, r.ad_soyad, r.bolum, r.telefon].forEach((v) => tr.appendChild(el("td", String(v))));
      tbody.appendChild(tr);
    });
    let summary = `${data.count} katılımcı · katılım formunda tek, kesintisiz tablo`;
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
    renderCsvPreview(data);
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
      if (output.startsWith("dilekce") && fieldValue("afis") === "1" && !state.posterFile) {
        notes.push("Afiş \"Var\" seçildi ama afiş dosyası eklenmedi.");
      }
      if (output === "dilekce_docx") {
        const files = $$("#speakers .speaker").map((r) => r._cvFile).filter(Boolean);
        if (fieldValue("afis") === "1" && state.posterFile) files.push(state.posterFile);
        if (files.some((file) => !/\.(png|jpe?g|webp)$/i.test(file.name))) {
          notes.push("Word dilekçeye yalnızca görsel ekler gömülebilir; PDF/Word ekler için EK sayfasına not düşüldü. Eklerin tamamı için PDF dilekçeyi kullanın.");
        }
      }
      showAlert("ok", `Hazır! ${name} indirildi.`, notes);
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

  // ---------------------------------------------------------------- canlı önizleme
  // Belge tarayıcıda yaklaşık olarak çizilir; hiçbir veri sunucuya gönderilmez.
  const TR_UPPER = { i: "İ", ı: "I" };
  const TR_LOWER = { I: "ı", İ: "i" };
  const trUpper = (s) => s.replace(/[iı]/g, (c) => TR_UPPER[c]).toUpperCase();
  const trLower = (s) => s.replace(/[Iİ]/g, (c) => TR_LOWER[c]).toLowerCase();
  const trTitle = (s) => trLower(s).split(/\s+/).filter(Boolean)
    .map((w, i) => (i > 0 && ["ve", "ile", "veya"].includes(w) ? w : trUpper(w[0]) + w.slice(1))).join(" ");
  const fmtDate = (v) => (v ? v.split("-").reverse().join(".") : "");
  const DOTS = "……………………";

  let previewTimer;
  function schedulePreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(renderLivePreview, 120);
  }

  function pvRow(cells) {
    const tr = el("tr");
    cells.forEach(([text, cls, span]) => {
      const td = el("td", text || "", cls || "");
      if (!text && cls !== "pv-label") td.classList.add("pv-empty");
      if (span) td.colSpan = span;
      tr.appendChild(td);
    });
    return tr;
  }

  function renderLivePreview() {
    if (!state.cfg || $("#live-preview").hidden) return;
    const cfg = state.cfg;
    const f = (n) => fieldValue(n).trim();
    const paper = $("#paper");
    paper.replaceChildren();

    const title = el("div", undefined, "pv-title");
    title.append(el("div", "EGE ÜNİVERSİTESİ SAĞLIK KÜLTÜR VE SPOR DAİRE BAŞKANLIĞI"),
      el("div", `${cfg.topluluk_adi} ETKİNLİK BİLGİLENDİRME FORMU`));
    paper.appendChild(title);

    const when = (d, t) => [fmtDate(d), t].filter(Boolean).join(" – ");
    const adi = f("etkinlik_adi");
    const tur = f("etkinlik_turu");
    const t1 = el("table");
    t1.append(
      pvRow([["ETKİNLİĞİN GERÇEKLEŞTİĞİ İL/İLÇE", "pv-label"], [trUpper(f("il") || "İzmir")],
        [f("ilce") ? `İLÇE: ${trUpper(f("ilce"))}` : "İLÇE:"],
        [fieldValue("kampus") === "disi" ? "KAMPÜS DIŞI ETKİNLİK" : "KAMPÜS İÇİ ETKİNLİK"]]),
      pvRow([["ETKİNLİK ADI (ve TÜRÜ)", "pv-label"], [adi ? `''${adi}''${tur ? ` (${tur})` : ""}` : "", "", 3]]),
      pvRow([["ETKİNLİK YERİ", "pv-label"], [f("yer"), "", 3]]),
      pvRow([["AFİŞ", "pv-label"], [fieldValue("afis") === "1" ? "Var (Afiş resmi yazı ekindedir.)" : "Yok", "", 3]]),
      pvRow([["BAŞLAMA / BİTİŞ", "pv-label"], [when(f("baslama_tarihi"), f("baslama_saati"))],
        ["BİTİŞ", "pv-label"], [when(f("bitis_tarihi") || f("baslama_tarihi"), f("bitis_saati"))]]),
      pvRow([["ULAŞIM VE KONAKLAMA BİLGİSİ", "pv-label"], [f("ulasim_konaklama"), "", 3]]),
    );
    paper.appendChild(t1);

    const amac = el("div", undefined, "pv-box");
    amac.appendChild(el("p", "ETKİNLİĞİN AMACI/ İÇERİĞİ", "pv-fixed"));
    const amacText = f("amac");
    amac.appendChild(el("p", amacText || "Etkinlik adı ve yeri girilince amaç metni burada görünür.", amacText ? "" : "pv-placeholder"));
    amac.appendChild(el("p", "Yukarıda bilgileri verilen etkinlikle ilgili gerekli izinlerin verilmesi hususunu arz ederim.", "pv-fixed"));
    paper.appendChild(amac);

    const sp = $$("#speakers .speaker").map((row) => ({
      ad: $("[data-k=unvan_ad]", row).value.trim(),
      kurum: $("[data-k=gorev_kurum]", row).value.trim(),
      iletisim: $("[data-k=iletisim]", row).value.trim(),
      ege: $(".ege", row).checked,
    })).filter((s) => s.ad || s.kurum || s.iletisim);
    const joined = (vals) => (vals.length === 1 ? vals[0] : vals.map((v, i) => `${i + 1}) ${v || "—"}`).join("; "));
    const external = sp.filter((s) => !s.ege).length;
    const t3 = el("table");
    t3.append(
      pvRow([["(VARSA) ETKİNLİK KATILIMCISI", "pv-label"],
        [sp.length ? `Unvanı Adı Soyadı: ${joined(sp.map((s) => s.ad))}` : "Unvanı Adı Soyadı"],
        [sp.length ? `GSM / E-posta: ${joined(sp.map((s) => s.iletisim))}` : "GSM No, E-posta adresi"]]),
      pvRow([["Görevi, Kurumu, Birimi", "pv-label"], [sp.length ? joined(sp.map((s) => s.kurum)) : "", "", 2]]),
    );
    const bottom = el("td");
    bottom.colSpan = 3;
    if (external) {
      bottom.appendChild(el("p", "Tüm Katılımcıların Cvsinin eklenmesi zorunludur.", "pv-fixed"));
      bottom.appendChild(el("p", external === 1 ? "Özgeçmişi ektedir." : "Özgeçmişleri ektedir."));
    }
    if ($("#gozetmen_var").checked) {
      const line = (label, value) => {
        const p = el("p");
        p.append(el("strong", label), document.createTextNode(` ${value || DOTS}`));
        return p;
      };
      const sup = el("div", undefined, "pv-sup");
      sup.append(
        el("p", "Gözetmenlik görevini üstleneceğim, uygundur.", "pv-fixed"),
        line("Gözetmen Ad Soyad:", $("#g_ad").value.trim()),
        line("Telefon No.:", $("#g_tel").value.trim()),
        line("TC Kimlik No.:", $("#g_tc").value.trim()),
        line("İmza:", " "),
      );
      bottom.appendChild(sup);
    }
    const bottomRow = el("tr");
    bottomRow.appendChild(bottom);
    t3.appendChild(bottomRow);
    paper.appendChild(t3);

    const date = fmtDate(f("dilekce_tarihi"));
    const ykVal = fieldValue("yk_index");
    const yk = ykVal === "" ? null : cfg.yonetim_kurulu[Number(ykVal)];
    const sign = el("table", undefined, "pv-sign");
    const left = el("td");
    left.append(el("div", "UYGUNDUR"), el("div", date), el("div", cfg.danisman_ad || DOTS),
      el("small", "Topluluk Danışmanı"), el("small", cfg.danisman_tel || ""));
    const right = el("td");
    right.append(el("div", " "), el("div", date), el("div", yk ? yk.ad : DOTS),
      el("small", yk ? trTitle(yk.gorev) : DOTS), el("small", yk ? yk.telefon : DOTS));
    const tr = el("tr");
    tr.append(left, right);
    sign.appendChild(tr);
    paper.appendChild(sign);

    renderExtraPages();
  }

  const PREVIEW_MAX_ROWS = 40;
  const objectUrls = new WeakMap();

  function fileUrl(file) {
    if (!objectUrls.has(file)) objectUrls.set(file, URL.createObjectURL(file));
    return objectUrls.get(file);
  }

  function placeAndTime() {
    const f = (n) => fieldValue(n).trim();
    const start = fmtDate(f("baslama_tarihi"));
    const end = fmtDate(f("bitis_tarihi")) || start;
    let when = start === end ? start : `${start} – ${end}`;
    if (f("baslama_saati")) when += `, ${f("baslama_saati")}${f("bitis_saati") ? `–${f("bitis_saati")}` : ""}`;
    return [f("yer"), when].filter(Boolean).join(" / ");
  }

  function renderListPage(paper) {
    const cfg = state.cfg;
    const head = el("div", undefined, "pv-list-head");
    head.append(el("div", "T.C."), el("div", "EGE ÜNİVERSİTESİ"),
      el("div", `${cfg.topluluk_adi} ETKİNLİK KATILIM FORMU`));
    paper.appendChild(head);
    const adi = fieldValue("etkinlik_adi").trim();
    const tur = fieldValue("etkinlik_turu").trim();
    const info = el("table");
    info.append(
      pvRow([["ETKİNLİK / FAALİYET / TOPLANTI ADI", "pv-label"], [adi ? `''${adi}''${tur ? ` (${tur})` : ""}` : ""]]),
      pvRow([["ETKİNLİK / FAALİYET / TOPLANTI YERİ/SAATİ", "pv-label"], [placeAndTime()]]),
    );
    paper.append(info, el("div", "KATILIMCILAR", "pv-list-title"));
    const rows = state.listRows || [];
    const total = Math.max(30, rows.length);
    const shown = Math.min(total, PREVIEW_MAX_ROWS);
    const table = el("table", undefined, "pv-list");
    table.appendChild(pvRow([["SIRA", "pv-label"], ["ÖĞRENCİ NO", "pv-label"], ["TC KİMLİK NO", "pv-label"],
      ["ADI SOYADI", "pv-label"], ["FAKÜLTE/BÖLÜM", "pv-label"], ["Telefon", "pv-label"]]));
    for (let i = 0; i < shown; i += 1) {
      const r = rows[i];
      table.appendChild(pvRow(r ? [[String(i + 1)], [r.ogrenci_no], [r.tc], [r.ad_soyad], [r.bolum], [r.telefon]]
        : [[String(i + 1)], [""], [""], [""], [""], [""]]));
    }
    paper.appendChild(table);
    if (total > shown) paper.appendChild(el("p", `… ve ${total - shown} satır daha (indirilen belgede tamamı yer alır)`, "pv-placeholder"));
    paper.appendChild(el("p", "Katılımcı listesi Kampüs dışı etkinliklerde mutlaka doldurulacaktır. Veli muvafakatnamesi olmayan 18 yaş altı katılımcılar, etkinliğe katılamazlar.", "pv-note"));
  }

  function attachmentCard(title, file) {
    const card = el("div", undefined, "pv-attach");
    card.appendChild(el("div", title, "pv-attach-title"));
    if (/^image\//.test(file.type)) {
      const img = el("img");
      img.src = fileUrl(file);
      img.alt = title;
      card.appendChild(img);
    } else {
      card.appendChild(el("div", `${/\.pdf$/i.test(file.name) ? "PDF" : "Word"} · ${file.name} (${formatSize(file.size)})`, "pv-attach-file"));
    }
    return card;
  }

  function renderAttachmentsPage(paper) {
    const cards = [];
    $$("#speakers .speaker").forEach((row, i) => {
      if (row._cvFile && !$(".ege", row).checked) {
        const name = $("[data-k=unvan_ad]", row).value.trim() || `${i + 1}. konuşmacı`;
        cards.push(attachmentCard(`EK-${cards.length + 1}: Konuşmacı özgeçmişi – ${name}`, row._cvFile));
      }
    });
    if (fieldValue("afis") === "1" && state.posterFile) cards.push(attachmentCard(`EK-${cards.length + 1}: Etkinlik afişi`, state.posterFile));
    if (!cards.length) return false;
    paper.appendChild(el("div", "EKLER", "pv-list-title"));
    cards.forEach((c) => paper.appendChild(c));
    return true;
  }

  function renderExtraPages() {
    const pages = $("#extra-pages");
    pages.replaceChildren();
    const list = el("div", undefined, "paper paper-wide");
    renderListPage(list);
    pages.append(el("div", "Katılım formu", "pv-page-label"), list);
    const attach = el("div", undefined, "paper");
    if (renderAttachmentsPage(attach)) pages.append(el("div", "Ekler (Dilekçe'nin sonuna EK-1, EK-2… olarak eklenir)", "pv-page-label"), attach);
  }

  // ---------------------------------------------------------------- görünümler
  const VIEWS = ["#login-view", "#register-view", "#admin-view", "#event-form"];

  function showView(id) {
    VIEWS.forEach((v) => { $(v).hidden = v !== id; });
    const withPreview = id === "#event-form";
    $("main").classList.toggle("with-preview", withPreview);
    $("#live-preview").hidden = !withPreview;
    $("#live-preview").classList.remove("open");
    if (withPreview) schedulePreview();
    $("#mobile-bar").hidden = id !== "#event-form";
    $("#admin-btn").hidden = !(state.loggedIn && state.adminEnabled && id === "#event-form");
    $("#logout").hidden = !(state.loggedIn && state.authRequired);
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  // ---------------------------------------------------------------- oturum
  function showLogin() {
    state.loggedIn = false;
    showView("#login-view");
    ($("#username").value ? $("#password") : $("#username")).focus();
  }

  async function loadInfo() {
    const data = await (await api("GET", "/api/info")).json();
    $("#register-link-wrap").hidden = !data.registration_open;
  }

  async function login(ev) {
    ev.preventDefault();
    clearAlerts();
    try {
      const slug = $("#username").value.trim().toLowerCase();
      await api("POST", "/api/login", { slug, password: $("#password").value });
      try { sessionStorage.setItem(TAB_KEY, "1"); } catch (_) { /* yok say */ }
      $("#password").value = "";
      await startApp(true);
    } catch (err) {
      showAlert("error", err.message);
    }
  }

  async function logout() {
    try { await api("POST", "/api/logout", {}); } catch (_) { /* yok say */ }
    VIEWS.forEach((v) => { $(v).hidden = true; });
    $("#mobile-bar").hidden = true;
    clearAlerts();
    showAlert("ok", "Görüşmek üzere!", [], "baybay.webp");
    setTimeout(() => window.location.reload(), 1200);
  }

  function watchDownloadSection() {
    if (!("IntersectionObserver" in window) || state.watching) return;
    state.watching = true;
    const bar = $("#mobile-bar");
    new IntersectionObserver((entries) => {
      entries.forEach((e) => { bar.hidden = e.isIntersecting || $("#event-form").hidden; });
    }, { threshold: 0.1 }).observe($("#sec-indir"));
  }

  async function startApp(authRequired) {
    const cfg = await (await api("GET", "/api/config")).json();
    state.loggedIn = true;
    state.authRequired = authRequired;
    state.adminEnabled = cfg.admin_enabled;
    state.cfg = cfg;
    $("#club-name").textContent = cfg.topluluk_adi;
    const sel = $("#yk_index");
    // İlk açılışta ilk YK üyesi seçili gelir; yeniden yüklemede (ör. yönetim panelinden
    // dönünce) kullanıcının seçimi korunur.
    const previous = sel.options.length ? sel.value : null;
    sel.replaceChildren();
    cfg.yonetim_kurulu.forEach((m) => sel.appendChild(new Option(`${m.ad} — ${m.gorev}`, String(m.index))));
    sel.appendChild(new Option("— Boş bırak (elle doldurulacak) —", ""));
    if (previous !== null && [...sel.options].some((o) => o.value === previous)) sel.value = previous;
    else sel.selectedIndex = 0;
    if (!$("#dilekce_tarihi").value) $("#dilekce_tarihi").value = cfg.today;
    state.pdf = cfg.pdf_available;
    $$('[data-output$="_pdf"]').forEach((b) => {
      b.disabled = !state.pdf;
      if (!state.pdf) b.title = "Sunucuda PDF üretimi kapalı";
    });
    $("#pdf-hint").textContent = state.pdf
      ? "Telefondan doğrudan yazdırmak için PDF'i seçin. Değişiklik yapmak isterseniz Word'ü indirin."
      : "Bu sunucuda PDF üretimi kapalı; şimdilik Word (.docx) olarak indirebilirsiniz.";
    if (cfg.demo && $("#demo-banner").hidden) {
      $("#demo-banner").hidden = false;
      $("#demo-csv").addEventListener("click", loadDemoCsv);
    }
    if (!cfg.demo && cfg.warnings.length) showAlert("warn", "Yapılandırma uyarıları", cfg.warnings);
    showView("#event-form");
    renumberSpeakers();
    schedulePurpose();
    watchDownloadSection();
  }

  // ---------------------------------------------------------------- kayıt
  const TR_FOLD = { ç: "c", ğ: "g", ı: "i", i: "i", ö: "o", ş: "s", ü: "u", â: "a", î: "i", û: "u" };

  function slugify(name) {
    return name.replace(/I/g, "ı").replace(/İ/g, "i").toLowerCase()
      .replace(/[çğıiöşüâîû]/g, (ch) => TR_FOLD[ch] || ch)
      .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  }

  async function register(ev) {
    ev.preventDefault();
    clearAlerts();
    const v = (id) => $(id).value.trim();
    if ($("#r_pw").value !== $("#r_pw2").value) { showAlert("error", "Topluluk şifreleri aynı değil."); return; }
    if ($("#r_apw").value !== $("#r_apw2").value) { showAlert("error", "Yönetim şifreleri aynı değil."); return; }
    if (!$("#r_k1").checked) {
      showAlert("error", "Devam etmek için KVKK onay kutusunu işaretleyin."); return;
    }
    try {
      const res = await api("POST", "/api/register", {
        topluluk_adi: v("#r_name"),
        topluluk_adi_metin: v("#r_text"),
        slug: v("#r_slug"),
        danisman: { unvan_ad: v("#r_adv_name"), telefon: v("#r_adv_tel") },
        yonetim_kurulu: [{ ad: v("#r_m_ad"), gorev: v("#r_m_gorev"), telefon: v("#r_m_tel") }],
        member_password: $("#r_pw").value,
        admin_password: $("#r_apw").value,
        iletisim: { ad: v("#rc_ad"), gorev: v("#rc_gorev"), eposta: v("#rc_eposta"), telefon: v("#rc_tel") },
        kvkk_onay: true,
      });
      const data = await res.json();
      $("#register-form").reset();
      showView("#login-view");
      showAlert("ok", "Başvurunuz alındı!", [
        `Kullanıcı adınız: ${data.slug}`,
        "Başvuru onaylandığında bu kullanıcı adı ve topluluk şifrenizle giriş yapabileceksiniz.",
      ]);
    } catch (err) {
      handleError(err);
    }
  }

  // ---------------------------------------------------------------- yönetim paneli
  function memberRow(m = { ad: "", gorev: "", telefon: "" }) {
    const node = $("#member-tpl").content.firstElementChild.cloneNode(true);
    $$("input[data-k]", node).forEach((i) => { i.value = m[i.dataset.k] || ""; });
    node.addEventListener("click", (e) => {
      const btn = e.target.closest("button");
      if (!btn) return;
      if (btn.hasAttribute("data-remove")) node.remove();
      const dir = Number(btn.dataset.move || 0);
      if (dir < 0 && node.previousElementSibling) node.parentNode.insertBefore(node, node.previousElementSibling);
      if (dir > 0 && node.nextElementSibling) node.parentNode.insertBefore(node.nextElementSibling, node);
    });
    $("#admin-members").appendChild(node);
    return node;
  }

  async function openAdmin() {
    clearAlerts();
    showView("#admin-view");
    $("#admin-editor").hidden = true;
    $("#admin-login-form").hidden = false;
    try {
      await loadAdmin();
    } catch (_) {
      $("#admin-password").focus();  // yönetim şifresi gerekiyor
    }
  }

  async function loadAdmin() {
    const res = await fetch("/api/admin/config", { credentials: "same-origin" });
    if (!res.ok) throw new Error("yetki yok");
    const d = await res.json();
    $("#a_slug").value = d.kullanici_adi;
    $("#ac_ad").value = d.iletisim.ad;
    $("#ac_gorev").value = d.iletisim.gorev;
    $("#ac_eposta").value = d.iletisim.eposta;
    $("#ac_tel").value = d.iletisim.telefon;
    $("#a_name").value = d.topluluk_adi;
    $("#a_text").value = d.topluluk_adi_metin || "";
    $("#a_adv_name").value = d.danisman.unvan_ad;
    $("#a_adv_tel").value = d.danisman.telefon;
    $("#admin-members").replaceChildren();
    d.yonetim_kurulu.forEach((m) => memberRow(m));
    $("#admin-persist-warn").hidden = d.persistent || d.demo;
    $("#admin-login-form").hidden = true;
    $("#admin-editor").hidden = false;
  }

  async function adminLogin(ev) {
    ev.preventDefault();
    clearAlerts();
    try {
      await api("POST", "/api/admin/login", { password: $("#admin-password").value });
      $("#admin-password").value = "";
      await loadAdmin();
    } catch (err) {
      handleError(err);
    }
  }

  async function adminSave() {
    clearAlerts();
    const members = $$("#admin-members .member-row").map((row) => {
      const o = {};
      $$("input[data-k]", row).forEach((i) => { o[i.dataset.k] = i.value.trim(); });
      return o;
    }).filter((m) => m.ad || m.gorev || m.telefon);
    try {
      const res = await api("PUT", "/api/admin/config", {
        kullanici_adi: $("#a_slug").value.trim().toLowerCase(),
        iletisim: $("#ac_ad").value.trim() ? {
          ad: $("#ac_ad").value.trim(), gorev: $("#ac_gorev").value.trim(),
          eposta: $("#ac_eposta").value.trim(), telefon: $("#ac_tel").value.trim(),
        } : null,
        topluluk_adi: $("#a_name").value.trim(),
        topluluk_adi_metin: $("#a_text").value.trim(),
        danisman: { unvan_ad: $("#a_adv_name").value.trim(), telefon: $("#a_adv_tel").value.trim() },
        yonetim_kurulu: members,
      });
      const data = await res.json();
      await loadAdmin();
      showAlert("ok", "Kaydedildi.", data.warnings);
    } catch (err) {
      handleError(err);
    }
  }

  async function adminPasswords() {
    clearAlerts();
    const body = { member_password: $("#a_pw").value, admin_password: $("#a_apw").value };
    if (!body.member_password && !body.admin_password) { showAlert("warn", "Yeni şifre girilmedi."); return; }
    try {
      await api("POST", "/api/admin/passwords", body);
      $("#a_pw").value = "";
      $("#a_apw").value = "";
      showAlert("ok", "Şifreler güncellendi.", ["Yeni topluluk şifresini üyelerle paylaşmayı unutmayın."]);
    } catch (err) {
      handleError(err);
    }
  }

  async function adminDelete() {
    if (!window.confirm("Topluluk hesabı, YK listesi ve kullanım kayıtları kalıcı olarak silinecek. Emin misiniz?")) return;
    if (!window.confirm("Bu işlem geri alınamaz. Silmek için tekrar onaylayın.")) return;
    try {
      await api("DELETE", "/api/admin/community", {});
      VIEWS.forEach((v) => { $(v).hidden = true; });
      showAlert("ok", "Topluluk hesabı silindi.", [], "baybay.webp");
      setTimeout(() => window.location.reload(), 1800);
    } catch (err) {
      handleError(err);
    }
  }

  async function backToApp() {
    clearAlerts();
    if (state.loggedIn) await startApp(state.authRequired);
    else showLogin();
  }

  async function init() {
    try {
      const s = await (await api("GET", "/api/session")).json();
      state.csrf = s.csrf;
      safeStorage((st) => st.removeItem(OLD_STORAGE_KEY));
      // Yeni sekme/pencere: önceki girişi kapat, şifre yeniden sorulsun.
      let tabActive = false;
      try { tabActive = sessionStorage.getItem(TAB_KEY) === "1"; } catch (_) { /* yok say */ }
      if (s.auth_required && s.authenticated && !tabActive) {
        try { await api("POST", "/api/logout", {}); } catch (_) { /* yok say */ }
        s.authenticated = false;
        state.csrf = (await (await api("GET", "/api/session")).json()).csrf;
      }
      await loadInfo();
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
    $("#admin-btn").addEventListener("click", openAdmin);
    $("#show-register").addEventListener("click", () => { clearAlerts(); showView("#register-view"); $("#r_name").focus(); });
    $("#register-form").addEventListener("submit", register);
    $("#r_name").addEventListener("input", () => {
      if (!$("#r_slug").dataset.touched) $("#r_slug").value = slugify($("#r_name").value);
    });
    $("#r_slug").addEventListener("input", (e) => { e.target.dataset.touched = "1"; });
    $("#admin-login-form").addEventListener("submit", adminLogin);
    $("#admin-add-member").addEventListener("click", () => memberRow().querySelector("input").focus());
    $("#admin-save").addEventListener("click", adminSave);
    $("#admin-save-pw").addEventListener("click", adminPasswords);
    $("#admin-delete").addEventListener("click", adminDelete);
    $$("[data-back]").forEach((b) => b.addEventListener("click", backToApp));
    $("#add-speaker").addEventListener("click", addSpeaker);
    form().querySelectorAll('input[name="afis"]').forEach((r) => r.addEventListener("change", () => {
      $("#afis-zone").hidden = fieldValue("afis") !== "1";
    }));
    setupDropzone($("#afis-zone"));
    $("#afis-file").addEventListener("change", (e) => {
      const file = e.target.files[0];
      state.posterFile = null;
      $("#afis-zone").classList.remove("has-file");
      $("#afis-file-label").textContent = "Afiş dosyası ekle (PDF veya görsel)";
      if (!file) return;
      if (!POSTER_EXT.test(file.name)) { showAlert("error", "Afiş PDF ya da görsel (PNG, JPG, WEBP) olmalı."); e.target.value = ""; return; }
      if (file.size > MAX_POSTER_BYTES) { showAlert("error", "Afiş dosyası en fazla 10 MB olabilir."); e.target.value = ""; return; }
      state.posterFile = file;
      $("#afis-zone").classList.add("has-file");
      $("#afis-file-label").textContent = `✓ ${file.name} (${formatSize(file.size)})`;
      schedulePreview();
    });
    $$(".time24").forEach(setupTime24);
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
    $("#event-form").addEventListener("input", schedulePreview);
    $("#event-form").addEventListener("change", schedulePreview);
    $("#event-form").addEventListener("click", (e) => { if (e.target.closest(".remove, #add-speaker")) schedulePreview(); });
    const openPreview = () => { $("#live-preview").classList.add("open"); $("#live-preview").scrollTop = 0; renderLivePreview(); };
    $("#preview-open").addEventListener("click", openPreview);
    $("#preview-open-bar").addEventListener("click", openPreview);
    $("#preview-close").addEventListener("click", () => $("#live-preview").classList.remove("open"));
    $("#amac-reset").addEventListener("click", () => {
      state.amacTouched = false;
      $("#amac-reset").hidden = true;
      schedulePurpose();
    });
    init();
  });
})();
