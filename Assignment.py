#
# This file contains a complete, self-contained FastAPI application.
# It uses SQLModel for a simple database and implements a basic e-commerce API.
#
# To run this code, you need to install the dependencies in your terminal:
# pip install fastapi uvicorn pydantic pydantic-settings sqlmodel requests
#
# Then, you can run the application from your terminal with:
# uvicorn Assignment:app --reload
#
# The `reload` flag is useful for development because it automatically
# restarts the server when you save changes to the file.
#

# --- Imports ---
# These lines bring in all the necessary tools and libraries to build the application.
from fastapi import FastAPI, APIRouter, Depends, Request, Header, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic_settings import BaseSettings
# BaseModel is used to define data structures for API requests and responses.
# Field is now used to specify validation rules, replacing the direct use of `conint` and `confloat`.
from pydantic import BaseModel, Field
# SQLModel is a library that lets you define both Pydantic models and database tables at the same time.
from sqlmodel import SQLModel, Field as SQLField, create_engine, Session, select, Column
# String is a database column type from SQLAlchemy, which SQLModel uses behind the scenes.
from sqlalchemy import String
# Optional and List are for type hints, telling Python that a variable might be `None` or a list of a certain type.
from typing import Optional, List
# datetime is for handling dates and times.
from datetime import datetime
# enum is for creating a set of named constants, like our order statuses.
import enum
# hmac and hashlib are for creating and verifying secure signatures for webhooks.
import hmac, hashlib
# time is for working with timestamps.
import time
# json is for working with JSON data.
import json
# uvicorn is the server that runs our FastAPI application.
import uvicorn
# os is for interacting with the operating system, like reading environment variables.
import os

# --- Settings ---
# This class defines all the configuration settings for the application.
class Settings(BaseSettings):
    # The name of our project.
    PROJECT_NAME: str = "Orders & Inventory API"
    # The version of our API.
    VERSION: str = "0.1.0"
    # The URL for our database. We're using a simple SQLite file named `test.db`.
    DATABASE_URL: str = "sqlite:///./test.db"
    # The secret key for verifying webhook signatures.
    WEBHOOK_SECRET: str = "changeme"
    # The maximum age a webhook signature can be before it's considered too old.
    MAX_WEBHOOK_AGE_SECONDS: int = 300
    # The `Config` class tells BaseSettings to load these values from a `.env` file if it exists.
    class Config:
        env_file = ".env"

# Create an instance of our settings so we can use them throughout the app.
settings = Settings()

# --- Database setup ---
# This line creates the database engine, which manages the connection to our database file.
# `check_same_thread=False` is needed for SQLite when using it with FastAPI.
engine = create_engine(settings.DATABASE_URL, connect_args={"check_same_thread": False})

# This function is used to create all the database tables defined by our SQLModel classes.
def init_db():
    SQLModel.metadata.create_all(engine)

# This is a special function that FastAPI uses to get a database session for each request.
# It makes sure the session is properly closed after the request is finished.
def get_session():
    with Session(engine) as session:
        yield session

# --- Models ---
# This class defines the different possible statuses an order can have.
class OrderStatus(str, enum.Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    SHIPPED = "SHIPPED"
    CANCELED = "CANCELED"

# This class defines the structure of a `Product`.
# `SQLModel` means it will be both a Python object and a database table.
class Product(SQLModel, table=True):
    # `id` is the unique identifier for each product.
    id: Optional[int] = SQLField(default=None, primary_key=True)
    # `sku` (Stock Keeping Unit) is also unique and is indexed for faster searches.
    sku: str = SQLField(sa_column=Column(String, unique=True, index=True))
    # `name` is the product's name.
    name: str
    # `price` is a number for the cost.
    price: float
    # `stock` is a number for the quantity available.
    stock: int

# This class defines the structure of an `Order`.
class Order(SQLModel, table=True):
    # `id` is the unique identifier for each order.
    id: Optional[int] = SQLField(default=None, primary_key=True)
    # `product_id` links this order to a specific product. It's a "foreign key".
    product_id: int = SQLField(foreign_key="product.id")
    # `quantity` is the number of items ordered.
    quantity: int
    # `status` will be one of the `OrderStatus` values we defined.
    status: OrderStatus = SQLField(default=OrderStatus.PENDING)
    # `created_at` records the time the order was placed.
    created_at: datetime = SQLField(default_factory=datetime.utcnow)

# This class records webhook events to prevent them from being processed more than once.
class WebhookEvent(SQLModel, table=True):
    # `id` is the unique identifier for the event.
    id: Optional[int] = SQLField(default=None, primary_key=True)
    # `event_id` is a unique ID from the service sending the webhook.
    event_id: str = SQLField(unique=True, index=True)
    # `created_at` records when we received the event.
    created_at: datetime = SQLField(default_factory=datetime.utcnow)

# --- Schemas ---
# These are the data structures used for the API requests and responses. They
# are separate from the database models to allow more flexibility.
# This schema is for creating a new product.
class ProductCreate(BaseModel):
    sku: str
    name: str
    # The Pylance error is fixed by using `Field` to define validation rules.
    price: float = Field(..., gt=0)  # Ensures the price is a float and greater than 0.
    stock: int = Field(..., ge=0)   # Ensures the stock is an integer and greater than or equal to 0.

# This schema is for reading a product's data from the API.
class ProductRead(BaseModel):
    id: int
    sku: str
    name: str
    price: float
    stock: int
    class Config:
        # Pydantic v2 replaces `orm_mode` with `from_attributes`.
        # This allows SQLModel objects to be used with this Pydantic schema.
        from_attributes = True

# This schema is for updating a product. The fields are `Optional` because you might only want to update one.
class ProductUpdate(BaseModel):
    sku: Optional[str] = None
    name: Optional[str] = None
    # Using Field for validation.
    price: Optional[float] = Field(None, gt=0)
    stock: Optional[int] = Field(None, ge=0)

# This schema is for creating a new order.
class OrderCreate(BaseModel):
    product_id: int
    # The Pylance error is fixed by using `Field` to define validation rules.
    quantity: int = Field(..., gt=0) # Ensures the quantity is an integer and greater than 0.

# This schema is for reading an order's data.
class OrderRead(BaseModel):
    id: int
    product_id: int
    quantity: int
    status: OrderStatus
    created_at: datetime
    class Config:
        # Pydantic v2 replaces `orm_mode` with `from_attributes`.
        from_attributes = True

# This schema is for updating an order's status or quantity.
class OrderUpdate(BaseModel):
    # Using Field for validation.
    quantity: Optional[int] = Field(None, gt=0)
    status: Optional[OrderStatus] = None

# This schema is for the data we expect to receive in a webhook payload.
class WebhookPayload(BaseModel):
    event: str
    order_id: int
    # This line defines an optional field named `metadata`, which must be a dictionary.
    # The `Optional` type hint is crucial for Pydantic to understand this field can be `None`.
    metadata: Optional[dict] = None

# --- CRUD operations ---
# These functions handle the core logic for creating, reading, updating, and deleting data.
# This function creates a new product in the database.
def create_product(session: Session, data: ProductCreate) -> Product:
    # Check if a product with the same SKU already exists. If so, raise an error.
    if session.exec(select(Product).where(Product.sku == data.sku)).first():
        raise HTTPException(status_code=409, detail="SKU already exists")
    # Create a new `Product` object from the input data.
    product = Product(**data.dict())
    # Add the product to the session, which stages it for saving.
    session.add(product)
    # Commit the session to save the product in the database.
    session.commit()
    # Refresh the object to get its new `id` from the database.
    session.refresh(product)
    # Return the newly created product.
    return product

# This function retrieves a list of products.
def list_products(session: Session, offset=0, limit=100) -> List[Product]:
    return session.exec(select(Product).offset(offset).limit(limit)).all()

# This function gets a single product by its `id`.
def get_product(session: Session, pid: int):
    return session.get(Product, pid)

def update_product(session: Session, pid: int, data: ProductUpdate) -> Product:
    # Find the product by its `id`. If not found, raise an error.
    product = get_product(session, pid)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    # Loop through the updated data and set the new values on the product object.
    for k, v in data.dict(exclude_unset=True).items():
        setattr(product, k, v)
    # Add, commit, and refresh the product to save the changes.
    session.add(product)
    session.commit()
    session.refresh(product)
    return product

def delete_product(session: Session, pid: int):
    # Find the product. If not found, raise an error.
    product = get_product(session, pid)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    # Delete the product from the session and commit the change.
    session.delete(product)
    session.commit()

# This function creates a new order.
def create_order(session: Session, data: OrderCreate) -> Order:
    # Get the product associated with the order.
    product = get_product(session, data.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    # Check if there is enough stock. If not, raise an error.
    if product.stock < data.quantity:
        raise HTTPException(status_code=409, detail="Insufficient stock")
    # Reduce the product's stock.
    product.stock -= data.quantity
    # Create a new `Order` object.
    order = Order(product_id=data.product_id, quantity=data.quantity)
    # Add both the updated product and the new order to the session.
    session.add(order)
    session.add(product)
    # Commit to save both changes atomically.
    session.commit()
    session.refresh(order)
    return order

def get_order(session: Session, oid: int):
    return session.get(Order, oid)

def mark_order_paid(session: Session, oid: int) -> Order:
    # Find the order. If not found, raise an error.
    order = get_order(session, oid)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    # Change the status to "PAID".
    order.status = OrderStatus.PAID
    # Save the change to the database.
    session.add(order)
    session.commit()
    session.refresh(order)
    return order

def save_webhook_event(session: Session, event_id: str):
    # Check if this event ID has already been processed. If so, raise an error.
    if session.exec(select(WebhookEvent).where(WebhookEvent.event_id == event_id)).first():
        raise HTTPException(status_code=409, detail="Event already processed")
    # Save the event ID in the database.
    session.add(WebhookEvent(event_id=event_id))
    session.commit()

# --- Security helpers ---
# This function calculates the HMAC signature for a webhook payload.
def compute_signature(secret: str, timestamp: str, body: bytes) -> str:
    # Combine the timestamp and the body of the message.
    msg = timestamp.encode() + b"." + body
    # Use HMAC-SHA256 with the secret key to create a signature.
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()

# This function verifies the signature of an incoming webhook.
def verify_signature(sig: str, timestamp: str, body: bytes):
    # Check if the signature or timestamp are missing.
    if not sig or not timestamp:
        raise HTTPException(status_code=401, detail="Missing signature")
    # Make sure the timestamp is a valid number.
    try:
        ts_int = int(timestamp)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid timestamp")
    # Check if the signature is too old to prevent replay attacks.
    if abs(int(time.time()) - ts_int) > settings.MAX_WEBHOOK_AGE_SECONDS:
        raise HTTPException(status_code=401, detail="Signature too old")
    # Calculate the expected signature and compare it to the one we received.
    expected = compute_signature(settings.WEBHOOK_SECRET, timestamp, body)
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=401, detail="Invalid signature")

# --- Routers ---
# Routers help organize the API endpoints into logical groups.
products_router = APIRouter(prefix="/products", tags=["products"])
orders_router = APIRouter(prefix="/orders", tags=["orders"])
webhooks_router = APIRouter(prefix="/webhooks", tags=["webhooks"])

@products_router.post("", response_model=ProductRead, status_code=201)
def create_product_ep(payload: ProductCreate, session: Session = Depends(get_session)):
    return create_product(session, payload)

@products_router.get("", response_model=List[ProductRead])
def list_products_ep(session: Session = Depends(get_session)):
    return list_products(session)

@orders_router.post("", response_model=OrderRead, status_code=201)
def create_order_ep(payload: OrderCreate, session: Session = Depends(get_session)):
    return create_order(session, payload)

@webhooks_router.post("/payment")
async def payment_webhook(request: Request,
                          x_signature: str = Header(None, alias="X-Signature"),
                          x_timestamp: str = Header(None, alias="X-Signature-Timestamp"),
                          x_event_id: str = Header(None, alias="X-Event-Id"),
                          session: Session = Depends(get_session)):
    body = await request.body()
    verify_signature(x_signature, x_timestamp, body)
    if not x_event_id:
        raise HTTPException(status_code=400, detail="Missing X-Event-Id")
    save_webhook_event(session, x_event_id)
    payload = WebhookPayload.parse_raw(body)
    if payload.event == "payment.succeeded":
        mark_order_paid(session, payload.order_id)
        return {"status": "ok", "detail": f"Order {payload.order_id} marked PAID"}
    return {"status": "ignored"}

# --- App factory ---
# This creates the main FastAPI application instance.
app = FastAPI(title=settings.PROJECT_NAME, version=settings.VERSION)

# This is a new, modern way to handle startup and shutdown events in FastAPI,
# replacing the deprecated `on_event`.
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # This code runs on startup.
    print("Initializing database...")
    init_db()
    yield
    # This code would run on shutdown (we don't need anything here for this app).
    print("Shutting down...")

# This line now uses the lifespan function.
app = FastAPI(title=settings.PROJECT_NAME, version=settings.VERSION, lifespan=lifespan)

# These lines add our routers to the main application.
app.include_router(products_router)
app.include_router(orders_router)
app.include_router(webhooks_router)

# --- Run the server ---
# This part of the code only runs when you execute the file directly.
if __name__ == "__main__":
    # This line starts the Uvicorn server, which hosts our API.
    # The `reload=True` part is a helpful addition for development; it makes the server
    # automatically restart whenever you save changes to the code.
    uvicorn.run("Assignment:app", host="127.0.0.1", port=8000, reload=True)
