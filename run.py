import os
from app import create_app
from app.extensions import db
from app.models import User, Store

app = create_app()


@app.cli.command("init-db")
def init_db():
    db.create_all()

    store = Store.query.filter_by(
        business_name="FINANZAPP Demo"
    ).first()

    if not store:
        store = Store(
            business_name="FINANZAPP Demo",
            business_type="Bodega",
            status="active"
        )
        db.session.add(store)
        db.session.commit()

    user = User.query.filter_by(username="demo").first()

    if not user:
        user = User(
            username="demo",
            full_name="Usuario de demostración",
            role="store_admin",
            store_id=store.id,
            is_active=True
        )
        user.set_password(os.environ["DEMO_ADMIN_PASSWORD"])
        db.session.add(user)
        db.session.commit()

    print("FINANZAPP Demo inicializado.")


if __name__ == "__main__":
    app.run(debug=False)