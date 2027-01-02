![SerpWeft](https://raw.githubusercontent.com/tahaemree/serpweft/v18.0.0/assets/banner.png)

[English](README.md) · [GitHub Release](https://github.com/tahaemree/serpweft/releases/tag/v18.0.0) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md)

[60 saniyelik inceleme](https://tahaemree.github.io/serpweft/) · [v18 hızlı başlangıç](V18.md) · [Örnek panel](https://tahaemree.github.io/serpweft/sample.html) · [Editör kurulumu](#editör-kurulumu)

İlk rapor için HTML çıktısı bulunan bir projede `serpweft analyze . --public dist --base https://example.org --output ../analiz.html` çalıştırın. Giriş gerekmez. [Ajan akışı ve geçiş](V18.md) · [Test kapsamı](V18.md#validation)

Kurulu kaynak dizininde `serpweft-ops release examples/dashboard.json --output private-review` çalıştırın. Örnek, engelleyici hatalar içerdiğinden paketi yazdıktan sonra **1** koduyla çıkar. `private-review/report.html` dosyasını açın. `serpweft-ops verify-release private-review` yalnızca tutarlılığı denetler. Gerçek yayın insan onayı gerektirir.

[Yayın akışı](WORKFLOW.md) · [İzleme](MONITOR.md) · [Kontrol grupları](MEASURE.md)

**SerpWeft**, Codex ve Claude Code’un Google Search Console verilerinden yola çıkarak SEO sorunlarını araştırmasını ve değişiklikleri doğrulamasını sağlar. Sunucu izin verdiğiniz mülkleri ve isteğe bağlı yerel raporları okur. Kaynak kodu düzenleme yetkisi ajanın çalıştığı projede kalır.

## Koddan yayına ve ölçüme

Depoda `python -S scripts/shop_demo.py` komutunu çalıştırın. 100 sayfalık örnekte üç ürün bağlantısını kaybeder ve bir ürün yanlışlıkla noindex olur. Bu ürün eşleşen tıklamaların %30’unu alır. Düzeltmeden sonra yeni hata kalmaz. Google hesabı gerekmez.

1. Codex veya Claude Code ile `seo_health_report` ve `preview_seo_change` çağırın. Değişikliğin kapsamını, geçmiş düşüşleri ve veri belirsizliğini inceleyin. Ajan proje dosyalarını yalnızca kendisine verilen yetkiyle düzenler.
2. İki derlemeyi yerelde veya [Marketplace Action](https://github.com/marketplace/actions/serpweft-seo-review) ile kıyaslayın. Gizli trafik ağırlıklarını yalnızca güvenilir ortamda kullanın.
3. Yayın gerçekleştikten sonra gerçek tarih ve commit ile [yerel kayıt oluşturun](DEPLOYMENTS.md). `track_seo_experiment` ile 7, 14 ve 28 günlük ölçümleri ve çakışan yayınları inceleyin. Birlikte değişen sonuçlar tek başına nedensellik göstermez.

3.x kayıtlarını dönüştürmek gerekmez. Varsayılan `GSC_DATA_STATE=all` geçici verileri içerebilir. Örneklerde karşılaştırmalar için `final` kullanılır.

## Hızlı başlangıç

[uv](https://docs.astral.sh/uv/) kuruluysa aşağıdaki komut sürüm paketini indirip yerel yapılandırmayı denetler. Google hesabına bağlanmaz. İlk çalıştırmada profil ve mülk eksikliği beklenir.

```sh
uvx --from https://github.com/tahaemree/serpweft/releases/download/v18.0.0/serpweft-18.0.0-py3-none-any.whl serpweft doctor
```

[Kurulum ve yetkilendirme](#windows-kurulumu) · [Claude](#claude) · [Codex](#codex) · [Örnek çıktı](examples/site-report.json)

> /tr/ altındaki mobil trafik düşüşünü araştır. Eksik satırları kayıp sayma. Ortak şablonu değiştirmeden önce etkilenen rotaları ve geri alma planını göster. Sonra iki derlemeyi karşılaştır.

![SerpWeft offline example](https://raw.githubusercontent.com/tahaemree/serpweft/v18.0.0/assets/review.png)

## Beş adımda SEO çalışması

1. `list_properties` ile müşteri ve mülkü doğrula. Erişim sorunu varsa `doctor(live=true)` kullan.
2. `seo_health_report(site_url="sc-domain:example.com", limit=5)` ile iki kesinleşmiş dönemin site toplamlarını ve sayfalara göre görevleri al. Yedi analiz isteğine ek olarak güncellik kontrolü yapılır. İstersen `inspect_top` ile en çok üç indeks kontrolü ekle. Hedef sayfa belliyse doğrudan üçüncü adıma geç.
3. Seçilen görevin `next_call` alanında `plan_page_fix` için URL ve mülk hazırdır. Cihazlar için `include_devices=true`, indeks durumu için `include_inspection=true` ekle. Düşük güven veya eksik veri varsa kaynağı değiştirmeden önce nedeni araştır.
4. `audit_page_html` ile önceki ve sonraki herkese açık HTML’yi kontrol et. Kod değişikliğini ajan kendi proje yetkileriyle yapar. İki statik derlemeyi `serpweft-verify` ile karşılaştır.
5. Yayından sonra `track_seo_experiment` ile kaydedilmiş deneyi ölç. Kayıt yoksa `measure_page_change` aracına gerçek yayın tarihini ver. Otomatik yayımlama veya zamanlanmış ölçüm yapılmaz.

`freshness_unknown` güncelliğin doğrulanamadığını, `missing_totals` eksik dönem toplamını, `no_baseline` karşılaştırılacak önceki dönemin olmadığını, `partial` boş, sınırlı veya farklı toplama düzeyindeki sonuçları belirtir. `reported` tüm sayfaların Google tarafından döndürüldüğü anlamına gelmez.

[Örnek rapor ve değişiklik önizlemesi](examples/site-report.json) kurgusal verilerden üretildi. Kurulumdan sonra Google girişi olmadan `uv run --no-sync python scripts/demo.py` ile aynı raporu oluşturabilirsin.

## Değişiklik önizlemesi ve 3.0 geçişi

Codex veya Claude Code ile önce rotayı kaynak dosyaya eşleyin. Aşağıdaki JSON, `preview_seo_change` için örnektir. Araç `plan_page_fix` çağrısını kendisi yapar. Ajan yalnızca izinli projeyi düzenler. Önizleme dosya açmaz. Eksik HTML ve tahmini etki doğrulama gerektirir. Yayından sonra kayıt ve ölçüm için [sürüm notlarına](#sürüm-notları) bakın.

MCP istemcilerini yeniden başlatın. Eski metin ayrıştırıcılarında yapılandırılmış `structuredContent` nesnesine geçin. Veri yoksa `status=no_data`, hatada `isError=true` kontrol edin. Dönem karşılaştırmasında `new/lost` yerine `missing_p2/missing_p1` kullanın. Eski kayıtlar okunabilir.

```json
{
  "site_url": "sc-domain:example.com",
  "page_url": "https://example.com/tr/blog/",
  "kind": "template",
  "source_files": ["src/blog/layout.tsx"],
  "affected_pages": 12,
  "countries": "tur",
  "detail": "compact"
}
```

## Windows kurulumu

1. [Google Cloud](https://console.cloud.google.com/apis/library/searchconsole.googleapis.com) üzerinden kendi projende Search Console API’yi etkinleştir.
2. Google Auth Platform’da izin ekranını yapılandır. Uygulama test modundaysa hesabını test kullanıcısı olarak ekle. [İstemciler](https://console.cloud.google.com/auth/clients) sayfasında **Masaüstü uygulaması** türünü seç. JSON dosyasını yalnızca kendi hesabının eriştiği bir klasöre indir. Dosyayı sohbete veya Git’e yükleme.
3. Git ve [uv](https://docs.astral.sh/uv/getting-started/installation/) kuruluysa PowerShell’de aşağıdaki komutları çalıştır. Örnekteki dosya yolunu değiştir.

```powershell
git clone --branch v18.0.0 https://github.com/tahaemree/serpweft.git
Set-Location serpweft
uv sync --locked --no-dev --no-editable
.\.venv\Scripts\serpweft.exe login --profile seo --client "C:\Ozel\client.json"
(Resolve-Path .\.venv\Scripts\serpweft.exe).Path
```

4. Açılan Google sayfasında doğru hesabı ve yalnızca Search Console okuma izni istendiğini kontrol et. Giriş terminalden başlatılır. Anahtarlar Windows Kimlik Bilgisi Yöneticisi’nde tutulur. Kasa kullanılamıyorsa giriş başarısız olur. İzin ekranı test modundayken [giriş yedi gün geçerlidir](https://developers.google.com/identity/protocols/oauth2#expiration). Süre dolunca aynı `login` komutunu yeniden çalıştır.
5. Aşağıdaki örnekte program yolunu son komutun çıktısıyla, site adresini kendi Search Console mülkünle değiştir. JSON içinde ters bölü yerine düz bölü kullanabilirsin.

### Claude

Mevcut yapılandırmandaki diğer sunucuları koruyarak `mcpServers` altına ekle.

```json
{
  "mcpServers": {
    "serpweft": {
      "command": "C:/Tools/serpweft/.venv/Scripts/serpweft.exe",
      "env": {
        "GSC_PROFILE": "seo",
        "GSC_ALLOWED_SITES": "sc-domain:example.com,https://example.org/blog/",
        "GSC_DATA_STATE": "final"
      }
    }
  }
}
```

### Codex

```toml
[mcp_servers.serpweft]
command = "C:/Tools/serpweft/.venv/Scripts/serpweft.exe"

[mcp_servers.serpweft.env]
GSC_PROFILE = "seo"
GSC_ALLOWED_SITES = "sc-domain:example.com"
GSC_DATA_STATE = "final"
```

İstemciyi yeniden başlat. Önce `get_capabilities`, ardından `list_properties` çağrısını yaptır. İlk araç yapılandırmayı gösterir. İkinci araç Google’dan erişimi kontrol eder.

## Hangi sayfadan başlamalıyım?

Şu isteği doğrudan kullanabilirsin.

> İzinli mülkümde prioritize_pages ile son iki tamamlanmış 28 günlük dönemi karşılaştır. En çok tıklama kaybeden beş sayfayı sırala. Her sayfa için gösterim ve tıklama oranının etkisini ayrı ayrı yaz. İlk sayfada hangi sorguların gerilediğini aynı tarihlerle kontrol et. Her önerinin dayandığı veriyi göster. Eksik sayfaları sıfır kabul etme.

Örneğin tıklamalar 100’den 40’a düşerken gösterimler 1.000’den 1.100’e çıktıysa eski tıklama oranı ile 110 tıklama beklenirdi. Gösterim artışı 10 tıklama kazandırırken oran değişimi 70 tıklama kayba karşılık gelir. Toplam kayıp 60’tır. Başlığı değiştirmeden önce sorgu dağılımını, cihazları ve sıralamayı incele.

Google’ın döndürmediği sayfalar kayıp sıralamasına girmez. Rapordaki `previous_only` ve `current_only` sayıları eşleşmeyen sayfaları gösterir. `row_limit_reached` doğruysa en az bir dönem satır sınırına ulaşmıştır. Son kesinleşmiş gün doğrulanamazsa araç tahmin yürütmez.

## Codex ve Claude Code ile kodu düzeltme

MCP veriyi sağlar. Kaynak dosyalarını, projeyi açtığın Codex veya Claude Code kendi düzenleme yetkisiyle değiştirir. Search Console’a yazma yetkisi gerekmez. Ajanın proje erişimi yoksa görev analizle sınırlı kalır.

1. MCP’yi yapılandırdıktan sonra hedef web projesini aç. İstemci MCP istemlerini destekliyorsa `seo_fix` istemini çağır.
2. İstersen bu depodaki [seo-fix klasörünü](skills/seo-fix) hedef projenin [Codex](https://developers.openai.com/codex/skills/) için `.agents/skills/seo-fix/`, [Claude Code](https://code.claude.com/docs/en/skills) için `.claude/skills/seo-fix/` konumuna kopyala. Mevcut beceri dosyalarının üzerine yazma. Yeniden başlattıktan sonra sırasıyla `$seo-fix` veya `/seo-fix` kullan.
3. Her iki istemcide de aşağıdaki görevi doğrudan verebilirsin. Örnek alan adını değiştir.

> sc-domain:example.com için en fazla kayıp yaşayan sayfaları incele. Bu projeye ait ilk doğrulanabilir sorunu bul. Kaynak dosyasını düzelt, önceki ve sonraki HTML’yi karşılaştır, ortak şablondan etkilenen diğer sayfaları ve proje testlerini kontrol et. Değişiklikleri ve gerekçelerini göster. Yayına alma.

### Ajanın kullanacağı araçlar

32 salt okunur araç vardır. `doctor` ile oturum sayaçlarını, `get_capabilities` ile araç listesini inceleyin.

| Araç | Sağladığı kanıt |
|---|---|
| `plan_page_fix` | Tam URL için iki 28 günlük dönem, sayfanın gerçek toplamları, sorguların kapsadığı tıklama payı ve ortak sorgulardaki en büyük beş kayıp |
| `audit_page_html` | Verdiğin herkese açık HTML’de başlık, açıklama, H1, canonical, noindex, JSON-LD sözdizimi ve eksik alt öznitelikleri |
| `measure_page_change` | Gerçek yayın gününü dışarıda bırakan 7, 14 veya 28 günlük iki dönem. Veri kesinleşmediyse `pending`, eksik veride `missing_before`, `missing_after` veya `missing_data` |

HTML kontrolü sayfa açmaz. `include_metadata=true` ile JSON-LD türleri, başlık ve canonical değerleri döner. Türü olmayan düğümler inceleme adayıdır. Bu kontrol zengin sonuç uygunluğunu doğrulamaz. İstemciye gizli veya kişisel içerik gönderme. HTTP başlıkları, JavaScript sonrası görünüm ve Google’ın seçtiği canonical ayrıca kontrol edilir. `noindex` ve başka bir URL’ye işaret eden canonical bilinçli olabilir.

### Ortak şablon kontrolü

İki farklı klasörde eski ve yeni statik derlemeyi sakla. Program yerel çalışır, Google’a veya modele sayfa göndermez.

```powershell
.\.venv\Scripts\serpweft-verify.exe --base https://example.com/ --before C:\Builds\old --after C:\Builds\new
```

`blog/index.html` dosyası `/blog/`, `haber.html` dosyası `/haber.html` olarak yorumlanır. Klasörler yalnızca herkese açık UTF-8 HTML içermelidir. Yinelenen başlık, açıklama ve H1’ler `duplicates` alanında ayrıca gösterilir. Çıktıda yeni sorunlar, giderilen uyarılar ve kaldırılan sayfalar listelenir. Çıkış kodu 0 yeni uyarı yok, 1 inceleme gerekli, 2 girdi geçersiz anlamına gelir. Yönlendirmeleri ve kasıtlı değişiklikleri ayrıca değerlendir.

### 1.x sürümünden geçiş

Proje klasöründe kaydedilmemiş değişiklik olmadığını kontrol et. `git fetch origin --tags`, `git switch --detach v18.0.0`, ardından `uv sync --locked --no-dev --no-editable --reinstall-package serpweft` çalıştır. Aynı profil ve program yolunu koruyarak MCP istemcisini yeniden başlat.

## Yetkiler ve sorun giderme

- Mülk adı birebir eşleşmelidir. `sc-domain:example.com` tüm alan adı mülkünü kapsar. Sadece bir klasör için ayrı URL ön eki mülkünü seç. Boş izin listesi her şeyi engeller.
- Her müşteri için ayrı profil ve ayrı MCP süreci kullan. Google tarafında da mümkünse [kısıtlı kullanıcı](https://support.google.com/webmasters/answer/7687615?hl=tr) tanımla. MCP izin listesi Google token’ının asıl erişimini daraltmaz.
- Servis hesabı kullanacaksan `GSC_PROFILE` satırını kaldır, `GSC_CREDENTIALS_PATH` ile güvenilir JSON anahtarının tam yolunu ver. İki yöntem aynı anda kullanılamaz.
- Önceki sürümün `token.json` dosyası aktarılmaz. Eski geniş izinleri Google hesabından kaldır. Orijinal `uvx mcp-search-console` komutu eski projeyi kurar.
- Yerel kaydı silmek için `.\.venv\Scripts\serpweft.exe logout --profile seo` çalıştır. İstemcileri yeniden başlat ve [Google erişimini ayrıca iptal et](https://myaccount.google.com/connections).
- MCP sonuçları kullandığın yapay zekâ hizmetine iletilebilir. Müşteri verilerini paylaşmadan önce hizmet ayarlarını kontrol et.

[Tüm araçlar ve doğrulama komutları](README.md) · [Güvenlik modeli](SECURITY.md)

## 18.0.0 geçişi

- Eski sürümden geçerken yeni depoyu ayrı klasöre kurun. İstemcide eski sunucunun komut yolunu değiştirin. Aynı sunucuyu iki kez başlatmayın. Önceki kasa profili, GSC değişkenleri ve `gsc-readonly` ile `gsc-verify` komutları çalışmaya devam eder.
- Claude Desktop için uv ve yerel kasa profili gerekir. [Sürüm dosyalarından](https://github.com/tahaemree/serpweft/releases/tag/v18.0.0) .mcpb paketini seçin. Docker için indirilen arşivi `docker load -i serpweft-docker.tar.gz` ile yükleyin. Servis hesabını salt okunur bağlayın.
- `return_limit=20` sıralamadan sonra ajan çıktısını sınırlar. `row_limit` API sorgusunu sınırlar. Güven hesabı eşleşen sorguların **net** kaybını dikkate alır. plan_page_fix için `include_ai=true` 18 Mayıs 2026 sonrasındaki AI gösterim payını karşılaştırır. 10 puanlık fark inceleme gerektirir. `history_days` 7, 14 veya 28 olabilir. `confounded_by` çakışan yayınları gösterir. `pre_trend=true` bir ek dönem sorgular.
- `GSC_MAX_SESSION_CALLS` bir süreçteki API denemelerini sınırlar. Varsayılan 0 sınırsızdır. `doctor` ile kullanımı kontrol edin.
- `serpweft-verify` için `--format sarif` veya `--weights weights.json` kullanabilirsiniz. Ağırlıklar göreli HTML dosyalarına atanır. Örneğin `{"index.html":9,"blog/index.html":1}`. `at_risk_share` değişen dosyaların toplam ağırlık içindeki payıdır. Trafik tahmini değildir.

```sh
docker run --rm -i --mount type=bind,src=/absolute/private/sa.json,dst=/run/sa.json,readonly -e GSC_CREDENTIALS_PATH=/run/sa.json -e GSC_ALLOWED_SITES=sc-domain:example.com ghcr.io/tahaemree/serpweft:v18.0.0
```

[seo-fix](skills/seo-fix/SKILL.md) · [indexing-audit](skills/indexing-audit/SKILL.md) · [content-opportunities](skills/content-opportunities/SKILL.md) · [cannibalization-check](skills/cannibalization-check/SKILL.md) · [seo-weekly-report](skills/seo-weekly-report/SKILL.md)

## Denetim ve raporlama seçenekleri

### Doğru karşılaştırmaBaşlık, açıklama ve H1 listelerinin tamamı karşılaştırılır. Önizlemeler sınırlı kalır. Bağımlılık gerektirmeyen testler için `python -m unittest test_offline`, sentetik ölçüm için `python scripts/benchmark.py` çalıştırın.

### İç bağlantılar

Tam site çıktılarında `--graph candidate.json` ile kırık ve bağlantısız sayfaları denetleyin. `SERPWEFT_GRAPH` bu dosyayı, `SERPWEFT_PILLARS` eşit öncelikte öne alınacak URL listesinin JSON dosyasını gösterir. Kısmi dışa aktarımlar yanlış alarm üretebilir.

### Trafiğe göre değişiklik denetimi

`serpweft weights --site sc-domain:example.org --base https://example.org/ --build old --output private.json` ile son 28 kesinleşmiş günün ağırlıklarını çıkarın. Denetleyicide `--weights private.json --max-risk-share 0.2` kullanın. Pay yalnızca eşleşen tıklamaları kapsar. Dosyayı paylaşmayın.

### Sınırlı raporlar

Gelişmiş ve yapay zekâ raporları varsayılan olarak en fazla 100 satır gösterir. `output=tsv`, `return_limit`, gelişmiş raporda `max_pages` ve `aggregation_type` kullanılabilir. Pozitif `position_delta` iyileşmedir. Tarihler Pasifik saatine göredir. `SERPWEFT_INSPECTION_BUDGET` oturum sınırıdır. `SERPWEFT_CACHE_DB` düz metin içerir, yalnızca özel bir dizinde kullanın.

### Teknik SEO

Karşılıklı hreflang, belge dili, başlık sırası ve metin uzunluklarını denetler. Uzunluklar öneridir. `--sitemap` kökteki kardeş XML dosyalarından oluşan tek seviyeli dizinleri destekler. SARIF konumları dosya düzeyindedir.

## Sürüm notları

[18.0.0 · SerpWeft](RELEASE.md)

### Önceki iyileştirmeler

Önceki dönemi olmayan sitelerde seo_health_report `no_baseline` döner ve görevleri yine listeler; karşılaştırma alanları boş kalır. 10 ile 20 arasındaki sıralarda en az 10 gösterim alan sorgular near_first_page adayı olur (100 gösterimin altında güven düşüktür). Son günlerde gösterimi olmayan sitelerde, son 90 gün içinde verisi olan son kesinleşmiş gün kullanılır. serpweft-verify yeni yinelenen açıklama ve H1 başlıklarını da işaretler; `duplicates` alanı mevcut olanları kontrolü başarısız saymadan listeler. Giriş hataları nedeni açıkça söyler, süresi dolan giriş hangi komutun çalıştırılacağını belirtir, doctor eksik girişi çevrimdışı bildirir.

### 3.0.0

Değişiklikten önce preview_seo_change kullanın. Araç plan_page_fix ile cihaz verisini inceler, verilen HTML’yi kontrol eder ve aynı türdeki son on kayıtta gerileme arar. Kaynak dosya adlarını ve tahmini sayfa sayısını ajan projeden belirler. Eksik bilgi belirsiz kalır. Tüm kanıtlar için detail=detailed kullanın. MCP dosya değiştirmez ve yayın yapmaz.

### 2.5.0

Özel GSC_EXPERIMENTS_DIR klasörü kullanın. record komutuna `--kind title --issue ctr` ekleyin. Veriler kesinleşince `serpweft snapshot --id seo-01 --site sc-domain:example.com --days 28` ile tıklama farkını ve CTR belirsizliğini kaydedin. seo_history ile sayfa ve işlem türüne göre geçmişi inceleyin. Kayıtları silmek için JSON ve ilgili .result dosyalarını kaldırın.

### 2.4.0

PR işinde iki statik derleme oluşturduktan sonra aşağıdaki adımı Python 3.11+ ve Bash ile çalıştırın. Üretimde incelenen commit kimliğini sabitleyin. CLI seçenekleri --sitemap ve --max-affected isteğe bağlıdır. Tek yerel UTF-8 urlset kullanılır. Etki sayısı SEO bulgularındaki ve üst veri özetlerindeki değişiklikleri kapsar. 1 inceleme, 2 girdi hatasıdır.

[SerpWeft SEO Review](https://github.com/tahaemree/serpweft-action) ayrıca JSON, SARIF, iş özeti ve yalnızca uyarı modu sunar. Depoya gömülü Action da kullanılabilir.

```yaml
- uses: tahaemree/serpweft@v18.0.0
  with:
    base: https://example.org/
    before: build-main
    after: build-pr
    sitemap: build-pr/sitemap.xml
    max-affected: '25'
```


### 2.3.0

MCP yanıtları yapılandırılmış nesnelerdir. Eksik dönemlerin farkı null döner. seo_health_report için page_prefix=https://example.com/tr/, countries=tur, devices=MOBILE ve detail=compact veya detailed kullanın. generate_seo_backlog ve prioritize_pages aynı filtreleri destekler. doctor oturum sayaçlarını verir. Fatura tutarı hesaplanmaz.

### 2.2.0

Fırsatlar medyan ile kıyaslanır. plan_page_fix(include_devices=true) cihaz dağılımı ile cihaz içi CTR etkisini ayırır. Eşleşen brüt kaybın net kayba oranı 1’i aşabilir. Kapsam oranları farklı toplama yöntemlerinden etkilenebilir. measure_page_change kalan siteyi, eksik dönemleri, sorgu kapsamını ve yaklaşık CTR belirsizliğini gösterir. Sonuçlar nedensellik kanıtı değildir.

### 2.1.0

Sonuçları kesinleşen en fazla 12 rapor penceresi 10 dakika bellekte tutulur. Hesap değiştirince sunucuyu yeniden başlatın. Kota beklemesi ortaktır. 401 durumunda erişim bir defa yenilenir. Tarih sorgusu hataları ayırt edilir. Docker iki CLI komutunu da içerir.

### 2.0.1

serpweft-verify artık noindex kaldırılmasını ve kaybolan şema türlerini incelemeye sunar. Eksik ve yinelenen etiketler ayrılır. Başarısız denetimler belirsiz kalır. Ölçülen kayıplar önceliklidir. Üç beceri güncellendi.

### 2.0.0

seo_health_report ile kesinleşen site metriklerini ve sıralı görevleri al. inspect_top en çok üç URL’yi denetler. plan_page_fix içinde include_devices cihaz dökümünü açar. diagnose_traffic_drop için deep=true sınırı 25.000 satıra çıkarır. Sayfalamada toplamlar ilk yanıttan alınır.

### 1.5.0

generate_seo_backlog tek sayfa için yinelenen işleri birleştirir. Öncelik sırasıyla gerçek tıklama düşüşü, kaybolma şüphesi, sorgu çakışması ve tıklama oranı farkıdır. Terminalde ve MCP ayarında GSC_EXPERIMENTS_DIR için projeye özel, erişimi kısıtlı bir klasörün tam yolunu kullan. Terminalde GSC_ALLOWED_SITES tanımla. Gerçek yayından sonra örnek komutu kendi değerlerinle çalıştır. `serpweft record --id seo-01 --site sc-domain:example.com --page https://example.com/a/ --deployed-on 2026-06-01`. Ardından track_seo_experiment ile site_url, experiment_id ve 7, 14 veya 28 günlük dönem seç. Kayıtlar yerel JSON dosyalarıdır. Üzerine yazılmaz.

### 1.4.0

find_keyword_cannibalization aynı sorgudaki lider sayfa değişimini, find_quick_wins benzer konumlardaki en az üç örneğe göre tıklama oranı farkını, find_content_decay üç tam dönemde arka arkaya düşen sayfaları gösterir. find_internal_link_opportunities için hedef page_url ve varsa satır başına bir mevcut kaynak URL içeren existing_sources ver. Link bulunduğunu kaynak dosyalarında doğrula. Öneriler tahmin veya otomatik birleştirme talimatı değildir.

### 1.3.0

Bağlantıyı `serpweft doctor --live` ile denetle. Kaybolan sayfalar doğrulanacak adaylardır. `plan_page_fix` için deep=true en çok 25.000 sorgu ister, include_inspection=true indeks bilgisini ekler. Kapsam %50 altındaysa güven düşer. Google verisi tek başına düzenleme izni değildir. Site trendine göre fark yüzde puandır. Sorgu farkları için query_deltas=true kullan. HTML özetini include_metadata=true ile iste. Statik çıktıda --url-style strip-html veya directory ve --exclude glob kalıplarını kullanabilirsin.

### 1.2.0

Tek dönemlik satırlar kayıp sıralamasına girmez. Kesilen tarih aralıkları ve iki dönemin kapsama oranları gösterilir. Aynı mülkün güncellik sorguları birleştirilir. Geçici hatalarda en çok iki tekrar yapılır. URL tekrarları kotayı yeniden tüketmez.


## Teşekkür

SerpWeft bağımsız bir topluluk projesidir. Amin Foroutan’ın [mcp-gsc 0.6.0](https://github.com/AminForou/mcp-gsc/tree/c14acf58e8e6cf7b825995ede92f95533864e50c) çalışmasından türetilmiştir. [MIT lisansı ve özgün telif bildirimi](LICENSE) korunmuştur. Google tarafından yayımlanmamıştır.

### URL doğruluğu

Türkçe yollar ve değişen kırık hedefler karşılaştırılır. Dönem karşılaştırmasında `include_totals` iki ek sorguyla tıklama kapsamını verir.

### Denetim kuralları

`--profile balanced` uzunluk ve başlık sırası için uyarı verir. `--policy` ile süreli istisnalar tanımlanabilir. `--graph` ana sayfadan erişilemeyen grupları da bulur.

### Dağıtım kanıtları

`--deployment` yerel HTTP ve DOM kayıtlarını karşılaştırır. `--redirects` taşıma, `--headers` indeksleme, `--sitemap-coverage` tam site haritası denetimi içindir. Ağ çağrısı yapılmaz.

### Trafik kapsamı

Trafik raporu değişen sayfaları, hatalı sayfaları ve eşleşmeyen tıklamaları ayrı gösterir. `--sources` ile kaynak dosyaları belirtin.

### Kontrol grupları

Kontrol gruplu ölçüm için `serpweft-ops cohort study.json` kullanın. Çakışma, eksik dönem veya ayrışan ön eğilimde sonuç belirsiz kalır.

### Route manifests and Action parity

`SERPWEFT_ROUTES` ile önizlemeye kaynak ve ortak şablon kanıtı ekleyin. Yerleşik Action ile Marketplace sürümünün çıktıları CI’da karşılaştırılır.

### Organic landing page outcomes

`serpweft-ops analytics ga.json` yerel GA4 özetini işler. Canlı okuma ayrı servis hesabı ister. Sorgulara dönüşüm atfedilmez.

### Streaming Search Console exports

BigQuery CSV çıktısını `serpweft-ops bulk bulk.json` ile işleyin. `weights --requests` sayfalama isteklerini sınırlar.

### Scheduled milestones and traffic alerts

`serpweft monitor` ile 7, 14 ve 28 günlük sonuçları toplayın. `serpweft-ops alerts` haftanın aynı günlerine göre trafik kaybını kontrol eder. Zamanlayıcı isteğe bağlıdır.

### From pull request to measured deployment

`serpweft-ops review` ile tam commit ve sayfa adresini doğrulayın. MCP önizlemesinde derleme kanıtını okuyun. `record --review` ile rapor özetini saklayın, geri alımları `--rollback-of` ile ilişkilendirin. Eski kayıtlar geçerlidir.

### main dalındaki ek bağlantı kontrolü

Kaynak depoda kullanılabilir. `python -S scripts/link_review.py --before old --after new --base https://example.org/` ile bağlantı veren sayfa sayısındaki düşüşleri görün. `--fragments` yeni kırık bölüm hedeflerini, `--minimum minimum.json` kritik adreslerin alt sınırını denetler. Örnek dosya `{"https://example.org/product.html":2}`. Bu iki isteğe bağlı denetim başarısız olursa çıkış kodu 1 olur.

### Deney ölçümü

`cohort` artık varsayılan olarak büyüme oranlarını karşılaştırır. Mutlak ve göreli sonuçlar uyuşmadığında `decision` alanı karar vermeyi erteler. [Ölçüm kılavuzu](MEASURE.md).

### Tarama izinleri ve yönlendirmeler

Googlebot kuralları adres bazında uygulanır. Boş render ve hedefteki `noindex` ayrıca denetlenir. [Dağıtım dosyaları](DEPLOYMENT_CHECKS.md).

### Çok dilli sayfalar ve kapsam

Türkçe alternatif bağlantılar, ürün teklifleri ve kaynak yolları doğrulanır. Birden fazla tarama başlangıcı için `--entrypoint` kullanın. Dönem karşılaştırmasında `data_state="final"` kesinleşen verileri seçer.

### PR incelemesi

`python -S scripts/pr_demo.py` ile Google hesabı olmadan örnek hatayı ve düzeltmeyi deneyin. [GitHub özeti](PR_GUIDE.md) varsayılan olarak dosya ve adres ayrıntılarını gizler.

### Tarayıcıyla doğrulama

`serpweft-capture --help` ile yerel mobil ve masaüstü render, konsol, ağ hataları ve ekran görüntülerini inceleyin. [Kurulum](CAPTURE.md).

### Dönüşüm ve gelir

`serpweft-ops value report.json` ile açılış sayfası bazında dönüşümleri ve gelir değişimini inceleyin. [Kapsam ve dönem kontrolü](VALUE.md).

### Deney planı

`serpweft-study` ile kontrol grubunu ve ölçütü yayından önce kaydedin. [Deney kılavuzu](STUDIES.md) geri alma, ön dönem ve örnek büyüklüğü kontrollerini içerir.

### Proje yönetimi

`portfolio` tek siteyi, `sites` aynı müşterinin birden çok sitesini inceler. [Portföy kılavuzu](PORTFOLIO.md) maliyet ve kapsam denetimlerini açıklar.

### Ortak şablonlar

`serpweft-ops frameworks project.json` ortak dosyaların etkisini ve aday eşleşmeleri gösterir. [Yedi framework için örnekler](FRAMEWORKS.md).

### Performans karşılaştırması

`serpweft-ops performance input.json` Lighthouse laboratuvar sonuçlarını ve CrUX saha ölçümlerini ayrı değerlendirir. [Bütçeler ve eşikler](PERFORMANCE.md).

### Rakip analizi

`serpweft-ops competition input.json` yetkili dışa aktarımlarla rakipleri, kaybedilen kelimeleri ve bağlantı fırsatlarını değerlendirir. [Veri biçimleri](COMPETITION.md).

### Yapay zekâ görünürlüğü

`serpweft-ops visibility input.json` Google raporlarını, gözlemlenmiş alıntıları ve yönlendirmeleri ayrı gösterir. [Karşılaştırma sınırları](VISIBILITY.md).

## Editör kurulumu

```sh
uv tool install https://github.com/tahaemree/serpweft/releases/download/v18.0.0/serpweft-18.0.0-py3-none-any.whl
serpweft login --client /private/desktop-oauth.json --profile seo
serpweft setup --client codex --profile seo --site sc-domain:example.org
```

Örnek dosya yolunu ve siteyi değiştirin. Codex için `codex` seçeneği TOML, Claude Code ve Cursor için `claude` veya `cursor` JSON üretir. Çıktıyı diğer sunucuları koruyarak ayarlara ekleyin. Editörün PATH üzerinden `serpweft` komutuna erişebildiğini kontrol edin. Editörü yeniden başlatıp `doctor` çağırın. Kurulum komutu mevcut dosyaları değiştirmez. Google oturumunu `login` açar ve işletim sistemi kasasına kaydeder.

### Sürüme bağlı SEO planları

`serpweft-ops workspace examples/workspace.json` ile çevrimdışı plan üretin. MCP önizlemesi için [kılavuzdaki](WORKSPACE.md) müşteri, mülk, sayfa ve commit bilgilerini eşleştirin. Mevcut ayarlar çalışmaya devam eder. Plan yayın yapmaz ve ücretli hizmet çağırmaz.

### Karar tutarlılığı

Eşleşmeyen bulgular korunur. `required_evidence` zorunlu kanıtları seçer. Önizleme yüksek riski ve isteğe bağlı AI analizini taşır.

### Yönlendirme ve indeksleme

Meta refresh, tarihli robots kuralları ve HTTP Link çakışmaları denetlenir. Saat dilimi belirtilmemiş tarihler UTC olarak yorumlanır.

### Tarayıcı kanıtı

`--device mobile` veya `--device desktop` ile kaynak ve son DOM arasındaki kayıpları karşılaştırın.

### Kod değişikliklerinin etkisi

`changed_files` alanıyla ortak şablonların etkisini, eşleşmeyen dosyaları ve doğrulanacak örnek URL’leri görün.

### Canlı kontrol

Yayın sonrası HTTP durumu, başlık, robots ve canonical sapmalarını 15 dakika ve 24 saat sonra kontrol edin.

### Sağlayıcılar

`provider` komutu önce maliyet tahminini gösterir. Ortamdan tek işlem onayı ve anahtar verilmeden istek göndermez.

### Artımlı tarama

`--parse-cache` değişmeyen dosyaların önceki analizini kullanır. Grafik ve site genelindeki kontroller her seferinde yeniden hesaplanır.

### Bağlantı ağı

`network` komutu tıklama derinliği, erişilemeyen sayfalar ve ortak sorgulardan bağlantı önerileri üretir.

### Deney geçmişi

`lessons` ve MCP önizlemesi benzer değişikliklerin geçmişini özetler. Çakışmalar, geri alınan yayınlar ve eksik sonuçlar ayrı tutulur.

### Yerel yönetim paneli

`serpweft-ops dashboard examples/dashboard.json --output rapor.html` ile bağlantısız çalışan, filtrelenebilen ve yazdırılabilen özel bir rapor üretin.

### Pilot değerlendirmesi

Üç açık kaynak deposundan 36 PR çifti incelendi. 72 kontrollü değişiklik yakalandı. Gerçek yanlış alarm oranı için bağımsız insan etiketleri gerekir.

### SerpWeft 7 yayın paketi

`release` komutu MCP girdisini, HTML panelini, doğrulama adımlarını ve geri alma planını özel bir dizine yazar. `verify-release` dosya bütünlüğünü ve yeniden hesaplanan planı denetler. Yayın kararı insanda kalır.

### v7.0.1 · yenilikler

Yayın kapısı artık hedef sayfa ve rota sayısını denetler. Sıfır tıklama ile eksik kayıt ayrı değerlendirilir.

### v7.0.2 · yenilikler

Uyumsuz dönemler, kanallar, mülkler ve saat dilimleri sıralamaya katılmaz. Gözlemler ayrı kalır.

### v7.0.3 · yenilikler

Canlı izleme HTTP canonical ve dil bağlantılarını HTML ile karşılaştırır. Süre sonu ve gövdedeki etiketler ayrıca denetlenir.

### v7.1.0 · yenilikler

Sayfa ve dil parametreleri render karşılaştırmasında korunur. Yalnız herkese açık değerlerde SERPWEFT_QUERY_KEYS=category,color kullanın. Dosya erişilebilirliği sorgusuz rota üzerinden hesaplanır.

### v7.2.0 · yenilikler

İzleme her sayfa için ayrı takvim ve iki sınırlı tekrar destekler. Önceki izleme dosyasını arşivleyip yeni durum dosyası oluşturun. Ölçülemeyen sayfalar düzelmiş sayılmaz.

### v7.3.0 · yenilikler

Sağlayıcı isteklerinde on dakika geçerli tek kullanımlık onay ve günlük, aylık tahmini harcama sınırları zorunlu oldu. Kurulum PROVIDERS.md içinde.

### v7.4.0 · yenilikler

Yedi depodan 125 PR ile çevrimdışı deney yapıldı. Pilot raporu artık güven aralıklarını, 28 günlük takibi ve örnek yeterliliğini ayrı gösterir.

### v7.5.0 · yenilikler

Kaynak dosya bazlı değişiklik önizlemesi, doğrulama ve geri alma kapsamı CLI ile MCP çıktısına eklendi. Dosyalara otomatik yazılmaz.

### v7.6.0 · yenilikler

Yerel tarayıcıda geç DOM değişimleri, açık Shadow DOM sayıları ve hydration uyarıları ölçülür. Ekran görüntülerini özel bir HTML dosyasında karşılaştırabilirsiniz.

### v7.7.0 · yenilikler

Deney kaydından önce serpweft-ops match examples/match.json komutuyla dört haftalık karşılaştırılabilir kontrol sayfaları bulun. Eşleşme nedensellik kanıtı değildir.

### v7.8.0 · yenilikler

Altı sağlayıcı için kaynak, pazar ve ölçüm zamanı korunur. Eski yanıtları serpweft-ops normalize DOSYA ile ücretsiz çevrimdışı işleyebilirsiniz.

### v7.9.0 · yenilikler

Özel rapora dosya ve satır, önceki ve sonraki değer, izleme durumu ve sağlayıcı maliyetleri eklendi. Windows ekran görüntülerinde yazılımsal çizim kullanılır.

### v8.0.0 · yenilikler

Yeni sürüm paketi, ajan görevleri ve paneli yerel girdilerden yeniden oluşturup doğrular. Eski paketleri oluşturan sürümle kontrol edin. Geçiş adımları için [yayın kılavuzuna](RELEASE_GUIDE.md) bakın.

### v8.0.1 · yenilikler

SDK 2.4.1, uv 0.14.0 ve Python 3.15 konteynerine geçildi. Ortamı uv sync --locked ile yenileyin. WordPress başlıkları ve 404 sonrasında kapanan alarmlar düzeltildi.

### v8.0.2 · yenilikler

Ajan görevleri ret ve bekletme kararlarını korur. Bağımsız doğrulama için SERPWEFT_MANIFEST_SHA256 kullanın. Paketleri üreten sürümle doğrulayın.

### v8.0.3 · yenilikler

Deneylerde önce geçerli çift sayısı artırılır, ardından toplam fark azaltılır. 512 farklı uygunluk grafiği bağımsız olarak doğrulanır.

### v8.1.0 · yenilikler

Şablon sayımları ve kardeş sayfalar bir kez indekslenir. Güvenilir yerel derlemelerde --parse-cache ile --trust-file-stats kullanılabilir. Yayın öncesinde içerik doğrulamalı normal taramayı çalıştırın.

### v8.2.0 · yenilikler

Genel bağlantı metinleri, taranamayan bağlantılar, boş uygulama kabukları, engelli JS ve CSS, render sonrası noindex ve canonical hedefleri denetlenir.

### v8.3.0 · yenilikler

Konu kayması, niyet değişimi, metin kaybı ve rakip başlıklar yerel sözcük analiziyle işaretlenir. Bulgular otomatik engelleme oluşturmaz.

### v8.4.0 · yenilikler

Yerel sitemap dosyasından trafik öncelikli izleme grupları oluşturun. Aynı alan adı yönlendirmeleri, geçmiş ve isteğe bağlı sayısal bildirimler desteklenir.

### v8.5.0 · yenilikler

Yetkili Semrush sonuçları rekabet incelemesine doğrudan aktarılır. Hacim, zorluk, niyet ve sıralama değişimi desteklenir. CI, Action 2.4.0 sürümüne sabitlendi.

### v8.6.0 · yenilikler

Bağımsız ve izinli AI yanıtlarından aynı soru setindeki marka görünürlüğünü, alıntılanan sayfaları ve rakiplerin öne çıktığı konuları karşılaştırın. Örnek komut serpweft-ops geo examples/geo.json.

### v8.7.0 · yenilikler

Kayıtlı deneylerin dönüşüm ve gelir etkisini karşılaştırın. Kapsamı, önceki eğilimleri ve belirsizlik aralıklarını serpweft-ops outcomes examples/outcomes.json ile inceleyin.

### v8.8.0 · yenilikler

Aynı kaynakla eşleşen benzer değişikliklerin geçmişi ajan görevlerine eklenir. Çakışan, geri alınan ve belirsiz deneyler ayrılır. Önceki düşüşler ayrıca inceleme gerektirir.

### v8.9.0 · yenilikler

Çevrimdışı panelde projeler arasında geçiş yapın, risk düzeyine göre filtreleyin ve tabloları sıralayın. Çoklu müşteri raporlarını kurum içinde tutun.

### v9.0.0 · yenilikler

CLI, yayın paketi ve salt okunur MCP önizlemesi aynı kararları, geçmişi, içerik uyarılarını ve takip takvimini kullanır. [Geçiş ve hızlı başlangıç](V9.md) · [Portföy](WORKSPACE.md) · [Doğrulama](PILOT.md).

### v9.0.1 · yenilikler

Engel ekranları ve beklenen içeriği taşımayan yanıtlar indeks hatası yerine ölçülemeyen gözlem olarak yeniden denenir.

### v9.0.2 · yenilikler

Head etiketini örtük kapatan içerik ve noscript farklılıkları artık ayrı inceleniyor.

### v9.0.3 · yenilikler

Büyük sayfalar yerelde analiz edilir. MCP ham HTML yerine doğrulanan bulgu kodlarını ve sayıları alabilir.

### v9.1.0 · yenilikler

Mobil ve masaüstünde kaynak HTML, JavaScript kapalı DOM ve çalıştırılmış DOM karşılaştırılır. Eksik gözlem başarı sayılmaz.

### v9.2.0 · yenilikler

Büyük HTML çıktıları sınırlı gruplarda taranır. Özel SQLite dosyasıyla kesilen tarama sürdürülebilir.

### v9.3.0 · yenilikler

Ajan planları kaynak ve çıktı satırlarını ayırır. Cihaz kanıtı zorunlu tutulabilir. Güvenilir CI imzası doğrulanabilir.

### v9.4.0 · yenilikler

Screaming Frog tarama sonuçları, yetkili Semrush ve Ahrefs verileriyle aynı tarih, ülke, cihaz ve URL üzerinden birleştirilir.

### v9.5.0 · yenilikler

Türkçe ve diğer dillerde terim eşleme, marka koruma, sorgu çakışması ve iç bağlantı önerileri eklendi.

### v9.6.0 · yenilikler

Yetkili yapay zekâ gözlemlerinde marka görünürlüğü, kazanılan ve kaybedilen sayfalar ile eksik tarihler ayrı izlenir.

### v9.7.0 · yenilikler

Hreflang, yapılandırılmış veri ve sitemap değişiklikleri izlenebilir. Tekrarlanan uyarılar trafik ve sürüm bilgisiyle gruplanır.

### v9.8.0 · yenilikler

Gelir ve dönüşüm ölçümünde aynı şablona bağlı çiftler gruplandırılabilir. Beşten az bağımsız birimde aralık üretilmez.

### v9.9.0 · yenilikler

Ortam kontrolü, düzeltme paneli ve insan değerlendirmeli saha doğrulaması eklendi. Eski örneklem eşiği ayrı tutulur.

### 18.0.0

[v10 kılavuzu](V10.md) ile yeni şemalara geçin. Kaynak konumlarını, cihaz gözlemlerini, rekabet ve atıf geçmişini aynı panelde inceleyin.

### v10.0.1

Envanter her çalıştırmada içeriği doğrular ve eksik URL kayıtlarını yeniden işler.

### v10.0.2

Beş dilde erişim ekranları ve normal yardım yazıları ayrı sınanır.

### v10.0.3

Deney kümeleri kayıt özetine bağlanır. Katı CI doğrulaması commit ve bağımsız kanıt ister.

### v10.1.0

Cihaz karşılaştırması bağlantıları, dil değişikliklerini ve geç yüklenen içeriği denetler.

### v10.2.0

İzinli tek alan adında hız, derinlik ve istek bütçesiyle bağlantılar, yönlendirmeler ve erişilemeyen site haritası adresleri denetlenir.

### v10.3.0

PR özeti ortak kaynak etkisini ve eşlenmeyen bulguları gösterir. Ayrıntılı karşılaştırma özel pakette kalır.

### v10.4.0

Ajan değişikliklerini ortak bir temel sürüm, yetkili kaynak listesi, cihaz ve kardeş sayfa kanıtlarıyla doğrulayın.

### v10.5.0

Türkçe iyelik, çoğul ve hâl ekleri sorgu terimleriyle karşılaştırılır. Korunan marka adları ve terim kapsamı ayrı gösterilir.

### v10.6.0

`provider-check` ile eski, tekrarlanan veya eşlenemeyen sağlayıcı yanıtlarını analizden önce ayırın.

### v10.7.0

`geo-track` planlanmış sorgulardaki eksikleri bulur ve aynı sorgular üzerinden rakiplerin kaynak gösterilme oranlarını karşılaştırır.

### v10.8.0

Toplu dağıtımın tek başına tekrar kanıtı sayılmasını önledim. Panel artık ölçüm pencerelerini ve farklı commit sayılarını gösteriyor.

### v10.9.0

`serpweft init` çevrimdışı bir örnek panel oluşturur. `audit` proje dosyasını işler. `connect` istemci ayarlarını ekrana yazar. Parametresiz komut MCP sunucusunu çalıştırmaya devam eder.

### v11.0.0

`serpweft init` ile başlayın. `repair-check` artık her düzeltme için kaynak eşlemesini, inceleme kapsamını ve cihaz kanıtını doğruluyor. [Geçiş rehberi](V11.md).

### v11.0.1

Tarama ve izleme HTTP başlıklarını ortak değerlendiriyor. Birlikte keşfedilen yönlendirme döngüleri ve sonu 404 veya 410 olan bağlantılar raporlanıyor.

### v11.0.2

Onarım kontrolü taşınan, tekrarlanan ve ağırlaşan bulguları ayırır. MCP proje verilerinde yinelenen alanları reddeder.

### v11.0.3

Geçersiz ölçümler ve hedefsiz veriler reddediliyor. Rakip alt alanlarıyla çakışan atıflar iki kez sayılmıyor.

### v11.1.0

Günlük AI gözlemlerini birleştirin. Çakışmalar reddedilir, eksik günler, maliyet ve sağlanan duygu etiketleri izlenir.

### v11.2.0

İki Git sürümünü tek komutla karşılaştırın. Özel rapor, dosya değişiklikleri ve PR özeti oluşturulur. Uzak taslak isteğe bağlıdır.

### v11.3.0

Mobil tarayıcı kimliği, açık Shadow DOM bağlantıları, dil ve bölge kodları ile göreli hreflang adresleri denetleniyor.

### v11.4.0

Sağlayıcı geçmişi, sorgu hacmi, zorluk ve niyet saklanıyor. Kullanıcı bazlı günlük limitler genel bütçeyle birlikte uygulanabiliyor.

### v11.5.0

pulse zamanlama ve olay geçmişini SQLite içinde tutar. ETag ile gereksiz indirmeleri azaltır ve Retry-After süresini bekler.

### v11.6.0

Kayıtlı deney gruplarına CRM ve Search Console sonuçları eklendi. AI yönlendirmeleri sayfa düzeyinde karşılaştırılıyor.

### v12.0.0

`serpweft handoff` Git geçmişini ve izinli dosyaları denetler. Özel yayın paketi, eksik ölçümler ve geri alma adımları [v12 rehberinde](V12.md).

### v12.0.1

Onarım denetimi liste sınırından bağımsız çalışır. Aynı commit için devices.batches ile parça parça kanıt verebilirsiniz.

### v12.0.2

PDF ve bağlantı hataları diğer sayfaları bekletmez. Robots, hız sınırı ve sunucu hatalarında site beklemeye alınır.

### v12.0.3

GSC için kesinleşmiş, çakışmasız veri gerekir. Sabit farklar uyarı üretir. Birden fazla ölçütte Bonferroni düzeltmesi uygulanır.

### v12.1.0

Onarım klasörünü verify ile doğrulayın ve SERPWEFT_HANDOFF_SHA256 değerini bağımsız saklayın. Mobil ve masaüstünde aynı anda değişen robots ve canonical artık incelemeyi durdurur.

### v12.2.0

`serpweft analyze . --public dist --base https://example.org` yerel HTML çıktısını inceler. `--traffic clicks.json` için aynı kapsamdaki önceki ve son tıklamaları `{"/":[20,5]}` olarak verin.

### v12.3.0

`serpweft fix --review --public out --allow-source app/page.tsx` izinli dosyalara göre görev hazırlar. Belirsiz rotalar ayrı kalır. Değişiklik için Codex veya Claude Code yetkisi gerekir.

### v12.4.0

Tarama karşılıklı dil bağlantılarını, canonical hedeflerini ve gelen bağlantı sayılarını denetler. pagination=true sayfalamayı açar. frontier listesini yeni taramanın seeds alanına verin.

### v12.5.0

geo-track tek günle başlayabilir. Günlük pay aynı model, kaynak, dil ve cihazdaki takip edilen marka anılmalarına göre hesaplanır. Veri yoksa tahmin yapılmaz.

### v12.6.0

Çalışma alanı ilk beş önceliği kaynak bazında gruplar. Tıklama ve etkinlik toplamları gözlemlenen kapsamı gösterir. Eksik veriler sıfıra dönüştürülmez.

### v12.7.0

Kalıcı sunucuda pulse çalıştırın. Son yedi günün olay özeti ve bekleyen bildirimler SQLite üzerinde korunur. Bildirimler varsayılan olarak kapalıdır.

### v12.8.0

Panelde ilk beş grup ve tüm kaydedilmiş bağlantılar gösterilir. `serpweft-ops brief examples/dashboard.json --output brief.html` müşteri ve dosya adları içermeyen yazdırılabilir bir özet üretir.

### v12.9.0

Kalıcı tarama için SERPWEFT_CRAWL_DB ve run_id kullanın. Her tamamlanan turdan sonra kuyruk kaydedilir. Cihaz hataları ayrıntılı kodlarla gösterilir. Test kapsamı V13-VALIDATION.md dosyasındadır.

### v14.0.0

`serpweft analyze . --public dist --base https://example.org --output ../analiz.html` ile ilk raporu oluşturun. Yinelenen başlıkları ve erişilemeyen rotaları inceleyin. Kaynak izinlerini, Git kanıtını ve iki cihazdaki sonuçları doğrulayın. [Geçiş kılavuzu](V13.md) ve [test kapsamı](V13-VALIDATION.md).

### v13.0.1

Hedef ve şema değişiklikleri ayrı bulgu sayılır. Atlanan dosyalar onarım planına yansır.

### v13.0.2

Bağlantı nitelikleri ve cihaz kapsamı doğrulanır. Günlük AI payıyla birlikte örneklem kapsamı ve istem başına oran gösterilir.

### v13.0.3

analyze ve fix komutlarında --url-style strip-html veya directory kullanın. --slash-aliases yalnızca doğrulanmış yönlendirmeler içindir.

### v13.1.0

Cihaz kontrolü varsayılan olarak DOM hareketini izler. 750 ms kararlılık sağlanmazsa inceleme durur. Sabit süre için settle_ms verin.

### v13.2.0

crawl-many en fazla dört ayrı izinli sunucuyu paralel tarar. Kalıcı taramalar bekleme sürelerini ve tekrarlayan sunucu hatalarını kaydeder.

### v13.3.0

Site haritası, takip edilen bağlantılar, içerik benzerliği ve göreli iç bağlantı ağırlıkları incelenir. Bunlar arama motoru puanları değildir.

### v13.4.0

İndeks riskleri önce gösterilir. Etkinlik ve tıklama kaybı ayrı hesaplanır. Gösterim ve tıklama oranı etkileri MEASURE.md içinde açıklanır.

### v13.5.0

market-history aynı pazar, cihaz ve sağlayıcının zaman serilerini karşılaştırır. Eksik gözlemler kayıp sayılmaz.

### v13.6.0

Günlük dışa aktarımları --inbox ile izleyin. --through son beklenen gündür. Eksik günler ve atıf kaynakları raporlanır. Komut ücretli istek yapmaz.

### v13.7.0

fix --review ile oluşturduğunuz planı --output ile saklayın. Değişiklik ve derlemeden sonra --baseline-plan ile kapsam, hedefler ve kaynak özetlerini karşılaştırın. Git ve tarayıcı kontrolleri ayrıca gereklidir.

### v13.8.0

Çevrimdışı raporda öncelik veya tıklama derinliği seçerek rotaları filtreleyin. Arama, sıralama, sayfalama ve yazdırma desteklenir.

### v13.9.0

`python scripts/benchmark14.py` ağ kullanmadan 200 hedefte beşer bozulmayı ve 10 bin ile 100 bin sayfalık taramaları sınar. Yeni kayıtlarda tam kapasiteye ulaşmak tek başına veri kaybı sayılmaz.

### v14.0.0

[Etkileşimli raporu açın](https://tahaemree.github.io/serpweft/audit.html). Önceki planları yeniden üretin. Her değişen kaynakta giderilmiş bir bulgu aranır. Yalnızca korunan sorgu parametreleriyle erişilen yollar ayrı işaretlenir. Git, tarayıcı ve insan onayı gereksinimleri devam eder.

### v14.0.1

Döngüye giden bağlantılar ve doğrulanamayan canonical hedefleri raporlanır. 429 yanıtlarında üç deneme sınırı uygulanır. Bağlantı sınırında takip edilen hedefler önceliklidir.

### v14.0.2

Next.js iç içe rota grupları eşleşir. Sıralama geçmişi ölçüm aralığını gösterir. Marka sırası tek başına çakışma oluşturmaz.

### v14.0.3

Dosyasız URL kanıtları iki sürümde aynı kaynağa bağlıysa, izinli kaynak değişmişse ve cihaz doğrulanmışsa kabul edilir.

### v14.1.0

Varsayılan gözlem beş saniyeye uzatıldı. Hazır sinyali ve 750 ms sessizlik sağlanırsa ölçüm erken bitebilir. Bekleyen sinyal doğrulamayı engeller.

### v14.2.0

`serpweft-ops render-review examples/render-review.json` ile izinli HTML ve DOM kayıtlarını tarama özetleriyle eşleştirin. Eksik cihazlar ve kritik farklar doğrulamayı durdurur.

### v14.3.0

`serpweft-ops simulate-links examples/simulate-links.json` bağlantıları değiştirmeden etkisini tahmin eder. Yeni planlar derinlik ve ağırlık farkını gösterir. Trafikli sayfa derinleşirse kontrol durur.

### v14.4.0

Her dosyaya tek bir izinli Ahrefs, Semrush veya DataForSEO aktarımı koyun. Günlük izleme eksik tarihleri ve en güçlü rakiple aranızdaki farkı gösterir. Eksik tarihlerde günlük değişim hesaplanmaz.

### v14.5.0

AI paneline market girdisi ekleyerek sıralama ve alıntıları eşleştirin. İzinli günlük yanıtlardan marka adları yerelde çıkarılır. Örneklem belirsizliği ve eksik ölçümler ayrı görünür.

### v14.6.0

Framework raporunu `--sources` ile verin. Yalnızca doğrulanmış ve aynı siteye ait kaynaklar kullanılır. Dosya izinleri korunur ve paylaşılan şablonlar ayrıca incelenir.

### v14.7.0

`serpweft rehearse` onaylanan değişiklikleri geçici kopyada dener. Denetleyici yalnızca CLI üzerinden seçilir. Başarı veya hata durumunda deneme kopyası kaldırılır. [Kılavuz](REHEARSE.md).

### v14.8.0

`serpweft-ops follow-up examples/follow-up.json` aynı deney grubunda 7, 14 ve 28 günlük takibi gösterir. Eksik ölçüm veya yetersiz kanıt durumunda yatırım getirisi sunulmaz.

### v14.9.0

[Ölçüm kılavuzu](V15-VALIDATION.md) kontrollü hata denemelerini, beş kaynak düzeninde onarım testlerini ve insan değerlendirmesi hazırlığını açıklar.

### v15.0.0

`review_project_change` aracı kaynak, geçmiş deney ve bağlantı etkisini birlikte gösterir. [Bağlantı simülasyonu](https://tahaemree.github.io/serpweft/#simulate) · [Geçiş kılavuzu](V15.md)

### v15.0.1

Organik dönüşümler ve pazar verisi birlikte işlenir. Satırlarda alan adı ve sahiplik görünür.

### v15.0.2

Güncel veri yoksa eski fırsatlar gizlenir. Eksik kohortlar ve eşleşmeyen tarihler ayrıca gösterilir.

### v15.0.3

Trafiği bilinmeyen sayfaların derinleşmesi onayı durdurur. Dolaylı bağlantı düzelmeleri ayrı ele alınır.

### v15.1.0

`render-review --inbox` aynı run_id değerli 100 parçayı sırayla işler. Mobil ve masaüstü eksikleri ile dosya özetlerini raporlar.

### v15.2.0

`devices` girdisinde `critical: true` kullanın ve settle_ms vermeyin. Sekiz saniyelik gözlem erken hazır sinyalini dikkate almaz.

### v15.3.0

SERPWEFT_CRAWL_REPORT ile özel raporu seçin. `diagnose_crawl` izinli mülkün eksiklerini ve devam adımlarını gösterir.

### v15.4.0

`provider-batch` en fazla 20 isteği toplam bütçeye göre denetler. Önizleme sonrası tek kullanımlık onay ve maliyet kaydı gerekir. Hata halinde kalan çağrılar yapılmaz.

### v15.5.0

`geo-sample` tek bir genel sorguyu önizler. Maliyet onayıyla OpenAI web araması çalışır. Başarılı çıktıyı GEO klasörüne kaydedin. API örnekleri tüketici arayüzünden ayrı tutulur.

### v15.6.0

`content-map` içinde izinli rakip örneklerini `benchmarks` alanına ekleyin. Aynı sorguda birden fazla alanın kullandığı eksik terimleri ve başlık kapsamını inceleyin.

### v15.7.0

`pulse` her adresin son 30 farklı sürümünü alan özetleriyle saklar. Değişiklik zamanı ve alanlar görünür. Ham HTML geçmişe yazılmaz.

### v15.8.0

`rehearse --recheck` geçici kopyada güvenilen derleme sonrasında planı yeniden üretir. Aynı kaynak ve trafik girdilerini kullanın. Çıktı inceleme taslağıdır.

### v15.9.0

`pilot` ikinci değerlendirici ve etiketlerini alır. Bağımsız eşleşmeleri ve itirazları gösterir. `scripts/render_scale.py` iki cihazdaki parçalı işleme sınırını doğrular.

### v16.0.0

[v16 kılavuzu](V16.md) ile başlayın. `audit-project`, `plan`, `simulate` ve `verify` komutları eklendi. Pazarları ayrı değerlendirin, cihazları doğrulayın ve kontrol grubuyla tıklama farkını inceleyin. Eksik kanıt incelemeyi durdurabilir. Günlük AI örneklemesi ayrıca onay gerektirir.

### v16.0.1

Pazar ve GEO verisinde harf büyüklüğünden kaynaklanan fırsat kaybı giderildi. Farklı mülklerden gelen kayıtlar reddedilir.

### v16.0.2

Günlük fark ile gözlem aralığı ayrıldı. Hedefsiz yönlendirmeler ve yanlış kaynak eşlemesi işlem öncesinde denetlenir.

### v16.0.3

Ortak şablonların etkilediği sayfalar karşılaştırılır. Belirsiz düzenlemeler durdurulur, dolaylı bağlantı kazanımları ayrıca listelenir.

### v16.1.0

Kritik cihaz ölçümü 12,5 saniyeye çıkarıldı. critical_ms 8000–20000 aralığında ayarlanır. Ağ ve DOM sakinleşmeden sayfa kararlı sayılmaz.

### v16.2.0

Tarama girdisinde renders ile HTML özeti ve DOM verilebilir. Eşleşen sayfaların bağlantıları mevcut izinlere göre taranır. Parçalı inceleme değişen kaynakları ayırıp onayı durdurur.

### v16.3.0

İsteğe bağlı run_approved_crawl aracı yalnızca sunucunun önceden onayladığı tek işi başlatır. İstemci URL, dosya veya komut gönderemez. Varsayılan 32 araç salt okunur kalır.

### v16.4.0

Pazar geçmişinde yeni ve kaybolan gözlemler, açık kayıp kayıtları, SERP özellikleri, bağlantı kaynakları ve rakip kesişimi gösterilir. Şehir ve ülke bazında ayrı paneller desteklenir.

### v16.5.0

OpenAI yanında Gemini arama örnekleri için önizleme ve bütçeli onay eklendi. Her modelin rakip atıfları sorgu bazında incelenir. Ham cevap saklanmaz.

### v16.6.0

`content-map examples/editorial.json` kavram eşleşmeleri, tekrar ve güncellik incelemesi sunar. Aynı modelden gelen vektörlerle ortak sorgudaki sayfalar karşılaştırılır. Birleştirme önerileri editör onayı gerektirir.

### v16.7.0

`pulse-history` izinli tek URL için 30 sürümün alan değişimlerini ve son 100 olayı gösterir. Tekrarlayan ve kritik sorunları ayırır. Ek ağ isteği yapmaz.

### v16.8.0

`autopilot` tek komutla kapsam, öncelik, kaynak ve düzeltme dosyalarını hazırlar. Onaylanan aday geçici kopyada doğrulanır. Başarılı prova PR taslağı üretir. Kullanıcının projesinde otomatik yayın yapmaz.

### v16.9.0

Bağımsız saha değerlendirmesi sentetik veriyi dışarıda tutar. İki değerlendiricinin etiketleri, kritik bulgular, geri alma oranı, inceleme süresi ve 28 günlük takip ayrı gösterilir.

### v17.0.0

Autopilot çıktısındaki index.html dosyasını açarak riskleri, etkilenen sayfaları ve sonraki adımı Türkçe inceleyin. Kaynak planı değiştiğinde prova durur. Başarılı provada after.json üretilir. [Geçiş rehberi](V18.md).

### v17.0.1

Yönlendirme kaldırıldığında beklenen son adres kontrol edilir. SE Ranking özet dizisinde yalnızca doğru alan adıyla eşleşen tek kayıt kullanılır.

### v17.0.2

Fırsatlar sağlayıcı, dil ve cihaz bazında ayrılır. Hacim ve zorluk aynı gözlemden alınır. Kaynak ve tarih sonuçta gösterilir.

### v17.0.3

Ana içerik dışındaki başlıklar uyarıyı tetiklemez. render-review için sitemap_scope ile gözlemlenmiş adresleri seçin. İki cihaz kaydı zorunludur. Hariç tutulan adresleri ayrıca inceleyin.

### v17.1.0

Chrome ve Playwright ile `serpweft-ops browser-crawl job.json` kullanın. Betikleri etkinleştirmeden önce [sınırları](CAPTURE.md#authorized-browser-crawl) inceleyin. İki ekran boyutu ve engellenen istekler raporlanır.

### v17.2.0

SQLite tarama kuyruğu varsayılan olarak her 50 istekte kaydedilir. Aynı run_id ile devam edin. crawl-diff iki rapordaki değişiklikleri sıralar. Taranmayan adresler silinmiş sayılmaz.

### v17.3.0

Ahrefs ve DataForSEO bağlantı özetleri için önce provider veya provider-batch üzerinden maliyet önizlemesi alın. Sağlayıcı ve tarih bazında karşılaştırın.

### v17.4.0

market-history ile ilk 3 ve ilk 10 dağılımını, rakip sayfa hareketlerini ve aynı sorguda sıralanan URL’leri inceleyin. Birden fazla URL tek başına trafik kaybını kanıtlamaz.

### v17.5.0

geo-sample artık Claude ve Sonar için kaynaklı API gözlemlerini de işler. Önizlemeyi kontrol edip maliyeti onaylayın. API örnekleri, kullanıcı arayüzündeki sonuçları temsil etmez.

### v17.6.0

intent-audit, ana içerikte beşli kelime dizilerini ve ortak sorguları karşılaştırır. Tekrarlanan bölümleri gösterir. Yetersiz metin ayrı raporlanır. Benzerlik tek başına sıralama kaybı değildir.

### v17.7.0

Onaylı aday ve kontrol betiği ile --check-image sha256:IMAGE_ID kullanarak ağsız yerel Docker provası çalıştırın. Çıkış kodu ve zaman aşımı kaydedilir. Ham günlükler rapora eklenmez.

### v17.8.0

`serpweft-ops studio examples/studio.json --output inceleme.html` ile çevrimdışı inceleme ekranını oluşturun. Türkçe için language alanını tr yapın. Her proje için intent-audit çıktısı ve isteğe bağlı tarama, GEO paneli, trafik geçmişi ekleyin.

### v17.9.0

field-gate iki bağımsız imza, 10 proje, 100 değişiklik, 1.000 etiket ve en az 28 günlük izlem arar. İmzalar kayıt bütünlüğünü doğrular. Müşteri sonuçları ayrıca denetlenmelidir.

### v18.0.0

`serpweft autopilot --studio` ile yerel inceleme ekranı ve arama niyeti raporu oluştur. `--signals` ile izinli sorguları ekle. `SERPWEFT_PLAN` ve `SERPWEFT_INTENT` aynı incelemeye ait olmalı. [Başlangıç ve geçiş](V18.md).
