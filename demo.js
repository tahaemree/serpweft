const el = id => document.getElementById(id)
let tr = navigator.language.startsWith("tr"), index = 0, timer
const t = (en, turkish) => tr ? turkish : en
const put = (id, value) => { el(id).textContent = value }
let removed = false
function simulate() {
  put("sim-label", t("LINK SIMULATOR  /  SAMPLE DATA", "BAĞLANTI SİMÜLASYONU  /  ÖRNEK VERİ"))
  put("sim-title", t("Can shoppers still reach /b?", "Alıcılar /b sayfasına hâlâ ulaşabilir mi?"))
  put("sim-copy", t("The product at /b received 40 clicks. Try removing its homepage link. The category /a still links to it.", "/b ürün sayfası 40 tıklama aldı. Ana sayfadaki bağlantısını kaldırmayı deneyin. /a kategorisinden ürüne erişim sürüyor."))
  put("edge", removed ? t("Restore direct link", "Doğrudan bağlantıyı geri ekle") : t("Remove direct link", "Doğrudan bağlantıyı kaldır"))
  el("direct").style.visibility = removed ? "hidden" : "visible"
  put("distance", t("Depth", "Derinlik") + (removed ? "  1 → 2" : "  1") + t("    ·    Weight ", "    ·    Ağırlık ") + (removed ? "1.423" : "1.563"))
  put("sim-result", removed ? t("Review the longer route. The 40 past clicks indicate exposure, not predicted loss.", "Yol uzadı. Geçmişteki 40 tıklama bu sayfanın önemini gösterir. Kayıp miktarı bilinmiyor.") : t("Direct access from home. No added steps.", "Ana sayfadan ürüne tek tıklamayla ulaşılabiliyor."))
}
el("edge").onclick = () => { removed = !removed; simulate() }
function render() {
  simulate()
  document.documentElement.lang = tr ? "tr" : "en"
  put("lang", t("TR", "EN"))
  put("title", t("Find the page. Fix the source.", "Sayfayı bul. Kaynağı düzelt."))
  put("intro", t("Trace a traffic risk to the source file, check the fix on a fresh build and follow the result for 28 days. Works with Codex and Claude Code.", "Trafiği etkileyebilecek hatayı kaynak dosyada bul, düzeltmeyi yeni derlemede doğrula ve sonucu 28 gün izle. Codex ve Claude Code ile çalışır."))
  put("start", t("Get started →", "Kuruluma geç →"))
  el("start").href = "https://github.com/tahaemree/serpweft/blob/v17.0.0/README" + t("", ".tr") + ".md"
  put("guide", t("Run your first audit", "İlk analizini çalıştır"))
  put("audit", t("Explore site review","Site analizini incele"))
  put("panel", t("Open sample dashboard","Örnek paneli aç"))
  put("security", t("Security", "Güvenlik"))
  put("demo", t("Reproduce this review", "Örneği çalıştır"))
  put("sample", t("SYNTHETIC PR", "ÖRNEK PR"))
  put("play", timer ? t("Stop", "Durdur") : t("▶ 60s tour", "▶ 60 sn izle"))
  const scenes = [
    [t("Review blocked", "Yayın engellendi"), "products/1.html", '+ <meta name="robots" content="noindex">', t("Three blockers across the build. One product asks search engines to drop it from the index. Two more checks flag a broken link and an orphan page.", "Üç engel var. Bir ürün arama dizininden çıkmayı istiyor. Ayrıca kırık bir bağlantı ve bağlantı almayan bir sayfa bulundu.")],
    [t("How much is at risk?", "Trafiğin ne kadarı riskte?"), t("Clicks on pages with errors", "Hatalı sayfalardaki tıklamalar"), "██████████░░░░░░░░░░  50%"+String.fromCharCode(10)+"████████░░░░░░░░░░░░  40%", t("500 clicks represent half of the 1,000 matched clicks and 40% of all 1,250 returned clicks. These are past visits, not a forecast.", "500 tıklama, eşleşen 1.000 tıklamanın yarısı ve dönen 1.250 tıklamanın %40’ı. Bu oranlar geçmiş trafiği gösterir.")],
    [t("Fix the source", "Kaynağı düzelt"), "src/products/item-1.html", '- <meta name="robots" content="noindex">', t("Confirm the product should be indexed. Remove the directive, repair navigation and shorten the long title. Rebuild and compare against the same baseline.", "Ürünün dizine girmesi gerektiğini doğrula. Direktifi kaldır, bağlantıları onar ve uzun başlığı kısalt. Tekrar derle ve aynı referansla karşılaştır.")],
    [t("Ready for review", "İncelemeye hazır"), "serpweft handoff", t("✓ 0 blockers   ✓ 0 affected pages", "✓ 0 engel   ✓ 0 etkilenen sayfa"), t("The repaired fixture passes. After human review and deployment, record the date and commit. Compare settled traffic on days 7, 14 and 28.", "Düzeltilen örnek testi geçti. İnsan onayı ve yayın sonrasında tarihi ve commit’i kaydet. 7, 14 ve 28. günlerde kesinleşmiş trafiği karşılaştır.")]
  ]
  put("step", "0"+(index+1)+" / 04")
  ;["head","path","diff","detail"].forEach((id,i) => put(id,scenes[index][i]))
  put("next", index === 3 ? t("Restart ↻", "Başa dön ↻") : t("Next →", "İleri →"))
  Array.from(el("steps").children).forEach((b,i) => b.setAttribute("aria-pressed", String(index === i)))
}
function show(i) { clearInterval(timer); timer = null; index = i; render() }
for (let i=0;i<4;i++) {
  const b = document.createElement("button")
  b.textContent = i+1
  b.onclick = () => show(i)
  el("steps").append(b)
}
el("next").onclick = () => show((index+1)%4)
el("lang").onclick = () => {tr = !tr; render()}
el("play").onclick = () => {
  if (timer) return show(index)
  index = 0
  timer = setInterval(() => { if(index===3) return show(3); index++; render() },15000)
  render()
}
render()
