import pytest

from product_service.factory import ProductCreate, ProductFactory
from product_service.models import DBProduct, DBStock


def test_factory_creates_grain_with_expected_properties():
# проверяет создание товара через фабрику ProductFactory
    product = ProductFactory.create_product(ProductCreate("Пшеница", "Зерновые", 1200))

    assert product.name == "Пшеница"
    assert product.category == "Зерновые"
    assert product.unit == "т"
    assert product.shelf_life == 365
    assert product.price == 1200


def test_factory_rejects_unknown_category():
# проверяет, что фабрика не принимает неизвестную категорию товара
    with pytest.raises(ValueError, match="Неизвестная категория"):
        ProductFactory.create_product(ProductCreate("Товар", "Неизвестно", 10))


def test_get_products_returns_empty_list(clients):
# проверяет поолучение списка товаров, когда база данных пустая
    product_client, _ = clients

    response = product_client.get("/products")

    assert response.status_code == 200
    assert response.json() == []


def test_create_product_creates_product_and_empty_stock(clients, db_session_factory):
# проверяет создание нового товара и автоматическое создание для него складской записи
    product_client, _ = clients

    response = product_client.post(
        "/products",
        json={"name": "Молоко", "category": "Молоко", "price": 55.5},
    )

    assert response.status_code == 200
    product_id = response.json()["product_id"]
    with db_session_factory() as db:
        product = db.query(DBProduct).filter_by(id=product_id).one()
        stock = db.query(DBStock).filter_by(product_id=product_id).one()
        assert product.unit == "л"
        assert product.price == 55.5
        assert stock.quantity == 0
        assert stock.reserved == 0


def test_create_product_rejects_unknown_category(clients):
# проверяет обработку неизвестной категории уже через HTTP API
    product_client, _ = clients

    response = product_client.post(
        "/products",
        json={"name": "Товар", "category": "Неизвестно", "price": 10},
    )

    assert response.status_code == 400
    assert "Неизвестная категория" in response.json()["error"]


def test_stock_missing_product_returns_domain_error(clients):
# проверяет запрос складских остатков для несуществующего товара
    product_client, _ = clients

    response = product_client.get("/stock/999")

    assert response.status_code == 400
    assert "не найдены" in response.json()["error"]


def test_reserve_exact_available_quantity_succeeds(clients):
# проверяет успешное резервирование товара
    product_client, _ = clients
    created = product_client.post(
        "/products",
        json={"name": "Картофель", "category": "Овощи", "price": 20},
    ).json()
    product_id = created["product_id"]
    product_client.post("/income", params={"product_id": product_id, "quantity": 10})

    response = product_client.post(
        "/reserve", params={"product_id": product_id, "quantity": 10}
    )

    assert response.status_code == 200
    assert response.json()["reserved_now"] == 10
    stock = product_client.get(f"/stock/{product_id}").json()
    assert stock["available"] == 0
    assert stock["reserved"] == 10


def test_reserve_more_than_available_returns_error(clients):
# проверяет, что нельзя зарезервировать больше товара, чем есть на складе
    product_client, _ = clients
    created = product_client.post(
        "/products",
        json={"name": "Мясо", "category": "Мясо", "price": 300},
    ).json()
    product_id = created["product_id"]
    product_client.post("/income", params={"product_id": product_id, "quantity": 2})

    response = product_client.post(
        "/reserve", params={"product_id": product_id, "quantity": 2.01}
    )

    assert response.status_code == 400
    assert "Недостаточно остатков" in response.json()["error"]
