from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import String, Integer, Numeric, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.exc import SQLAlchemyError


app = Flask(__name__)

# SQLite database in the instance folder
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///warehouse.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


class Product(db.Model):
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Setting(db.Model):
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    value: Mapped[str] = mapped_column(String(100), nullable=False)


class Transaction(db.Model):
    id: Mapped[int] = mapped_column(primary_key=True)
    operation: Mapped[str] = mapped_column(String(50), nullable=False)
    product_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    pieces: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount_change: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


def get_balance() -> Decimal:
    setting = db.session.execute(
        db.select(Setting).where(Setting.key == "balance")
    ).scalar_one_or_none()

    if setting is None:
        setting = Setting(key="balance", value="4850.00")
        db.session.add(setting)
        db.session.commit()

    return Decimal(setting.value)


def set_balance(new_balance: Decimal) -> None:
    setting = db.session.execute(
        db.select(Setting).where(Setting.key == "balance")
    ).scalar_one()
    setting.value = f"{new_balance:.2f}"


def get_total_stock() -> int:
    products = db.session.execute(db.select(Product)).scalars().all()
    return sum(product.quantity for product in products)


def create_transaction(
    operation: str,
    amount_change: Decimal,
    product_name: str | None = None,
    unit_price: Decimal | None = None,
    pieces: int | None = None,
) -> None:
    tx = Transaction(
        operation=operation,
        product_name=product_name,
        unit_price=unit_price,
        pieces=pieces,
        amount_change=amount_change,
    )
    db.session.add(tx)


@app.route("/")
def home():
    try:
        stock = get_total_stock()
        balance = get_balance()
        return render_template("index.html", stock=stock, balance=f"{balance:.2f}")
    except SQLAlchemyError:
        return "Database error while loading main page.", 500


@app.route("/purchase/", methods=["GET", "POST"])
def purchase():
    if request.method == "POST":
        product_name = request.form.get("product_name", "").strip()
        unit_price_raw = request.form.get("unit_price", "").strip()
        pieces_raw = request.form.get("pieces", "").strip()

        if not product_name or not unit_price_raw or not pieces_raw:
            return "Error: please fill in all fields.", 400

        try:
            unit_price = Decimal(unit_price_raw)
            pieces = int(pieces_raw)
        except (InvalidOperation, ValueError):
            return "Error: unit price and pieces must be valid numbers.", 400

        if unit_price <= 0 or pieces <= 0:
            return "Error: values must be greater than 0.", 400

        try:
            product = db.session.execute(
                db.select(Product).where(Product.name == product_name)
            ).scalar_one_or_none()

            if product is None:
                product = Product(name=product_name, quantity=0)
                db.session.add(product)

            product.quantity += pieces

            balance = get_balance()
            total_cost = unit_price * pieces
            new_balance = balance - total_cost
            set_balance(new_balance)

            create_transaction(
                operation="Purchase",
                product_name=product_name,
                unit_price=unit_price,
                pieces=pieces,
                amount_change=-total_cost,
            )

            db.session.commit()
            return redirect(url_for("home"))

        except SQLAlchemyError:
            db.session.rollback()
            return "Database error while saving purchase.", 500

    return render_template("purchase.html")


@app.route("/sale/", methods=["GET", "POST"])
def sale():
    if request.method == "POST":
        product_name = request.form.get("product_name", "").strip()
        unit_price_raw = request.form.get("unit_price", "").strip()
        pieces_raw = request.form.get("pieces", "").strip()

        if not product_name or not unit_price_raw or not pieces_raw:
            return "Error: please fill in all fields.", 400

        try:
            unit_price = Decimal(unit_price_raw)
            pieces = int(pieces_raw)
        except (InvalidOperation, ValueError):
            return "Error: unit price and pieces must be valid numbers.", 400

        if unit_price <= 0 or pieces <= 0:
            return "Error: values must be greater than 0.", 400

        try:
            product = db.session.execute(
                db.select(Product).where(Product.name == product_name)
            ).scalar_one_or_none()

            if product is None:
                return "Error: product not found.", 400

            if product.quantity < pieces:
                return "Error: not enough stock.", 400

            product.quantity -= pieces

            balance = get_balance()
            total_income = unit_price * pieces
            new_balance = balance + total_income
            set_balance(new_balance)

            create_transaction(
                operation="Sale",
                product_name=product_name,
                unit_price=unit_price,
                pieces=pieces,
                amount_change=total_income,
            )

            db.session.commit()
            return redirect(url_for("home"))

        except SQLAlchemyError:
            db.session.rollback()
            return "Database error while saving sale.", 500

    return render_template("sale.html")


@app.route("/balance/", methods=["GET", "POST"])
def balance_change():
    if request.method == "POST":
        operation_type = request.form.get("operation_type", "").strip()
        amount_raw = request.form.get("amount", "").strip()

        if not operation_type or not amount_raw:
            return "Error: please fill in all fields.", 400

        try:
            amount = Decimal(amount_raw)
        except InvalidOperation:
            return "Error: amount must be a valid number.", 400

        if amount <= 0:
            return "Error: amount must be greater than 0.", 400

        try:
            balance = get_balance()

            if operation_type == "add":
                new_balance = balance + amount
                amount_change = amount
                operation_name = "Balance Add"
            elif operation_type == "subtract":
                new_balance = balance - amount
                amount_change = -amount
                operation_name = "Balance Subtract"
            else:
                return "Error: invalid operation type.", 400

            set_balance(new_balance)

            create_transaction(
                operation=operation_name,
                amount_change=amount_change,
            )

            db.session.commit()
            return redirect(url_for("home"))

        except SQLAlchemyError:
            db.session.rollback()
            return "Database error while saving balance change.", 500

    return render_template("balance.html")


@app.route("/history/")
@app.route("/history/<int:line_from>/<int:line_to>/")
def show_history(line_from=None, line_to=None):
    try:
        transactions = db.session.execute(
            db.select(Transaction).order_by(Transaction.id)
        ).scalars().all()

        if line_from is not None and line_to is not None:
            if line_from < 1 or line_to < line_from:
                return "Error: invalid history range.", 400
            transactions = transactions[line_from - 1:line_to]

        return render_template("history.html", history=transactions)

    except SQLAlchemyError:
        return "Database error while loading history.", 500


with app.app_context():
    db.create_all()

    existing_balance = db.session.execute(
        db.select(Setting).where(Setting.key == "balance")
    ).scalar_one_or_none()

    if existing_balance is None:
        db.session.add(Setting(key="balance", value="4850.00"))
        db.session.commit()


if __name__ == "__main__":
    app.run(debug=True)
