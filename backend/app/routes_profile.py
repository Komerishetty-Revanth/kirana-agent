"""HTTP routes for the profile: see the signed-in user, edit and delete records, delete the account.

    GET    /api/profile                        -> who is signed in, and how many records exist
    PUT    /api/profile/distributors/{id}      -> edit a distributor
    PUT    /api/profile/customers/{id}         -> edit a customer
    DELETE /api/profile/products/{id}          -> delete a product            (owner only)
    DELETE /api/profile/distributors/{id}      -> delete a distributor        (owner only)
    DELETE /api/profile/categories/{id}        -> delete a category           (owner only)
    DELETE /api/profile/customers/{id}         -> delete a customer           (owner only)
    POST   /api/profile/account/delete         -> delete the login (password + DELETE)

Deletions are proposed by the app only after an on-screen tap, and the server still checks
the request. The account route needs a signed-in session, not just the shop code. The last
active owner's login cannot be deleted, so the shop always keeps an owner.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from . import profile
from .business import Business
from .routes_auth import OWNER_ONLY, accounts_for, bearer_token
from .routes_business import _call, get_business
from .security import SHOP_AUTH
from .store import StoreError

router = APIRouter(dependencies=[SHOP_AUTH])


class DistributorEditIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    payment_terms: str | None = Field(default=None, max_length=200)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name is required.")
        return value


class CustomerEditIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=40)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name is required.")
        return value


class AccountDeleteIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)
    confirm: str = Field(min_length=1, max_length=20)


def _text(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


@router.get("/api/profile")
def my_profile(request: Request, biz: Business = Depends(get_business)):
    user = accounts_for(request).user_for_token(bearer_token(request))
    return {
        "username": user["username"] if user else None,
        "counts": _call(biz, profile.counts, biz),
    }


@router.put("/api/profile/distributors/{distributor_id}")
def edit_distributor(distributor_id: int, body: DistributorEditIn,
                     biz: Business = Depends(get_business)):
    return _call(biz, profile.update_distributor, biz, distributor_id, body.name,
                 _text(body.phone), _text(body.payment_terms))


@router.put("/api/profile/customers/{customer_id}")
def edit_customer(customer_id: int, body: CustomerEditIn, biz: Business = Depends(get_business)):
    return _call(biz, profile.update_customer, biz, customer_id, body.name, _text(body.phone))


@router.delete("/api/profile/products/{product_id}", dependencies=[OWNER_ONLY])
def remove_product(product_id: int, biz: Business = Depends(get_business)):
    return _call(biz, profile.delete_product, biz, product_id)


@router.delete("/api/profile/distributors/{distributor_id}", dependencies=[OWNER_ONLY])
def remove_distributor(distributor_id: int, biz: Business = Depends(get_business)):
    return _call(biz, profile.delete_distributor, biz, distributor_id)


@router.delete("/api/profile/categories/{category_id}", dependencies=[OWNER_ONLY])
def remove_category(category_id: int, biz: Business = Depends(get_business)):
    return _call(biz, profile.delete_category, biz, category_id)


@router.delete("/api/profile/customers/{customer_id}", dependencies=[OWNER_ONLY])
def remove_customer(customer_id: int, biz: Business = Depends(get_business)):
    return _call(biz, profile.delete_customer, biz, customer_id)


@router.post("/api/profile/account/delete")
def remove_account(body: AccountDeleteIn, request: Request):
    accounts = accounts_for(request)
    user = accounts.user_with_role_for_token(bearer_token(request))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in with your own account to delete it.")
    if user["role"] == "owner" and accounts.count_active_owners() <= 1:
        raise HTTPException(
            status_code=400,
            detail="This is the only login with owner access. Make another account an owner first.",
        )
    try:
        return profile.delete_account(accounts, user["id"], body.password, body.confirm)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc