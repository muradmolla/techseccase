# TeamSec — Finansal Veri Entegrasyon Adaptörü

Banka web servislerinden kredi portföyü verisi çeken, doğrulayan, normalize eden ve her `(tenant, kredi_tipi)` çifti için en güncel snapshot'ı PostgreSQL veri ambarında saklayan pull-tabanlı ETL adaptörü.

---

## Kurulum

**Gereksinimler:** Docker Desktop 4.x+ (Python, Rust veya Node yerel kurulum gerektirmez)

```bash
# 1. Ortam dosyasını kopyala
cp .env.example .env

# 2. Tüm servisleri derle ve başlat
make build

# 3. Arayüzü aç
open http://localhost
```

Diğer sık kullanılan komutlar:

```bash
make up          # Servisleri başlat (yeniden derleme olmadan)
make down        # Servisleri durdur
make restart     # Yeniden başlat
make logs        # Tüm servis loglarını izle
make logs-api    # Yalnızca API logları
make purge-db    # Tüm veritabanı ve volume'ları sil (temiz başlangıç)
make shell-api   # API container'ına bash
make shell-db    # metadata_db psql shell
```

| Servis | Adres | Açıklama |
|---|---|---|
| Frontend | http://localhost | React SPA |
| API | http://localhost:8000 | Django + DRF |
| BANK001 | http://localhost:8001 | Banka simülatörü |
| BANK002 | http://localhost:8002 | Banka simülatörü |
| BANK003 | http://localhost:8003 | Banka simülatörü |
| PostgreSQL | localhost:5432 | Metadata + Ambar DB |

### Varsayılan Kimlik Bilgileri (geliştirme)

| Tenant | API Anahtarı |
|---|---|
| BANK001 | `tenant-bank001-key` |
| BANK002 | `tenant-bank002-key` |
| BANK003 | `tenant-bank003-key` |

### Banka Verisi Yükleme

Senkronizasyon başlatmadan önce CSV dosyalarını banka simülatörlerine yükle:

```bash
curl -X POST "http://localhost:8001/admin/upload?dataset=retail_loans" \
  -H "X-API-Key: bank001-secret-key" \
  -F "file=@retail_credit_masked.csv"

curl -X POST "http://localhost:8001/admin/upload?dataset=retail_payments" \
  -H "X-API-Key: bank001-secret-key" \
  -F "file=@retail_payment_plan_masked.csv"
```

Geçerli `dataset` değerleri: `retail_loans`, `retail_payments`, `commercial_loans`, `commercial_payments`.

---

## Multi-Tenant Tasarım Kararı

**Seçilen yöntem: Paylaşımlı tablolar + `tenant_id` sütunu, iki bağımsız katmanda zorlanan izolasyon.**

### Neden bu yöntem?

| Yaklaşım | Dezavantajı | Karar |
|---|---|---|
| Tenant başına ayrı veritabanı | Bağlantı havuzu N katına çıkar, operasyonel karmaşıklık | Reddedildi |
| Tenant başına ayrı şema | Migration'lar N katına çıkar | Reddedildi |
| **Paylaşımlı tablo + RLS** | RLS disiplini gerektirir | **Seçildi** |

Paylaşımlı tablolar hem operasyonel basitliği hem de tek migration yolunu korur. İzolasyon iki bağımsız katmanda sağlanarak tek nokta başarısızlığı riski ortadan kaldırılır:

**Katman 1 — Uygulama (`TenantManager`):** Her Django QuerySet, JWT claim'indeki `tenant_id` ile otomatik filtrelenir. Tenant ID asla istek gövdesinden veya CSV içeriğinden okunmaz.

**Katman 2 — PostgreSQL RLS:** Ambar tabloları `ENABLE ROW LEVEL SECURITY` ile işaretlidir. Her sorgudan önce:

```sql
SET LOCAL app.current_tenant = 'BANK001';
```

RLS politikası:

```sql
CREATE POLICY tenant_isolation_loan
  ON warehouse_loanrecord
  USING (tenant_id = current_setting('app.current_tenant', true));
```

`SET LOCAL` değişkeni yalnızca mevcut transaction'a kapsayarak bağlantı havuzu yeniden kullanımındaki sızıntıyı engeller. Uygulama katmanındaki bir hata veya atlatma girişimi yine de veritabanı politikasına takılır.

