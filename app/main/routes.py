from datetime import datetime, date
import calendar

import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from flask import (
    render_template, session, redirect, url_for, request, flash, send_file
)

from . import main_bp
from ..extensions import db
from ..models import (
    Store, AuditLog, Customer, CreditAgreement, Purchase, Product,
    PurchaseItem, Installment, Payment
)

from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

def login_required():
    
    return "user_id" in session
    
def add_months(original_date, months):
    month_index = original_date.month - 1 + months
    year = original_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(original_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def get_monthly_rate(rate, interest_type, period):
    rate = Decimal(str(rate)) / Decimal("100")

    if rate < 0:
        raise ValueError("La tasa no puede ser negativa.")

    if interest_type == "effective":
        if period == "annual":
            return (Decimal("1") + rate) ** (
                Decimal("1") / Decimal("12")
            ) - Decimal("1")
        elif period == "monthly":
            return rate
        elif period == "daily":
            return (Decimal("1") + rate) ** Decimal("30") - Decimal("1")

    elif interest_type == "nominal":
        if period == "annual":
            return rate / Decimal("12")
        elif period == "monthly":
            return rate
        elif period == "daily":
            return rate * Decimal("30")

    raise ValueError("Configuración de tasa no válida.")


def calculate_installments(principal, monthly_rate, count):
    principal = Decimal(str(principal))
    monthly_rate = Decimal(str(monthly_rate))
    count = int(count)

    if monthly_rate == 0:
        payment = principal / count
    else:
        factor = (Decimal("1") + monthly_rate) ** count
        payment = principal * monthly_rate * factor / (factor - 1)

    payment = payment.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

    remaining = principal
    result = []

    for number in range(1, count + 1):
        interest = (remaining * monthly_rate).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        if number == count:
            capital = remaining
            installment_total = capital + interest
        else:
            installment_total = payment
            capital = installment_total - interest

        remaining -= capital

        result.append({
            "number": number,
            "principal": capital,
            "interest": interest,
            "total": installment_total
        })

    return result

    
    return "user_id" in session


@main_bp.route("/dashboard")
def dashboard():
    if not login_required():
        return redirect(url_for("auth.login"))
    store_count = Store.query.filter_by(status="active").count()
    customer_count = Customer.query.filter_by(status="active").count()
    return render_template("dashboard.html", store_count=store_count, customer_count=customer_count)


@main_bp.route("/stores")
def stores():
    if not login_required():
        return redirect(url_for("auth.login"))
    # En esta primera versión, el superadministrador puede consultar todas las tiendas.
    # Los usuarios de tienda solo verán su propio establecimiento.
    if session.get("role") == "superadmin":
        store_list = Store.query.order_by(Store.created_at.desc()).all()
    else:
        store_list = Store.query.filter_by(id=session.get("store_id")).all()
    return render_template("stores.html", stores=store_list)


@main_bp.route("/stores/<int:store_id>")
def store_detail(store_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    store = db.get_or_404(Store, store_id)
    if session.get("role") != "superadmin" and store.id != session.get("store_id"):
        flash("No tienes permiso para consultar esta tienda.", "error")
        return redirect(url_for("main.stores"))
    customer_count = Customer.query.filter_by(store_id=store.id).count()
    customers = Customer.query.filter_by(store_id=store.id).order_by(Customer.created_at.desc()).all()
    logs = AuditLog.query.filter_by(store_id=store.id).order_by(AuditLog.created_at.desc()).limit(20).all()
    return render_template("store_detail.html", store=store, customer_count=customer_count, customers=customers, logs=logs)


@main_bp.route("/stores/new", methods=["GET", "POST"])
def store_new():
    if not login_required():
        return redirect(url_for("auth.login"))
    if session.get("role") != "superadmin":
        flash("Solo el administrador del sistema puede registrar tiendas.", "error")
        return redirect(url_for("main.stores"))

    if request.method == "POST":
        business_name = request.form.get("business_name", "").strip()
        business_type = request.form.get("business_type", "").strip()
        if not business_name or not business_type:
            flash("Completa el nombre y el tipo de negocio.", "error")
            return render_template("store_form.html", store=None)

        store = Store(
            business_name=business_name,
            business_type=business_type,
            tax_id=request.form.get("tax_id", "").strip() or None,
            address=request.form.get("address", "").strip() or None,
            phone=request.form.get("phone", "").strip() or None,
            email=request.form.get("email", "").strip() or None,
            status="active",
        )
        db.session.add(store)
        db.session.flush()
        db.session.add(AuditLog(
            user_id=session["user_id"],
            store_id=store.id,
            action="CREATE",
            entity="Store",
            entity_id=store.id,
            details=f"Se registró la tienda: {store.business_name}",
            ip_address=request.remote_addr,
        ))
        db.session.commit()
        flash("Tienda registrada correctamente.", "success")
        return redirect(url_for("main.stores"))

    return render_template("store_form.html", store=None)


@main_bp.route("/stores/<int:store_id>/edit", methods=["GET", "POST"])
def store_edit(store_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    if session.get("role") != "superadmin":
        flash("No tienes permiso para editar tiendas.", "error")
        return redirect(url_for("main.stores"))

    store = db.get_or_404(Store, store_id)
    if request.method == "POST":
        business_name = request.form.get("business_name", "").strip()
        business_type = request.form.get("business_type", "").strip()
        if not business_name or not business_type:
            flash("Completa el nombre y el tipo de negocio.", "error")
            return render_template("store_form.html", store=store)

        store.business_name = business_name
        store.business_type = business_type
        store.tax_id = request.form.get("tax_id", "").strip() or None
        store.address = request.form.get("address", "").strip() or None
        store.phone = request.form.get("phone", "").strip() or None
        store.email = request.form.get("email", "").strip() or None
        db.session.add(AuditLog(
            user_id=session["user_id"], store_id=store.id,
            action="UPDATE", entity="Store", entity_id=store.id,
            details=f"Se actualizaron los datos de la tienda: {store.business_name}",
            ip_address=request.remote_addr,
        ))
        db.session.commit()
        flash("Tienda actualizada correctamente.", "success")
        return redirect(url_for("main.stores"))

    return render_template("store_form.html", store=store)


@main_bp.route("/stores/<int:store_id>/deactivate", methods=["POST"])
def store_deactivate(store_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    if session.get("role") != "superadmin":
        flash("No tienes permiso para dar de baja tiendas.", "error")
        return redirect(url_for("main.stores"))

    store = db.get_or_404(Store, store_id)
    store.status = "inactive"
    db.session.add(AuditLog(
        user_id=session["user_id"], store_id=store.id,
        action="DEACTIVATE", entity="Store", entity_id=store.id,
        details=f"Se dio de baja a la tienda: {store.business_name}",
        ip_address=request.remote_addr,
    ))
    db.session.commit()
    flash("La tienda fue dada de baja. Sus registros históricos se conservaron.", "success")
    return redirect(url_for("main.stores"))


@main_bp.route("/customers")
def customers():
    if not login_required():
        return redirect(url_for("auth.login"))
    if session.get("role") == "superadmin":
        customer_list = Customer.query.order_by(Customer.created_at.desc()).all()
        store_list = Store.query.order_by(Store.business_name).all()
    else:
        customer_list = Customer.query.filter_by(store_id=session.get("store_id")).order_by(Customer.created_at.desc()).all()
        store_list = Store.query.filter_by(id=session.get("store_id")).all()
    return render_template("customers.html", customers=customer_list, stores=store_list)


@main_bp.route("/customers/new", methods=["GET", "POST"])
def customer_new():
    if not login_required():
        return redirect(url_for("auth.login"))
    if session.get("role") == "superadmin":
        store_list = Store.query.filter_by(status="active").order_by(Store.business_name).all()
    else:
        store_list = Store.query.filter_by(id=session.get("store_id"), status="active").all()

    if request.method == "POST":
        from decimal import Decimal, InvalidOperation
        try:
            store_id = int(request.form.get("store_id")) if session.get("role") == "superadmin" else int(session.get("store_id"))
            store = Store.query.filter_by(id=store_id, status="active").first()
            if not store:
                raise ValueError("Selecciona una tienda activa.")
            document_type = request.form.get("document_type", "DNI").strip()
            document_number = request.form.get("document_number", "").strip()
            first_name = request.form.get("first_name", "").strip()
            last_name = request.form.get("last_name", "").strip()
            if not all([document_number, first_name, last_name]):
                raise ValueError("Completa tipo y número de documento, nombres y apellidos.")
            if Customer.query.filter_by(store_id=store_id, document_number=document_number).first():
                raise ValueError("Ya existe un cliente con ese documento en esta tienda.")
            credit_limit = Decimal(request.form.get("credit_limit", "0"))
            compensatory_rate = Decimal(request.form.get("compensatory_rate", "0"))
            late_rate = Decimal(request.form.get("late_rate", "0"))
            max_months = int(request.form.get("max_installment_months", "1"))
            cutoff_day = int(request.form.get("cutoff_day", "1"))
            payment_day = int(request.form.get("payment_day", "1"))
            if credit_limit <= 0 or compensatory_rate < 0 or late_rate < 0:
                raise ValueError("El límite debe ser mayor que cero y las tasas no pueden ser negativas.")
            if not 1 <= max_months <= 36 or not 1 <= cutoff_day <= 30 or not 1 <= payment_day <= 30:
                raise ValueError("Meses debe estar entre 1 y 36; los días de corte y pago entre 1 y 30.")
        except (ValueError, InvalidOperation, TypeError) as exc:
            flash(str(exc) or "Revisa los datos ingresados.", "error")
            return render_template("customer_form.html", stores=store_list, form=request.form)

        customer = Customer(
            store_id=store_id, document_type=document_type, document_number=document_number,
            first_name=first_name, last_name=last_name,
            phone=request.form.get("phone", "").strip() or None,
            email=request.form.get("email", "").strip() or None,
            address=request.form.get("address", "").strip() or None,
            status="active",
        )
        db.session.add(customer)
        db.session.flush()
        agreement = CreditAgreement(
            customer_id=customer.id,
            currency=request.form.get("currency", "PEN"),
            interest_type=request.form.get("interest_type", "effective"),
            compensatory_rate=compensatory_rate,
            compensatory_period=request.form.get("compensatory_period", "annual"),
            late_interest_type=request.form.get("late_interest_type", "effective"),
            late_rate=late_rate,
            late_period=request.form.get("late_period", "annual"),
            credit_limit=credit_limit,
            max_installment_months=max_months,
            cutoff_day=cutoff_day,
            payment_day=payment_day,
            is_active=True,
        )
        db.session.add(agreement)
        db.session.add(AuditLog(
            user_id=session["user_id"], store_id=store_id, action="CREATE",
            entity="Customer", entity_id=customer.id,
            details=f"Se registró al cliente {first_name} {last_name} y sus condiciones de crédito.",
            ip_address=request.remote_addr,
        ))
        db.session.commit()
        flash("Cliente y condiciones de crédito registrados correctamente.", "success")
        return redirect(url_for("main.customers"))

    return render_template("customer_form.html", stores=store_list, form={})


@main_bp.route("/customers/<int:customer_id>")
def customer_detail(customer_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    customer = db.get_or_404(Customer, customer_id)
    if session.get("role") != "superadmin" and customer.store_id != session.get("store_id"):
        flash("No tienes permiso para consultar este cliente.", "error")
        return redirect(url_for("main.customers"))
    purchases = Purchase.query.filter_by(customer_id=customer.id).order_by(Purchase.purchase_date.desc()).all()
    logs = AuditLog.query.filter_by(entity="Customer", entity_id=customer.id).order_by(AuditLog.created_at.desc()).limit(20).all()
    return render_template("customer_detail.html", customer=customer, purchases=purchases, logs=logs)


@main_bp.route("/customers/<int:customer_id>/edit", methods=["GET", "POST"])
def customer_edit(customer_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    customer = db.get_or_404(Customer, customer_id)
    if session.get("role") != "superadmin" and customer.store_id != session.get("store_id"):
        flash("No tienes permiso para editar este cliente.", "error")
        return redirect(url_for("main.customers"))
    agreement = customer.credit_agreement
    if request.method == "POST":
        from decimal import Decimal, InvalidOperation
        try:
            document_number = request.form.get("document_number", "").strip()
            first_name = request.form.get("first_name", "").strip()
            last_name = request.form.get("last_name", "").strip()
            if not all([document_number, first_name, last_name]):
                raise ValueError("Completa documento, nombres y apellidos.")
            duplicate = Customer.query.filter(Customer.store_id == customer.store_id, Customer.document_number == document_number, Customer.id != customer.id).first()
            if duplicate:
                raise ValueError("Ya existe otro cliente con ese documento en esta tienda.")
            credit_limit = Decimal(request.form.get("credit_limit", "0"))
            compensatory_rate = Decimal(request.form.get("compensatory_rate", "0"))
            late_rate = Decimal(request.form.get("late_rate", "0"))
            max_months = int(request.form.get("max_installment_months", "1"))
            cutoff_day = int(request.form.get("cutoff_day", "1"))
            payment_day = int(request.form.get("payment_day", "1"))
            if credit_limit <= 0 or compensatory_rate < 0 or late_rate < 0:
                raise ValueError("El límite debe ser mayor que cero y las tasas no pueden ser negativas.")
            if not 1 <= max_months <= 36 or not 1 <= cutoff_day <= 30 or not 1 <= payment_day <= 30:
                raise ValueError("Meses debe estar entre 1 y 36; los días de corte y pago entre 1 y 30.")
        except (ValueError, InvalidOperation, TypeError) as exc:
            flash(str(exc) or "Revisa los datos ingresados.", "error")
            form_data = request.form
            stores = [customer.store]
            return render_template("customer_form.html", stores=stores, form=form_data, customer=customer)

        customer.document_type = request.form.get("document_type", "DNI").strip()
        customer.document_number = document_number
        customer.first_name = first_name
        customer.last_name = last_name
        customer.phone = request.form.get("phone", "").strip() or None
        customer.email = request.form.get("email", "").strip() or None
        customer.address = request.form.get("address", "").strip() or None
        if agreement:
            agreement.currency = request.form.get("currency", "PEN")
            agreement.interest_type = request.form.get("interest_type", "effective")
            agreement.compensatory_rate = compensatory_rate
            agreement.compensatory_period = request.form.get("compensatory_period", "annual")
            agreement.late_interest_type = request.form.get("late_interest_type", "effective")
            agreement.late_rate = late_rate
            agreement.late_period = request.form.get("late_period", "annual")
            agreement.credit_limit = credit_limit
            agreement.max_installment_months = max_months
            agreement.cutoff_day = cutoff_day
            agreement.payment_day = payment_day
        db.session.add(AuditLog(user_id=session["user_id"], store_id=customer.store_id,
            action="UPDATE", entity="Customer", entity_id=customer.id,
            details=f"Se actualizaron los datos y condiciones de crédito de {customer.first_name} {customer.last_name}.",
            ip_address=request.remote_addr))
        db.session.commit()
        flash("Cliente actualizado correctamente.", "success")
        return redirect(url_for("main.customer_detail", customer_id=customer.id))

    form_data = {
        "store_id": str(customer.store_id),
        "document_type": customer.document_type, "document_number": customer.document_number,
        "first_name": customer.first_name, "last_name": customer.last_name,
        "phone": customer.phone or "", "email": customer.email or "", "address": customer.address or "",
        "currency": agreement.currency if agreement else "PEN",
        "credit_limit": str(agreement.credit_limit) if agreement else "",
        "interest_type": agreement.interest_type if agreement else "effective",
        "compensatory_rate": str(agreement.compensatory_rate) if agreement else "",
        "compensatory_period": agreement.compensatory_period if agreement else "annual",
        "late_interest_type": agreement.late_interest_type if agreement else "effective",
        "late_rate": str(agreement.late_rate) if agreement else "",
        "late_period": agreement.late_period if agreement else "annual",
        "max_installment_months": str(agreement.max_installment_months) if agreement else "1",
        "cutoff_day": str(agreement.cutoff_day) if agreement else "20",
        "payment_day": str(agreement.payment_day) if agreement else "26",
    }
    return render_template("customer_form.html", stores=[customer.store], form=form_data, customer=customer)


@main_bp.route("/customers/<int:customer_id>/deactivate", methods=["POST"])
def customer_deactivate(customer_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    customer = db.get_or_404(Customer, customer_id)
    if session.get("role") != "superadmin" and customer.store_id != session.get("store_id"):
        flash("No tienes permiso para modificar este cliente.", "error")
        return redirect(url_for("main.customers"))
    customer.status = "inactive"
    if customer.credit_agreement:
        customer.credit_agreement.is_active = False
    db.session.add(AuditLog(
        user_id=session["user_id"], store_id=customer.store_id, action="DEACTIVATE",
        entity="Customer", entity_id=customer.id,
        details=f"Se dio de baja al cliente {customer.first_name} {customer.last_name}.",
        ip_address=request.remote_addr,
    ))
    db.session.commit()
    flash("Cliente dado de baja. Su historial se conserva.", "success")
    return redirect(url_for("main.customers"))


# ------------------------- PRODUCTOS -------------------------

@main_bp.route("/products")
def products():
    if not login_required():
        return redirect(url_for("auth.login"))
    if session.get("role") == "superadmin":
        product_list = Product.query.order_by(Product.created_at.desc()).all()
    else:
        product_list = Product.query.filter_by(
            store_id=session.get("store_id")
        ).order_by(Product.created_at.desc()).all()
    return render_template("products.html", products=product_list)


@main_bp.route("/products/new", methods=["GET", "POST"])
def product_new():
    if not login_required():
        return redirect(url_for("auth.login"))

    if session.get("role") == "superadmin":
        store_list = Store.query.filter_by(status="active").order_by(Store.business_name).all()
    else:
        store_list = Store.query.filter_by(
            id=session.get("store_id"), status="active"
        ).all()

    if request.method == "POST":
        from decimal import Decimal, InvalidOperation
        try:
            store_id = (
                int(request.form.get("store_id"))
                if session.get("role") == "superadmin"
                else int(session.get("store_id"))
            )
            store = Store.query.filter_by(id=store_id, status="active").first()
            if not store:
                raise ValueError("Selecciona una tienda activa.")

            name = request.form.get("name", "").strip()
            if not name:
                raise ValueError("El nombre del producto es obligatorio.")

            cash_price = Decimal(request.form.get("cash_price", "0"))
            credit_price = Decimal(request.form.get("credit_price", "0"))
            if cash_price < 0 or credit_price < 0:
                raise ValueError("Los precios no pueden ser negativos.")

        except (ValueError, InvalidOperation, TypeError) as exc:
            flash(str(exc) or "Revisa los datos ingresados.", "error")
            return render_template(
                "product_form.html", product=None, stores=store_list, form=request.form
            )

        product = Product(
            store_id=store_id,
            name=name,
            brand=request.form.get("brand", "").strip() or None,
            description=request.form.get("description", "").strip() or None,
            supplier=request.form.get("supplier", "").strip() or None,
            unit=request.form.get("unit", "unidad").strip() or "unidad",
            image_url=request.form.get("image_url", "").strip() or None,
            cash_price=cash_price,
            credit_price=credit_price,
            status="active",
        )
        db.session.add(product)
        db.session.flush()
        db.session.add(AuditLog(
            user_id=session["user_id"],
            store_id=store_id,
            action="CREATE",
            entity="Product",
            entity_id=product.id,
            details=f"Se registró el producto: {product.name}.",
            ip_address=request.remote_addr,
        ))
        db.session.commit()
        flash("Producto registrado correctamente.", "success")
        return redirect(url_for("main.products"))

    return render_template("product_form.html", product=None, stores=store_list, form={})


@main_bp.route("/products/<int:product_id>")
def product_detail(product_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    product = db.get_or_404(Product, product_id)
    if session.get("role") != "superadmin" and product.store_id != session.get("store_id"):
        flash("No tienes permiso para consultar este producto.", "error")
        return redirect(url_for("main.products"))
    logs = AuditLog.query.filter_by(
        entity="Product", entity_id=product.id
    ).order_by(AuditLog.created_at.desc()).limit(20).all()
    return render_template("product_detail.html", product=product, logs=logs)


@main_bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
def product_edit(product_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    product = db.get_or_404(Product, product_id)
    if session.get("role") != "superadmin" and product.store_id != session.get("store_id"):
        flash("No tienes permiso para editar este producto.", "error")
        return redirect(url_for("main.products"))

    if request.method == "POST":
        from decimal import Decimal, InvalidOperation
        try:
            name = request.form.get("name", "").strip()
            if not name:
                raise ValueError("El nombre del producto es obligatorio.")
            cash_price = Decimal(request.form.get("cash_price", "0"))
            credit_price = Decimal(request.form.get("credit_price", "0"))
            if cash_price < 0 or credit_price < 0:
                raise ValueError("Los precios no pueden ser negativos.")
        except (ValueError, InvalidOperation, TypeError) as exc:
            flash(str(exc) or "Revisa los datos ingresados.", "error")
            return render_template(
                "product_form.html", product=product, stores=[product.store], form=request.form
            )

        product.name = name
        product.brand = request.form.get("brand", "").strip() or None
        product.description = request.form.get("description", "").strip() or None
        product.supplier = request.form.get("supplier", "").strip() or None
        product.unit = request.form.get("unit", "unidad").strip() or "unidad"
        product.image_url = request.form.get("image_url", "").strip() or None
        product.cash_price = cash_price
        product.credit_price = credit_price

        db.session.add(AuditLog(
            user_id=session["user_id"],
            store_id=product.store_id,
            action="UPDATE",
            entity="Product",
            entity_id=product.id,
            details=f"Se actualizaron los datos del producto: {product.name}.",
            ip_address=request.remote_addr,
        ))
        db.session.commit()
        flash("Producto actualizado correctamente.", "success")
        return redirect(url_for("main.product_detail", product_id=product.id))

    form_data = {
        "name": product.name,
        "brand": product.brand or "",
        "description": product.description or "",
        "supplier": product.supplier or "",
        "unit": product.unit or "unidad",
        "image_url": product.image_url or "",
        "cash_price": str(product.cash_price),
        "credit_price": str(product.credit_price),
    }
    return render_template(
        "product_form.html", product=product, stores=[product.store], form=form_data
    )


@main_bp.route("/products/<int:product_id>/deactivate", methods=["POST"])
def product_deactivate(product_id):
    if not login_required():
        return redirect(url_for("auth.login"))
    product = db.get_or_404(Product, product_id)
    if session.get("role") != "superadmin" and product.store_id != session.get("store_id"):
        flash("No tienes permiso para dar de baja este producto.", "error")
        return redirect(url_for("main.products"))

    product.status = "inactive"
    db.session.add(AuditLog(
        user_id=session["user_id"],
        store_id=product.store_id,
        action="DEACTIVATE",
        entity="Product",
        entity_id=product.id,
        details=f"Se dio de baja el producto: {product.name}.",
        ip_address=request.remote_addr,
    ))
    db.session.commit()
    flash("Producto dado de baja. Su historial se conserva.", "success")
    return redirect(url_for("main.products"))


@main_bp.route("/credit-purchases")
def credit_purchases():
    

    if not login_required():
        return redirect(url_for("auth.login"))

    if session.get("role") == "superadmin":
        purchases = Purchase.query.order_by(
            Purchase.created_at.desc()
        ).all()
    else:
        purchases = Purchase.query.filter_by(
            store_id=session.get("store_id")
        ).order_by(Purchase.created_at.desc()).all()

    return render_template(
        "credit_purchases.html",
        purchases=purchases
    )

@main_bp.route("/credit-purchases/<int:purchase_id>")
def credit_purchase_detail(purchase_id):
    if not login_required():
        return redirect(url_for("auth.login"))

    if session.get("role") == "superadmin":
        purchase = Purchase.query.filter_by(
            id=purchase_id
        ).first()
    else:
        purchase = Purchase.query.filter_by(
            id=purchase_id,
            store_id=session.get("store_id")
        ).first()

    if not purchase:
        flash("No se encontró la compra solicitada.", "error")
        return redirect(url_for("main.credit_purchases"))

    installments = sorted(
        purchase.installments,
        key=lambda item: item.installment_number
    )

    total_interest = sum(
        (Decimal(str(i.compensatory_interest or 0)) for i in installments),
        Decimal("0.00")
    )

    total_late_interest = sum(
        (Decimal(str(i.late_interest or 0)) for i in installments),
        Decimal("0.00")
    )

    total_due = sum(
        (Decimal(str(i.total_due or 0)) for i in installments),
        Decimal("0.00")
    )

    total_paid = sum(
        (Decimal(str(i.total_due or 0)) for i in installments if i.status == "paid"),
        Decimal("0.00")
    )

    return render_template(
        "credit_purchase_detail.html",
        purchase=purchase,
        installments=installments,
        total_interest=total_interest,
        total_late_interest=total_late_interest,
        total_due=total_due,
        total_paid=total_paid,
        balance=total_due - total_paid
    )

@main_bp.route(
    "/credit-purchases/<int:purchase_id>/pay/<int:installment_id>",
    methods=["POST"]
)
def register_payment(purchase_id, installment_id):
    if not login_required():
        return redirect(url_for("auth.login"))

    try:
        if session.get("role") == "superadmin":
            purchase = Purchase.query.filter_by(
                id=purchase_id
            ).first()
        else:
            purchase = Purchase.query.filter_by(
                id=purchase_id,
                store_id=session.get("store_id")
            ).first()

        if not purchase:
            raise ValueError("No se encontró la compra.")

        installment = Installment.query.filter_by(
            id=installment_id,
            purchase_id=purchase.id
        ).first()

        if not installment:
            raise ValueError("No se encontró la cuota.")

        if installment.status == "paid":
            raise ValueError("Esta cuota ya está pagada.")

        payment = Payment(
            purchase_id=purchase.id,
            installment_id=installment.id,
            amount=installment.total_due,
            currency=purchase.currency,
            reference=request.form.get("reference", "").strip(),
            received_by=session.get("user_id")
        )

        db.session.add(payment)

        installment.status = "paid"
        installment.paid_at = datetime.utcnow()

        pending = [
            item for item in purchase.installments
            if item.id != installment.id and item.status != "paid"
        ]

        if not pending:
            purchase.status = "paid"

        db.session.commit()

        flash("Pago registrado correctamente.", "success")

    except ValueError as error:
        db.session.rollback()
        flash(str(error), "error")

    except Exception:
        db.session.rollback()
        flash("No se pudo registrar el pago.", "error")

    return redirect(
        url_for("main.credit_purchase_detail", purchase_id=purchase_id)
    )
    
@main_bp.route("/credit-purchases/new", methods=["GET", "POST"])
def credit_purchase_new():
    if not login_required():
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        try:
            customer_id = int(request.form.get("customer_id"))
            customer = db.session.get(Customer, customer_id)

            if not customer or customer.status != "active":
                raise ValueError("Selecciona un cliente activo.")

            agreement = customer.credit_agreement

            if not agreement or not agreement.is_active:
                raise ValueError("El cliente no tiene un acuerdo de crédito activo.")

            if session.get("role") == "superadmin":
                store_id = int(request.form.get("store_id"))
            else:
                store_id = int(session.get("store_id"))

            if customer.store_id != store_id:
                raise ValueError("El cliente no pertenece a esta tienda.")

            store = db.session.get(Store, store_id)

            if not store:
                raise ValueError("La tienda seleccionada no existe.")

            credit_mode = request.form.get("credit_mode")

            if credit_mode not in ("month_end", "installments"):
                raise ValueError("Modalidad de pago no válida.")

            items_data = json.loads(request.form.get("items", "[]"))

            if not items_data:
                raise ValueError("Agrega al menos un producto.")

            total = Decimal("0.00")
            purchase_items = []

            for item in items_data:
                product = db.session.get(Product, int(item["id"]))
                quantity = Decimal(str(item["quantity"]))

                if (
                    not product
                    or product.store_id != store_id
                    or product.status != "active"
                ):
                    raise ValueError("Producto no válido para esta tienda.")

                if quantity <= 0:
                    raise ValueError("La cantidad debe ser mayor que cero.")

                unit_price = Decimal(str(product.credit_price))
                line_total = (quantity * unit_price).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP
                )

                total += line_total

                purchase_items.append({
                    "product": product,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "line_total": line_total
                })

            if total > Decimal(str(agreement.credit_limit)):
                raise ValueError("La compra supera el límite de crédito disponible.")

            monthly_rate = get_monthly_rate(
                agreement.compensatory_rate,
                agreement.interest_type,
                agreement.compensatory_period
            )

            purchase_date = datetime.utcnow()
            today = purchase_date.date()

            if credit_mode == "installments":
                installment_count = int(request.form.get("installment_count", 0))

                if installment_count < 2:
                    raise ValueError("Selecciona al menos dos cuotas.")

                if installment_count > agreement.max_installment_months:
                    raise ValueError("Superaste el máximo de cuotas permitido.")

                first_due_date = datetime.strptime(
                    request.form.get("first_due_date", ""),
                    "%Y-%m-%d"
                ).date()

                if first_due_date <= today:
                    raise ValueError("La primera fecha de vencimiento debe ser futura.")

            else:
                installment_count = 1

                due_day = min(
                    agreement.payment_day,
                    calendar.monthrange(today.year, today.month)[1]
                )

                first_due_date = today.replace(day=due_day)

                if first_due_date <= today:
                    next_month = add_months(today.replace(day=1), 1)
                    due_day = min(
                        agreement.payment_day,
                        calendar.monthrange(next_month.year, next_month.month)[1]
                    )
                    first_due_date = next_month.replace(day=due_day)

            purchase = Purchase(
                store_id=store_id,
                customer_id=customer_id,
                purchase_date=purchase_date,
                credit_mode=credit_mode,
                currency=agreement.currency,
                principal_amount=total,
                financed_amount=total,
                installment_count=installment_count,
                first_due_date=first_due_date,
                status="pending",
                notes=request.form.get("notes", "").strip(),
                created_by=session.get("user_id")
            )

            db.session.add(purchase)
            db.session.flush()

            for item in purchase_items:
                db.session.add(PurchaseItem(
                    purchase_id=purchase.id,
                    product_id=item["product"].id,
                    description=item["product"].name,
                    quantity=item["quantity"],
                    unit_price=item["unit_price"],
                    line_total=item["line_total"]
                ))

            if credit_mode == "installments":
                schedule = calculate_installments(
                    total,
                    monthly_rate,
                    installment_count
                )

                for installment_data in schedule:
                    number = installment_data["number"]
                    due_date = add_months(first_due_date, number - 1)

                    db.session.add(Installment(
                        purchase_id=purchase.id,
                        installment_number=number,
                        due_date=due_date,
                        principal_amount=installment_data["principal"],
                        compensatory_interest=installment_data["interest"],
                        late_interest=Decimal("0.00"),
                        total_due=installment_data["total"],
                        status="pending"
                    ))

            else:
                days = max((first_due_date - today).days, 1)

                interest = (
                    total * monthly_rate * Decimal(days) / Decimal("30")
                ).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP
                )

                db.session.add(Installment(
                    purchase_id=purchase.id,
                    installment_number=1,
                    due_date=first_due_date,
                    principal_amount=total,
                    compensatory_interest=interest,
                    late_interest=Decimal("0.00"),
                    total_due=total + interest,
                    status="pending"
                ))

            db.session.commit()

            flash(
                "Compra registrada y cronograma de pagos generado correctamente.",
                "success"
            )

            return redirect(url_for("main.credit_purchases"))

        except (ValueError, TypeError, KeyError, InvalidOperation, json.JSONDecodeError) as error:
            db.session.rollback()
            flash(str(error), "error")

        except Exception:
            db.session.rollback()
            flash("No se pudo registrar la compra. Revisa los datos e inténtalo nuevamente.", "error")

    if session.get("role") == "superadmin":
        customers = Customer.query.filter_by(status="active").all()
        products = Product.query.filter_by(status="active").all()
        stores = Store.query.all()
    else:
        store_id = session.get("store_id")
        customers = Customer.query.filter_by(
            store_id=store_id,
            status="active"
        ).all()
        products = Product.query.filter_by(
            store_id=store_id,
            status="active"
        ).all()
        stores = Store.query.filter_by(id=store_id).all()

    customers = [
        customer for customer in customers
        if customer.credit_agreement
        and customer.credit_agreement.is_active
    ]

    return render_template(
        "credit_purchase_form.html",
        customers=customers,
        products=products,
        stores=stores
    )


@main_bp.route("/reports")
def reports():
    if not login_required():
        return redirect(url_for("auth.login"))

    start_date_text = request.args.get("start_date", "")
    end_date_text = request.args.get("end_date", "")

    query = Purchase.query

    if session.get("role") != "superadmin":
        query = query.filter_by(store_id=session.get("store_id"))

    if start_date_text:
        start_date = datetime.strptime(start_date_text, "%Y-%m-%d")
        query = query.filter(Purchase.purchase_date >= start_date)

    if end_date_text:
        end_date = datetime.strptime(
            end_date_text, "%Y-%m-%d"
        ).replace(hour=23, minute=59, second=59, microsecond=999999)
        query = query.filter(Purchase.purchase_date <= end_date)

    purchases = query.order_by(Purchase.purchase_date.desc()).all()

    purchase_ids = [purchase.id for purchase in purchases]

    if purchase_ids:
        payments = Payment.query.filter(
            Payment.purchase_id.in_(purchase_ids)
        ).all()
    else:
        payments = []

    total_sales = sum(
        (Decimal(str(p.financed_amount)) for p in purchases),
        Decimal("0.00")
    )

    total_paid = sum(
        (Decimal(str(p.amount)) for p in payments),
        Decimal("0.00")
    )

    total_pending = total_sales - total_paid

    return render_template(
        "reports.html",
        purchases=purchases,
        total_sales=total_sales,
        total_paid=total_paid,
        total_pending=total_pending,
        start_date=start_date_text,
        end_date=end_date_text
    )


@main_bp.route("/reports/export")
def export_reports():
    if not login_required():
        return redirect(url_for("auth.login"))

    start_text = request.args.get("start_date", "")
    end_text = request.args.get("end_date", "")

    query = Purchase.query

    if session.get("role") != "superadmin":
        query = query.filter_by(store_id=session.get("store_id"))

    if start_text:
        start_date = datetime.strptime(start_text, "%Y-%m-%d")
        query = query.filter(Purchase.purchase_date >= start_date)

    if end_text:
        end_date = datetime.strptime(end_text, "%Y-%m-%d").replace(
            hour=23, minute=59, second=59, microsecond=999999
        )
        query = query.filter(Purchase.purchase_date <= end_date)

    purchases = query.order_by(Purchase.purchase_date.desc()).all()
    purchase_ids = [p.id for p in purchases]

    installments = Installment.query.filter(
        Installment.purchase_id.in_(purchase_ids)
    ).all() if purchase_ids else []

    payments = Payment.query.filter(
        Payment.purchase_id.in_(purchase_ids)
    ).all() if purchase_ids else []

    workbook = Workbook()

    ws = workbook.active
    ws.title = "Compras"
    ws.append([
        "N.º de compra", "Cliente", "Fecha", "Capital financiado",
        "Moneda", "Modalidad", "Número de cuotas", "Estado"
    ])

    for p in purchases:
        customer = db.session.get(Customer, p.customer_id)
        name = (
            f"{customer.first_name} {customer.last_name}"
            if customer else "No disponible"
        )
        estado = {
            "pending": "Pendiente",
            "paid": "Pagado",
            "overdue": "Vencido",
            "cancelled": "Anulado"
        }.get(p.status, p.status)

        ws.append([
            p.id, name, p.purchase_date.strftime("%d/%m/%Y"),
            float(p.principal_amount),
            "Soles" if p.currency == "PEN" else p.currency,
            "Fin de mes" if p.credit_mode == "month_end" else "Cuotas",
            p.installment_count, estado
        ])

    ws2 = workbook.create_sheet("Cronograma")
    ws2.append([
        "N.º de compra", "N.º de cuota", "Fecha de vencimiento",
        "Capital", "Interés compensatorio", "Interés moratorio",
        "Total de cuota", "Estado"
    ])

    for i in installments:
        estado = {
            "pending": "Pendiente",
            "paid": "Pagada",
            "overdue": "Vencida",
            "cancelled": "Anulada"
        }.get(i.status, i.status)

        ws2.append([
            i.purchase_id,
            i.installment_number,
            i.due_date.strftime("%d/%m/%Y"),
            float(i.principal_amount),
            float(i.compensatory_interest),
            float(i.late_interest),
            float(i.total_due),
            estado
        ])

    ws3 = workbook.create_sheet("Pagos")
    ws3.append([
        "N.º de pago", "Fecha de pago", "N.º de compra",
        "N.º de cuota", "Importe pagado", "Moneda", "Referencia"
    ])

    for p in payments:
        installment = (
            db.session.get(Installment, p.installment_id)
            if p.installment_id else None
        )

        ws3.append([
            p.id,
            p.payment_date.strftime("%d/%m/%Y"),
            p.purchase_id,
            installment.installment_number if installment else "",
            float(p.amount),
            "Soles" if p.currency == "PEN" else p.currency,
            p.reference or ""
        ])

    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(
                fill_type="solid", fgColor="14263F"
            )
            cell.alignment = Alignment(horizontal="center")

        for column in sheet.columns:
            width = max(len(str(c.value or "")) for c in column)
            sheet.column_dimensions[
                column[0].column_letter
            ].width = min(width + 4, 35)

    output = BytesIO()
    workbook.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="FINANZAPP_Reporte_Financiero.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
