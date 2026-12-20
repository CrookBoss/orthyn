# Sample E-Commerce — Kontrollü Demo & Benchmark

Bu proje, Orthyn mimari kural motorunun (`backend/app/rules/schema.py` şemasıyla doğrulanmış `architecture.yaml`) temel bir benchmark/demo senaryosudur. Amacı, katmanlı mimari sınırlarının ve kasıtlı mimari ihlallerinin nasıl tanımlandığını, doğrulandığını ve raporlandığını göstermektir.

## Proje Yapısı

```
benchmarks/sample_ecommerce/
├── architecture.yaml          # Mimari kurallar (rules/schema.py şemasıyla doğrulanmış)
├── README.md                  # Bu dosya
├── frontend/
│   ├── __init__.py
│   └── checkout.py            # UI / checkout arayüzü
├── api/
│   ├── __init__.py
│   └── routes.py              # HTTP rota tanımlamaları
├── services/
│   ├── __init__.py
│   ├── payment_service.py     # Ödeme işleme servisi
│   └── order_service.py       # Sipariş yönetim servisi
├── repositories/
│   ├── __init__.py
│   └── user_repo.py           # Kullanıcı veri erişim katmanı
└── models/
    ├── __init__.py
    └── db_models.py           # User, Product, Order veri modelleri
```

## Normal Katman Akışı

İstenen tek yönlü akış şu şekildedir:

```
frontend -> api -> services -> repositories -> models
```

`architecture.yaml` dosyasında bu akışa uygun `allow` kuralları tanımlanmıştır:

| Kural ID | from | to | Action | Açıklama |
|----------|------|----|--------|----------|
| `frontend-to-api` | frontend | api | allow | Frontend yalnızca API katmanını çağırabilir. |
| `api-to-services` | api | services | allow | API yalnızca services katmanını çağırabilir. |
| `services-to-repositories` | services | repositories | allow | Services yalnızca repositories katmanını çağırabilir. |
| `repositories-to-models` | repositories | models | allow | Repositories yalnızca models katmanına erişebilir. |

Ek olarak iki `deny` kuralı ve bir `cycle_detection` kuralı tanımlanmıştır:

| Kural ID | from | to | Action | Şiddet | Açıklama |
|----------|------|----|--------|--------|----------|
| `frontend-no-models` | frontend | models | deny | critical | Frontend veritabanı modellerini doğrudan içe aktaramaz. |
| `api-no-repositories` | api | repositories | deny | critical | API, services'ı atlayarak repositories'a doğrudan erişemez. |
| `no-circular-dependencies` | — | — | cycle_detection | high | Herhangi iki katman arasında döngüsel import yok. |

## Kasıtlı Mimari İhaller (Benchmark Amacıyla Yerleştirilmiş)

Aşağıdaki 3 ihlal, Orthyn motorunun tespit edebileceği mimari sınır ihlallerini göstermek üzere kasıtlı olarak koddan köküne işlenmiştir. Tüm Python dosyaları geçerli sözdizimine (`py_compile` ile doğrulanmış) sahiptir; ihlaller sadece mimari kural düzeyindedir.

### İhlal 1 — Frontend'den modellere doğrudan import

**Dosya:** `frontend/checkout.py`
**Satır:** `8`
**İçerik:** `from benchmarks.sample_ecommerce.models.db_models import User  # architectural violation (1)`
**İhlal edilen kural:** `frontend-no-models` (frontend → models, `deny`, `critical`)

`frontend/checkout.py` dosyası `benchmarks.sample_ecommerce.api.routes.CheckoutRoutes`'u (legal: frontend → api) çağırmasının yan sıra, `benchmarks.sample_ecommerce.models.db_models.User`'ını doğrudan içe aktarır. Frontend katmanı, veritabanı model katmanına doğrudan erişemez; bu tür erişim `frontend → api → services → repositories → models` zinciri üzerinden akmalıdır.

### İhlal 2 — API'den repositories katmanına doğrudan atlama

**Dosya:** `api/routes.py`
**Satır:** `7`
**İçerik:** `from benchmarks.sample_ecommerce.repositories.user_repo import UserRepository  # architectural violation (2)`
**İhlal edilen kural:** `api-no-repositories` (api → repositories, `deny`, `critical`)

`api/routes.py` dosyası `benchmarks.sample_ecommerce.services.payment_service.PaymentService`'i (legal: api → services) çağırmasının yan sıra, `benchmarks.sample_ecommerce.repositories.user_repo.UserRepository`'yu doğrudan içe aktarır ve örneğini oluşturur. API katmanı, services katmanını atlayıp repositories'a doğrudan erişemez.

### İhlal 3 — İki servis arasında döngüsel import (circular dependency)

**Dosya 1:** `services/payment_service.py`
**Satır:** `7`
**İçerik:** `from benchmarks.sample_ecommerce.services.order_service import OrderService`

**Dosya 2:** `services/order_service.py`
**Satır:** `7`
**İçerik:** `from benchmarks.sample_ecommerce.services.payment_service import PaymentService`

**İhlal edilen kural:** `no-circular-dependencies` (`cycle_detection`, `enabled: true`, `severity: high`)

`payment_service.py`, `OrderService`'ı `order_service`'dan içe aktarırken, `order_service.py` da geri `PaymentService`'i `payment_service`'den içe aktarır. Bu iki servis arasındaki döngüsel import, aynı katman içi (services → services) bir circular dependency'ye yol açar ve `no-circular-dependencies` kuralı tarafından tespit edilmelidir.

## Doğrulama

Tüm Python dosyalarının geçerli sözdizimine sahip olması aşağıdaki komutla doğrulanmıştır:

```bash
python -m py_compile benchmarks/sample_ecommerce/**/*.py
```

Sonuç: **Tüm 11 Python dosyası SYNTAX OK.**

`architecture.yaml` dosyası, `backend/app/rules/loader.py` aracılığıyla `app.rules.schema.ArchitectureConfig` modeline karşılanmak üzere doğrulanmıştır:

```bash
cd backend && python -c "from app.rules import load_architecture_config; from pathlib import Path; load_architecture_config(Path('../benchmarks/sample_ecommerce/architecture.yaml')); print('YAML VALID')"
```

Sonuç: **YAML VALID** — tüm katmanlar, kurallar ve cycle kuralı şemaya uygun kabul edilmiştir.