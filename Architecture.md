# Mimari — Finansal Veri Entegrasyon Adaptörü

## İçindekiler

1. [Genel Bakış](#1-genel-bakış)
2. [Bileşen Diyagramı](#2-bileşen-diyagramı)
3. [Teknoloji Kararları](#3-teknoloji-kararları)
4. [Banka Simülatörü](#4-banka-simülatörü)
5. [Multi-Tenancy](#5-multi-tenancy)
6. [Senkronizasyon Pipeline'ı](#6-senkronizasyon-pipelineı)
7. [Rust Çekirdeği (PyO3)](#7-rust-çekirdeği-pyo3)
8. [Doğrulama Pipeline'ı](#8-doğrulama-pipelineı)
9. [Veri Ambarı](#9-veri-ambarı)
10. [Büyük Dosya Yönetimi](#10-büyük-dosya-yönetimi)
11. [Güvenlik](#11-güvenlik)

---

## 1. Genel Bakış

Adaptör, pull-tabanlı bir ETL pipeline'ıdır. Bankalar kendi simüle edilmiş web servislerine kredi portföyü verilerini yükler. Adaptör bu veriyi periyodik olarak (ya da istek üzerine) çeker, doğrular, normalize eder ve veri ambarındaki mevcut snapshot'ı atomik olarak değiştirir.

```
  Bankalar                  Adaptör Platformu
  ────────                  ─────────────────
  BANK001:8001  ──NDJSON──▶
  BANK002:8002  ──NDJSON──▶  Django API  ◀──JWT── Analist / Frontend
  BANK003:8003  ──NDJSON──▶      │
                                 │ PyO3
                            Rust Çekirdeği
                            (doğrula / normalize / profille)
                                 │
                            PostgreSQL
                            ├── metadata_db   (audit, config, olaylar)
                            └── warehouse_db  (kredi & ödeme snapshot'ları + RLS)
```

---

## 2. Bileşen Diyagramı

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Docker Compose ağı                                                      │
│                                                                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐                               │
│  │ bank001  │  │ bank002  │  │ bank003  │  FastAPI + JSON dosya deposu   │
│  │ :8001    │  │ :8002    │  │ :8003    │  Tek kod tabanı, 3 örnek       │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘                               │
│       │              │              │  NDJSON akışları (X-API-Key)        │
│       └──────────────┴──────────────┘                                    │
│                           │                                               │
│              ┌────────────▼──────────────┐                               │
│              │         api:8000          │                               │
│              │   Django + DRF            │                               │
│              │   ┌────────────────────┐  │                               │
│              │   │  adapter/python    │  │  sync orkestratörü            │
│              │   │   fetcher.py       │  │  HTTP istemcisi               │
│              │   │   sync.py          │  │  atomik ambar değişimi        │
│              │   └────────┬───────────┘  │                               │
│              │            │ PyO3 çağrısı │                               │
│              │   ┌────────▼───────────┐  │                               │
│              │   │  adapter_core.so   │  │  Rust extension               │
│              │   │  validator.rs      │  │  ayrıştır · doğrula           │
│              │   │  normalizer.rs     │  │  normalize · profille         │
│              │   │  profiler.rs       │  │                               │
│              │   └────────────────────┘  │                               │
│              └────────────┬──────────────┘                               │
│                           │                                               │
│              ┌────────────▼──────────────┐                               │
│              │       postgres:5432       │                               │
│              │  metadata_db  (audit)     │                               │
│              │  warehouse_db (+ RLS)     │                               │
│              └───────────────────────────┘                               │
│                                                                          │
│  ┌────────────────────┐                                                  │
│  │  frontend:80       │  React SPA (nginx) → /api/ → api:8000           │
│  └────────────────────┘                                                  │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Teknoloji Kararları

| Bileşen | Teknoloji | Gerekçe |
|---|---|---|
| API çerçevesi | Django 5 + DRF | Olgun auth, ORM, sayfalama, migration sistemi |
| Adaptör çekirdeği | Python + Rust (PyO3) | Python I/O orkestrasyonu için; Rust CPU-yoğun ayrıştırma/doğrulama/normalize için |
| Veritabanı | PostgreSQL 16 | JSONB sütunları, Row-Level Security, advisory lock |
| Banka simülatörü | FastAPI | Hafif, async, yerleşik NDJSON akışı |
| Rust derleme | PyO3 + maturin | FFI şablonu olmadan Rust'ı Python extension olarak derler |
| Frontend | React + Recharts + Tailwind | Profil dashboard grafikler |

### Neden Rust?

1. **200 MB CSV performansı** — ~1-2 milyon satır. Rust sıcak yolu Python'a göre 10-50× daha hızlıdır.
2. **Sabit bellek bütçesi** — Rust, Python'daki tüm dosyayı yükleyen bir liste yerine satır satır işler.
3. **Doğruluk** — `rust_decimal` crate'i, oran/tutar aritmetiğinde kayan nokta hatalarını ortadan kaldırır.

---

## 4. Banka Simülatörü

Üç ortam değişkeniyle (`BANK_ID`, `BANK_API_KEY`, `BANK_PORT`) parametrize edilen tek bir FastAPI uygulamasıdır. Docker Compose aynı imajdan üç container çalıştırır.

### Depolama

Veri, JSON dosyasında tutulur ve başlangıçta belleğe yüklenir. Tüm okumalar bellekten sunulur. Yazma işlemleri (`upload/patch`) bellek içi dict'i günceller, ardından `write-to-temp → os.replace()` ile atomik olarak diske kaydeder.

`snapshot_id`, her başarılı yüklemede veya yamada yeniden oluşturulur. Adaptör, veri akışını başlatmadan önce bunu önceki değerle karşılaştırarak değişiklik olup olmadığını tespit eder.

### Endpoint'ler

| Metod | Yol | Açıklama |
|---|---|---|
| `GET` | `/health` | Docker sağlık kontrolü |
| `GET` | `/snapshot/metadata` | `snapshot_id` ve satır sayılarını döndürür |
| `GET` | `/loans?type=RETAIL\|COMMERCIAL` | Kredi satırlarının NDJSON akışı |
| `GET` | `/payments?type=RETAIL\|COMMERCIAL` | Ödeme satırlarının NDJSON akışı |
| `POST` | `/admin/upload?dataset=...` | CSV'den veri setini değiştirir |
| `POST` | `/admin/patch?dataset=...` | `loan_account_number`'a göre satır günceller |

---

## 5. Multi-Tenancy

### Yaklaşım: Paylaşımlı Tablolar + İki Katmanlı Zorlama

Tüm kredi ve ödeme kayıtları, `tenant_id` sütunlu paylaşımlı tablolarda bulunur. İzolasyon iki bağımsız katmanda sağlanır.

```
İstek → JWT doğrulandı → tenant_id alındı
           │
           ▼
    Katman 1: Django TenantManager
    (her QuerySet otomatik olarak JWT'deki tenant_id ile filtrelenir)
           │
           ▼
    Katman 2: PostgreSQL RLS
    (SET LOCAL app.current_tenant = '<id>')
    (politika: tenant_id = current_setting('app.current_tenant'))
```

**Neden iki katman?** Derinlemesine savunma. Uygulama katmanındaki bir hata veya atlatma girişimi yine de veritabanı politikasına takılır.

### Katman 1 — Uygulama

`tenant_id` yalnızca JWT claim'inden alınır; istek gövdesinden, query string'den veya CSV içeriğinden asla okunmaz.

### Katman 2 — PostgreSQL RLS

```sql
ALTER TABLE warehouse_loanrecord ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_loan
  ON warehouse_loanrecord
  USING (tenant_id = current_setting('app.current_tenant', true));
```

Her ambar sorgusundan önce adaptör şunu çalıştırır:

```sql
SET LOCAL app.current_tenant = 'BANK001';
```

`SET LOCAL`, değişkeni yalnızca mevcut transaction'a kapsayarak bağlantı havuzu yeniden kullanımında yanlışlıkla çapraz tenant sızıntısını önler.

### Değerlendirilen Alternatifler

| Yaklaşım | Karar |
|---|---|
| Tenant başına ayrı veritabanı | Reddedildi — bağlantı havuzu × N, operasyonel karmaşıklık |
| Tenant başına ayrı şema | Reddedildi — migration'lar N katına çıkıyor, RLS'e göre avantaj yok |
| Paylaşımlı tablo, yalnızca uygulama filtresi | Reddedildi — tek katman, ORM bypass'a açık |

---

## 6. Senkronizasyon Pipeline'ı

### Tetikleyici

`POST /api/sync` senkrondur. Pipeline tamamlanana kadar HTTP bağlantısı açık tutulur.

### Pipeline Adımları

```
POST /api/sync
  │
  ├─ 1. JWT doğrula, tenant_id'yi al
  ├─ 2. Gövdeyi doğrula (tenant_id, JWT claim'iyle eşleşmeli)
  ├─ 3. pg_try_advisory_lock(hash(tenant_id + loan_type))
  │      → Kilit tutuluyorsa 409 döndür
  ├─ 4. Bankadan GET /snapshot/metadata
  │      → snapshot_id değişmemişse {"status":"no_changes"} döndür
  ├─ 5. GET /loans?type=... akışı (NDJSON)
  │      → Rust: ayrıştır → doğrula → normalize → profil istatistikleri
  │      → Python: bilinen kredi ID'lerini set'e ekle (çapraz dosya kontrolü için)
  │      → Herhangi bir ERROR → iptal et, eski veri dokunulmaz kalır
  ├─ 6. GET /payments?type=... akışı (NDJSON)
  │      → Rust: aynı pipeline
  │      → Python: her ödeme satırını set'e göre kontrol et (O(1) arama)
  ├─ 7. Atomik ambar değişimi (tek transaction):
  │      SET LOCAL app.current_tenant
  │      DELETE FROM warehouse_loanrecord WHERE tenant_id=? AND loan_type=?
  │      COPY ... FROM STDIN (NDJSON → JSONB)
  │      (ödemeler için aynı)
  │      COMMIT
  ├─ 8. SyncAudit ve ValidationEvent kayıtlarını yaz
  ├─ 9. pg_advisory_unlock
  └─ 10. Sonuç JSON'ını döndür
```

### Atomiklik Garantisi

DELETE + INSERT değişimi tek bir PostgreSQL transaction'ında çalışır. INSERT başarısız olursa DELETE otomatik olarak geri alınır. Eski veri asla yarı değiştirilmiş bir durumda bırakılmaz.

---

## 7. Rust Çekirdeği (PyO3)

### Modül Yapısı

```
adapter/rust/src/
├── lib.rs          — PyO3 giriş noktası, process_rows() fonksiyonu
├── models.rs       — Ham→kanonik eşleme ile LoanStatus enum
├── normalizer.rs   — Tarih, oran, para normalize fonksiyonları
├── validator.rs    — Alan düzeyinde ve satır düzeyinde doğrulama
└── profiler.rs     — Streaming istatistik akümülatörü (Welford + frekans haritası)
```

### Python Arayüzü

```python
result = adapter_core.process_rows(
    raw_rows=["...", "..."],   # NDJSON string listesi
    loan_type="retail_loan",
)
# result = {
#   "rows": [...],       # normalize edilmiş satır dict'leri
#   "events": [...],     # WARN ve ERROR olayları (INFO dahil değil)
#   "profiling": {...},  # alan başına istatistikler
# }
```

Çapraz dosya kontrolü (ödeme → kredi referansı) Python pipeline katmanında Python `set` kullanılarak yapılır; büyük ID listelerini Rust'a kopyalamaktan kaçınılır.

### Derleme

`maturin build --release`, crate'i bir platform wheel'ine derler. Dockerfile wheel'i sistem Python'una kurar.

---

## 8. Doğrulama Pipeline'ı

### Önem Seviyeleri

| Seviye | Eylem | Örnek |
|---|---|---|
| `ERROR` | Sync'i iptal et, eski veriyi koru, 422 döndür | `loan_account_number` eksik |
| `WARN` | Satırı kabul et, `ValidationEvent`'e logla | Geçersiz tarih formatı (null'a çevrildi) |

### Normalleştirme Kuralları

| Alan tipi | Girdi varyantları | Çıktı |
|---|---|---|
| Tarihler | `20250901`, `2025-09-01`, `01.09.2025` | ISO `YYYY-MM-DD` |
| Oranlar | `18.5%`, `0.185`, `1850` (bps), `18.5` | Ondalık kesir `NUMERIC(10,6)` |
| Durum kodları | `A`, `ACTIVE`, `OPEN`, `K`, `KAPALI`, `PAID` | `OPEN \| PAID \| DEFAULTED` |
| Para | `1.234,56` (yerel), `1234.56` | `NUMERIC(18,2)` |

**Oran buluşsal yöntemi:** değer > 100 → baz puan; değer > 1 → yüzde; değer ≤ 1 → zaten kesir.

---

## 9. Veri Ambarı

### Şema

```sql
-- warehouse_db

CREATE TABLE warehouse_loanrecord (
  id         BIGSERIAL PRIMARY KEY,
  tenant_id  VARCHAR(20) NOT NULL,
  loan_type  VARCHAR(20) NOT NULL,
  data       JSONB       NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Aynı yapı: warehouse_paymentrecord

CREATE INDEX ON warehouse_loanrecord (tenant_id, loan_type);

ALTER TABLE warehouse_loanrecord ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_loan ON warehouse_loanrecord
  USING (tenant_id = current_setting('app.current_tenant', true));
```

### Snapshot Semantiği

Her `(tenant_id, loan_type)` çifti tam olarak bir snapshot tutar — en son başarıyla senkronize edilen veri. Senkronizasyon tüm snapshot'ı atomik olarak değiştirir. Geçmiş snapshot'lar ambar yerine `metadata_db.core_syncaudit`'te saklanır.

### İki Mantıksal Veritabanı

| Veritabanı | İçerik |
|---|---|
| `metadata_db` | Django uygulama tabloları: `SyncAudit`, `ValidationEvent`, `TenantConfig`, auth |
| `warehouse_db` | `LoanRecord`, `PaymentRecord` + RLS politikaları |

Django DB router (`api/db_router.py`), tüm `warehouse` uygulama modellerini `warehouse_db`'ye yönlendirir.

---

## 10. Büyük Dosya Yönetimi

Hedef: 200 MB'a kadar CSV dosyaları.

| Sorun | Çözüm |
|---|---|
| Yükleme sırasında bellek | `TextIOWrapper(file.file)` ile CSV akışlı ayrıştırma — bytes→str ara kopyası yok |
| Adaptörde bellek | Rust satır satır işler; Python `httpx` ile satır satır akışlar |
| Profilleme belleği | Welford algoritması + sınırlı frekans haritaları — O(alanlar), O(satırlar) değil |
| PostgreSQL belleği | `COPY FROM STDIN` — çok satırlı INSERT'e göre ~3× daha az WAL yükü |
| Olay birikimi | Yalnızca WARN olayları tutulur, 50'de sınırlandırılır — tüm satırlar genelinde INFO birikimi yok |

---

## 11. Güvenlik

### Kimlik Doğrulama

`POST /api/auth/login` ve `POST /api/bank/upload` dışındaki tüm REST API endpoint'leri JWT Bearer token gerektirir. Token'lar `HS256` ile imzalanır ve bir `tenant_id` claim'i taşır.

`POST /api/bank/upload`, bankanın `X-API-Key`'ini Django proxy view'i tarafından sunucu taraflı olarak ortam değişkenlerinden ekler. Banka API anahtarları asla frontend'e ulaşmaz.

### Gizli Bilgi Yönetimi

Tüm gizli bilgiler (JWT anahtarı, banka API anahtarları, tenant API anahtarları, DB şifresi) ortam değişkenleri aracılığıyla iletilir. `.env` dosyası gitignore'dadır.
