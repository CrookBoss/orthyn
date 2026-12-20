# Sample E-Commerce — Controlled Demo & Benchmark

This project is a basic benchmark/demo scenario for Orthyn's architecture rule engine (validated via `architecture.yaml` against `backend/app/rules/schema.py`). Its purpose is to show how layered architectural boundaries and intentional architectural violations are defined, validated, and reported.

## Project Structure

```
benchmarks/sample_ecommerce/
├── architecture.yaml          # Architecture rules (validated against rules/schema.py schema)
├── README.md                  # This file
├── frontend/
│   ├── __init__.py
│   └── checkout.py            # UI / checkout interface
├── api/
│   ├── __init__.py
│   └── routes.py              # HTTP route definitions
├── services/
│   ├── __init__.py
│   ├── payment_service.py     # Payment processing service
│   └── order_service.py       # Order management service
├── repositories/
│   ├── __init__.py
│   └── user_repo.py           # User data access layer
└── models/
    ├── __init__.py
    └── db_models.py           # User, Product, Order data models
```

## Normal Layer Flow

The intended unidirectional flow is as follows:

```
frontend -> api -> services -> repositories -> models
```

`architecture.yaml` defines `allow` rules for this flow:

| Rule ID | from | to | Action | Description |
|---------|------|----|--------|-------------|
| `frontend-to-api` | frontend | api | allow | Frontend may only call the API layer. |
| `api-to-services` | api | services | allow | API may only call the services layer. |
| `services-to-repositories` | services | repositories | allow | Services may only call the repositories layer. |
| `repositories-to-models` | repositories | models | allow | Repositories may only access the models layer. |

Additionally, two `deny` rules and one `cycle_detection` rule are defined:

| Rule ID | from | to | Action | Severity | Description |
|---------|------|----|--------|----------|-------------|
| `frontend-no-models` | frontend | models | deny | critical | Frontend must not import database models directly. |
| `api-no-repositories` | api | repositories | deny | critical | API must not bypass services to access repositories directly. |
| `no-circular-dependencies` | — | — | cycle_detection | high | No circular imports between any layers. |

## Intentional Architectural Violations (Placed for Benchmark Purposes)

The following 3 violations are intentionally embedded in the code to demonstrate architectural boundary violations that Orthyn's engine can detect. All Python files have valid syntax (verified with `py_compile`); the violations are at the architectural rule level only.

### Violation 1 — Direct import from frontend to models

**File:** `frontend/checkout.py`
**Line:** `8`
**Content:** `from models.db_models import User  # architectural violation (1)`
**Violated rule:** `frontend-no-models` (frontend → models, `deny`, `critical`)

`frontend/checkout.py` calls `api.routes.CheckoutRoutes` (legal: frontend → api) but also directly imports `models.db_models.User`. The frontend layer must not access the model layer directly; such access should flow through `frontend → api → services → repositories → models`.

### Violation 2 — Direct API-to-repositories bypass

**File:** `api/routes.py`
**Line:** `7`
**Content:** `from repositories.user_repo import UserRepository  # architectural violation (2)`
**Violated rule:** `api-no-repositories` (api → repositories, `deny`, `critical`)

`api/routes.py` calls `services.payment_service.PaymentService` (legal: api → services) but also directly imports and instantiates `repositories.user_repo.UserRepository`. The API layer must not bypass the services layer to access repositories directly.

### Violation 3 — Circular import between two services (circular dependency)

**File 1:** `services/payment_service.py`
**Line:** `7`
**Content:** `from services.order_service import OrderService`

**File 2:** `services/order_service.py`
**Line:** `7`
**Content:** `from services.payment_service import PaymentService`

**Violated rule:** `no-circular-dependencies` (`cycle_detection`, `enabled: true`, `severity: high`)

`payment_service.py` imports `OrderService` from `order_service`, while `order_service.py` imports `PaymentService` from `payment_service`. This circular import between the two services creates an intra-layer (services → services) circular dependency that the `no-circular-dependencies` rule should detect.

## Verification

All Python files have valid syntax, verified with the following command:

```bash
python -m compileall benchmarks/sample_ecommerce
```

The `architecture.yaml` file is validated against the `app.rules.schema.ArchitectureConfig` model via `backend/app/rules/loader.py`:

```bash
cd backend && python -c "from app.rules import load_architecture_config; from pathlib import Path; load_architecture_config(Path('../benchmarks/sample_ecommerce/architecture.yaml')); print('YAML VALID')"
```

Result: **YAML VALID** — all layers, rules, and the cycle rule conform to the schema.