---

## Testleri Çalıştırma

```bash
make test           # Tüm testler (large_file hariç)
make test-api       # Yalnızca REST API endpoint testleri
make test-file      # 200 MB dosya testi (uzun sürer)

make test-k k=TestSync                              # Belirli bir sınıf
make test-k k=TestSync::test_sync_empty_bank_returns_ok  # Belirli bir test
```

### Test Dosyaları

| Dosya | Ne test eder |
|---|---|
| `test_api.py` | Tüm REST endpoint'leri: auth, sync, data, profiling, audit, validation events, bank proxy |
| `test_tenant_isolation.py` | Tenant izolasyonu — çapraz tenant erişim engeli |
| `test_atomic_replacement.py` | Atomik snapshot değişimi |
| `test_data_preservation.py` | Hatalı sync sonrası eski verinin korunması |
| `test_cross_file_validation.py` | Ödeme → kredi çapraz dosya doğrulaması |
| `test_loan_types.py` | RETAIL ve COMMERCIAL bağımsızlığı |
| `test_large_file.py` | 200 MB dosya yönetimi |

---

## API Kullanım Örnekleri

### 1. Kimlik Doğrulama

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"tenant_id":"BANK001","api_key":"tenant-bank001-key"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

### 2. Senkronizasyon Tetikleme

```bash
curl -X POST http://localhost:8000/api/sync \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"tenant_id":"BANK001","loan_type":"RETAIL"}'
```

Yanıt:
```json
{
  "status": "ok",
  "job_id": "a3f1c2d4...",
  "snapshot_id": "2026-05-13T10:00:00Z-rev1",
  "loan_count": 4441,
  "payment_count": 12737,
  "warning_count": 3,
  "warnings": [...]
}
```

Snapshot değişmemişse:
```json
{ "status": "no_changes", "snapshot_id": "2026-05-13T10:00:00Z-rev1" }
```

### 3. Veri Sorgulama

```bash
# Kredi kayıtları (sayfalama destekli)
curl "http://localhost:8000/api/data?tenant_id=BANK001&loan_type=RETAIL&type=loans" \
  -H "Authorization: Bearer $TOKEN"

# Ödeme kayıtları
curl "http://localhost:8000/api/data?tenant_id=BANK001&loan_type=RETAIL&type=payments" \
  -H "Authorization: Bearer $TOKEN"
```

### 4. Profil İstatistikleri

```bash
curl "http://localhost:8000/api/profiling?tenant_id=BANK001&loan_type=RETAIL" \
  -H "Authorization: Bearer $TOKEN"
```

Yanıt (özet):
```json
{
  "loan_count": 4441,
  "loans": {
    "nominal_interest_rate": {
      "type": "numeric",
      "min": "0.052", "max": "0.598", "avg": "0.531", "stddev": "0.041"
    },
    "loan_status_code": {
      "type": "categorical",
      "most_frequent": "OPEN",
      "top_values": [{"value": "OPEN", "count": 4100}]
    }
  }
}
```

### 5. Sync Geçmişi

```bash
curl "http://localhost:8000/api/sync/audit?tenant_id=BANK001" \
  -H "Authorization: Bearer $TOKEN"
```

### 6. Bir Job'ın Doğrulama Olayları

```bash
curl "http://localhost:8000/api/sync/<job_id>/validation" \
  -H "Authorization: Bearer $TOKEN"
```

---

## Proje Yapısı

```
teamsec/
├── external_bank/          # Banka simülatörü (FastAPI, 1 kod → 3 container)
├── adapter/
│   ├── python/             # HTTP fetcher, sync orkestratörü
│   └── rust/               # PyO3 extension: ayrıştır / doğrula / normalize / profille
├── api/                    # Django + DRF (auth, REST endpoint'leri)
│   └── apps/core/          # Modeller: SyncAudit, ValidationEvent, TenantConfig
├── frontend/               # React SPA (Vite + Tailwind + Recharts)
├── warehouse/              # Django app: LoanRecord, PaymentRecord + RLS migration'ları
├── infra/postgres/         # metadata_db + warehouse_db oluşturma scripti
├── tests/
├── docker-compose.yml
└── .env.example
```
