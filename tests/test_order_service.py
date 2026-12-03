from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from order_service.facade import OrderFacade
from order_service.models import DBOrder


def test_get_orders_returns_empty_list(clients):
# проверяет получение списка заказов, когда база данных пустая
    _, order_client = clients

    response = order_client.get("/orders")

    assert response.status_code == 200
    assert response.json() == []


def test_create_order_saves_order_when_contract_and_stock_are_valid(
    clients, db_session_factory, monkeypatch
):
# проверяет создание заказа, если договор и складские остатки прошли проверку
    _, order_client = clients
    validate = AsyncMock(return_value=None)
    reserve = AsyncMock(return_value=None)
    monkeypatch.setattr(OrderFacade, "validate_contract", validate)
    monkeypatch.setattr(OrderFacade, "check_and_reserve_stock", reserve)

    response = order_client.post(
        "/orders",
        json={
            "counterparty_id": 7,
            "contract_id": 12,
            "items": [{"product_id": 3, "quantity": 2, "price": 100}],
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "CREATED"
    validate.assert_awaited_once_with(12)
    reserve.assert_awaited_once_with(3, 2)
    with db_session_factory() as db:
        saved = db.query(DBOrder).one()
        assert saved.counterparty_id == 7
        assert saved.contract_id == 12


def test_confirm_order_changes_created_to_confirmed(clients, db_session_factory):
# проверяет подтверждение ранее созданного заказа
    _, order_client = clients
    with db_session_factory() as db:
        order = DBOrder(counterparty_id=1, contract_id=1, status="CREATED")
        db.add(order)
        db.commit()
        order_id = order.id

    response = order_client.post(f"/orders/{order_id}/confirm")

    assert response.status_code == 200
    assert response.json()["status"] == "confirmed"
    with db_session_factory() as db:
        assert db.query(DBOrder).filter_by(id=order_id).one().status == "CONFIRMED"


def test_confirm_missing_order_returns_domain_error(clients):
# проверяет попытку подтвердить заказ, которого не существует
    _, order_client = clients

    response = order_client.post("/orders/999/confirm")

    assert response.status_code == 400
    assert response.json()["error"] == "Заказ не найден"


def test_confirm_already_confirmed_order_returns_domain_error(clients, db_session_factory):
# проверяет, что нельзя повторно подтвердить уже подтверждённый заказ
    _, order_client = clients
    with db_session_factory() as db:
        order = DBOrder(counterparty_id=1, contract_id=1, status="CONFIRMED")
        db.add(order)
        db.commit()
        order_id = order.id

    response = order_client.post(f"/orders/{order_id}/confirm")

    assert response.status_code == 400
    assert "Нельзя подтвердить" in response.json()["error"]


@pytest.mark.asyncio
async def test_facade_returns_503_when_counterparty_service_is_unavailable(monkeypatch):
# проверяет поведение Order Service, когда микросервис контрагентов недоступен
    async def fail_request(*args, **kwargs):
        import httpx
        raise httpx.ConnectError("connection refused")

    class BrokenClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def get(self, *args, **kwargs):
            return await fail_request()

    monkeypatch.setattr("order_service.facade.httpx.AsyncClient", BrokenClient)

    with pytest.raises(HTTPException) as error:
        await OrderFacade.validate_contract(1)

    assert error.value.status_code == 503
