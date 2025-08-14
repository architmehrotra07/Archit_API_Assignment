
# FastAPI Orders & Inventory Microservice

A modular FastAPI app for Products & Orders with a signed payment webhook (HMAC-SHA256). Ready for local dev and Render deployment.

## Features
- Products CRUD (`sku` unique, `price>0`, `stock>=0`)
- Orders CRUD with atomic stock decrement on create
- HMAC-verified `/webhooks/payment` to mark orders as `PAID`
- Clear error JSON and status codes
- OpenAPI docs at `/docs`
- SQLite via SQLModel

## Quick Start (Local)

```bash
python -m venv .venv && source .venv/bin/activate  # (Windows: .venv\Scripts\activate)
pip install -r requirements.txt

# optional: copy env
cp .env.example .env

# run
uvicorn app.main:app --reload
# open http://localhost:8000/docs
```

## Environment variables
- `DATABASE_URL` (default: `sqlite:///./database.db`)
- `WEBHOOK_SECRET` (default: `supersecret`)

Create a `.env` file (optional):
```
WEBHOOK_SECRET=supersecret
DATABASE_URL=sqlite:///./database.db
```

## Render Deployment
1. Create new **Web Service** from your repo.
2. Set **Build Command**: `pip install -r requirements.txt`
3. Set **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. Add environment variable `WEBHOOK_SECRET`.
5. Open the public URL and visit `/docs`.

(You can also use `render.yaml` in this repo for IaC-style setup.)

## Smoke Test (local or Render)
```bash
export BASE_URL=http://localhost:8000   # or your Render URL
python tests/smoke_test.py
```

## Project Layout
```
app/
  main.py
  config.py
  database.py
  models.py
  schemas.py
  crud.py
  utils/
    security.py
  routers/
    products.py
    orders.py
    webhooks.py
tests/
  smoke_test.py
postman/
  Orders_Inventory.postman_collection.json
render.yaml
requirements.txt
.env.example
```

---

### Notes
- This is a simple demo: SQLite + basic transactions; for high concurrency consider PostgreSQL and row-level locking.
- Webhook is idempotent by design: re-processing a paid order is a no-op.
