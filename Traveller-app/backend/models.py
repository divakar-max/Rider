from sqlalchemy import Column, Integer, String, ForeignKey, Boolean, Float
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
    # REQUEST STATUS
    # ======================================

    status = Column(
        String,
        default="pending",
        nullable=False
    )


    # ======================================
    # PRICING / DISTANCE
    # ======================================

    # Finalized travel distance in kilometers.
    #
    # NULL -> Distance has not been finalized yet.
    distance_km = Column(
        Float,
        nullable=True
    )


    # Finalized total delivery amount.
    #
    # NULL -> Price has not been finalized yet.
    delivery_amount = Column(
        Float,
        nullable=True
    )


    # Platform's share from the delivery amount.
    #
    # NULL -> Price has not been finalized yet.
    platform_amount = Column(
        Float,
        nullable=True
    )


    # Amount that the traveller will receive.
    #
    # NULL -> Price has not been finalized yet.
    traveller_amount = Column(
        Float,
        nullable=True
    )


    # Indicates whether the distance and pricing
    # have been permanently finalized for this request.
    #
    # False -> Dynamic calculator only.
    # True  -> Distance and pricing are finalized.
    distance_finalized = Column(
        Boolean,
        default=False,
        nullable=False
    )


    # ======================================
    # PAYMENT CONFIRMATION
    # ======================================

    # Customer has confirmed that payment
    # has been sent.
    customer_payment_confirmed = Column(
        Boolean,
        default=False,
        nullable=False
    )


    # Traveller has confirmed that payment
    # has been received.
    traveller_payment_confirmed = Column(
        Boolean,
        default=False,
        nullable=False
    )


    # Customer's actual paid amount.
    #
    # NULL -> Customer has not entered
    #         the paid amount yet.
    #
    # This stores the amount entered by the
    # customer when completing the request.
    customer_paid_amount = Column(
        Float,
        nullable=True
    )


    # Overall payment status.
    #
    # pending   -> One or both sides are not confirmed
    # confirmed -> Both customer and traveller confirmed
    #
    payment_status = Column(
        String,
        default="pending",
        nullable=False
    )