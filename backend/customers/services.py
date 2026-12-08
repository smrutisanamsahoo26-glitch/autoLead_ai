"""Business logic services for customer management."""

from typing import Any

from django.db import transaction
from rest_framework.exceptions import ValidationError

from customers.models import Customer
from dealerships.models import Dealership


@transaction.atomic
def create_customer(*, dealership: Dealership, data: dict[str, Any]) -> Customer:
    """Create a tenant-scoped customer while enforcing phone uniqueness."""
    phone = data["phone"]
    if Customer.objects.filter(dealership=dealership, phone=phone).exists():
        raise ValidationError({"phone": "A customer with this phone already exists in this dealership."})
    return Customer.objects.create(dealership=dealership, **data)


@transaction.atomic
def update_customer(*, customer: Customer, data: dict[str, Any]) -> Customer:
    """Update customer fields while enforcing phone uniqueness within the dealership."""
    new_phone = data.get("phone")
    if (
        new_phone
        and new_phone != customer.phone
        and Customer.objects.filter(dealership_id=customer.dealership_id, phone=new_phone)
        .exclude(id=customer.id)
        .exists()
    ):
        raise ValidationError({"phone": "A customer with this phone already exists in this dealership."})

    for field, value in data.items():
        setattr(customer, field, value)
    customer.save()
    return customer
