from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from .extensions import db

class Store(db.Model):
    __tablename__ = "stores"

    id = db.Column(db.Integer, primary_key=True)
    business_name = db.Column(db.String(140), nullable=False)
    business_type = db.Column(db.String(60), nullable=False)
    tax_id = db.Column(db.String(20))
    address = db.Column(db.String(220))
    phone = db.Column(db.String(30))
    email = db.Column(db.String(120))
    status = db.Column(db.String(15), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    users = db.relationship("User", backref="store", lazy=True)
    customers = db.relationship("Customer", backref="store", lazy=True)
    products = db.relationship("Product", backref="store", lazy=True)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey("stores.id"), nullable=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="store_admin")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Customer(db.Model):
    __tablename__ = "customers"
    __table_args__ = (
        db.UniqueConstraint("store_id", "document_number", name="uq_customer_store_document"),
    )

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey("stores.id"), nullable=False)
    document_type = db.Column(db.String(10), nullable=False, default="DNI")
    document_number = db.Column(db.String(20), nullable=False)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(30))
    email = db.Column(db.String(120))
    address = db.Column(db.String(220))
    status = db.Column(db.String(15), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    credit_agreement = db.relationship("CreditAgreement", backref="customer", uselist=False)


class CreditAgreement(db.Model):
    __tablename__ = "credit_agreements"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False, unique=True)
    currency = db.Column(db.String(3), nullable=False, default="PEN")
    interest_type = db.Column(db.String(12), nullable=False)  # nominal / effective
    compensatory_rate = db.Column(db.Numeric(18, 10), nullable=False)
    compensatory_period = db.Column(db.String(12), nullable=False)  # annual / monthly / daily
    late_interest_type = db.Column(db.String(12), nullable=False)
    late_rate = db.Column(db.Numeric(18, 10), nullable=False)
    late_period = db.Column(db.String(12), nullable=False)
    credit_limit = db.Column(db.Numeric(14, 2), nullable=False)
    max_installment_months = db.Column(db.Integer, nullable=False, default=1)
    cutoff_day = db.Column(db.Integer, nullable=False)
    payment_day = db.Column(db.Integer, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey("stores.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    brand = db.Column(db.String(80))
    description = db.Column(db.Text)
    supplier = db.Column(db.String(120))
    unit = db.Column(db.String(30), nullable=False, default="unidad")
    image_url = db.Column(db.String(500))
    cash_price = db.Column(db.Numeric(14, 2), nullable=False)
    credit_price = db.Column(db.Numeric(14, 2), nullable=False)
    status = db.Column(db.String(15), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class Purchase(db.Model):
    __tablename__ = "purchases"

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey("stores.id"), nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False)
    purchase_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    credit_mode = db.Column(db.String(15), nullable=False)  # month_end / installments
    currency = db.Column(db.String(3), nullable=False, default="PEN")
    principal_amount = db.Column(db.Numeric(14, 2), nullable=False)
    financed_amount = db.Column(db.Numeric(14, 2), nullable=False)
    installment_count = db.Column(db.Integer, nullable=False, default=1)
    first_due_date = db.Column(db.Date)
    status = db.Column(db.String(20), nullable=False, default="pending")
    notes = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    items = db.relationship("PurchaseItem", backref="purchase", cascade="all, delete-orphan")
    installments = db.relationship("Installment", backref="purchase", cascade="all, delete-orphan")


class PurchaseItem(db.Model):
    __tablename__ = "purchase_items"

    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=True)
    description = db.Column(db.String(180), nullable=False)
    quantity = db.Column(db.Numeric(12, 3), nullable=False)
    unit_price = db.Column(db.Numeric(14, 2), nullable=False)
    line_total = db.Column(db.Numeric(14, 2), nullable=False)


class Installment(db.Model):
    __tablename__ = "installments"

    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id"), nullable=False)
    installment_number = db.Column(db.Integer, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    principal_amount = db.Column(db.Numeric(14, 2), nullable=False)
    compensatory_interest = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    late_interest = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    total_due = db.Column(db.Numeric(14, 2), nullable=False)
    status = db.Column(db.String(15), nullable=False, default="pending")
    paid_at = db.Column(db.DateTime)

    __table_args__ = (
        db.UniqueConstraint("purchase_id", "installment_number", name="uq_purchase_installment"),
    )


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id"), nullable=False)
    installment_id = db.Column(db.Integer, db.ForeignKey("installments.id"), nullable=True)
    payment_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="PEN")
    reference = db.Column(db.String(80))
    received_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)


class LedgerEntry(db.Model):
    __tablename__ = "ledger_entries"

    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey("stores.id"), nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id"), nullable=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id"), nullable=True)
    entry_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    entry_type = db.Column(db.String(30), nullable=False)
    description = db.Column(db.String(220), nullable=False)
    debit = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    credit = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    currency = db.Column(db.String(3), nullable=False, default="PEN")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    store_id = db.Column(db.Integer, db.ForeignKey("stores.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False)
    entity = db.Column(db.String(80), nullable=False)
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
