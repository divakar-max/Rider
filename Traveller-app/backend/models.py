from sqlalchemy import Column, Integer, String, ForeignKey
from .database import Base


# ==========================================
# USER TABLE
# ==========================================

class User(Base):

    __tablename__ = "users"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    name = Column(
        String,
        nullable=False
    )

    mobile_number = Column(
        String,
        unique=True,
        nullable=False,
        index=True
    )

    password_hash = Column(
        String,
        nullable=False
    )


# ==========================================
# DELIVERY REQUEST TABLE
# ==========================================

class DeliveryRequest(Base):

    __tablename__ = "delivery_requests"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )


    # ======================================
    # CUSTOMER
    # ======================================

    customer_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )


    # ======================================
    # TRAVELLER
    # ======================================

    traveller_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True
    )


    # ======================================
    # REQUEST TYPE
    # ======================================

    request_type = Column(
        String,
        nullable=False
    )


    # ======================================
    # OBJECT REQUEST
    # ======================================

    object_name = Column(
        String,
        nullable=True
    )

    object_state = Column(
        String,
        nullable=True
    )

    object_district = Column(
        String,
        nullable=True
    )

    object_area = Column(
        String,
        nullable=True
    )

    object_vehicle_type = Column(
        String,
        nullable=True
    )


    # ======================================
    # PICKUP REQUEST
    # ======================================

    pickup_state = Column(
        String,
        nullable=True
    )

    pickup_district = Column(
        String,
        nullable=True
    )

    pickup_area = Column(
        String,
        nullable=True
    )


    # ======================================
    # DROP LOCATION
    # ======================================

    drop_state = Column(
        String,
        nullable=True
    )

    drop_district = Column(
        String,
        nullable=True
    )

    drop_area = Column(
        String,
        nullable=True
    )


    # ======================================
    # PICKUP VEHICLE
    # ======================================

    pickup_vehicle_type = Column(
        String,
        nullable=True
    )


    # ======================================
    # STATUS
    # ======================================

    status = Column(
        String,
        default="pending",
        nullable=False
    )