from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    Boolean,
    Float,
    DateTime,
    Date,
    Time
)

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

    # ======================================
    # USER ROLE
    # ======================================
    #
    # customer
    # traveller
    # admin
    #
    # Admin accounts are NOT created through
    # the normal public signup.
    #
    role = Column(
        String,
        default="customer",
        nullable=False
    )

    # ======================================
    # ACCOUNT LOCK
    # ======================================
    #
    # Mainly used for travellers.
    #
    # False -> Can use application
    # True  -> Cannot create or accept
    #         new requests
    #
    account_locked = Column(
        Boolean,
        default=False,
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
    # DELIVERY DATE & TIME
    # ======================================
    #
    # Customer selects:
    #
    # Delivery Date
    # Preferred Time
    #
    # Traveller will see these details
    # when viewing available requests.
    #

    delivery_date = Column(
        Date,
        nullable=True
    )

    delivery_time = Column(
        Time,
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
    # NULL -> Distance has not been finalized.
    #
    distance_km = Column(
        Float,
        nullable=True
    )

    # Finalized total delivery amount.
    #
    # NULL -> Price has not been finalized.
    #
    delivery_amount = Column(
        Float,
        nullable=True
    )

    # Platform's share from the delivery amount.
    #
    # NULL -> Price has not been finalized.
    #
    # Example:
    #
    # Delivery amount = ₹100
    # Platform amount = ₹10
    #
    platform_amount = Column(
        Float,
        nullable=True
    )

    # Amount that the traveller receives.
    #
    # NULL -> Price has not been finalized.
    #
    traveller_amount = Column(
        Float,
        nullable=True
    )

    # Indicates whether distance/pricing is
    # permanently finalized.
    distance_finalized = Column(
        Boolean,
        default=False,
        nullable=False
    )

    # ==========================================
    # PAYMENT CONFIRMATION
    # ==========================================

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
    customer_paid_amount = Column(
        Float,
        nullable=True
    )

    # Overall payment status.
    payment_status = Column(
        String,
        default="pending",
        nullable=False
    )

    # ==========================================
    # ADMIN PLATFORM PAYMENT VERIFICATION
    # ==========================================
    #
    # This is DIFFERENT from the customer/
    # traveller payment confirmation.
    #
    # Example:
    #
    # Platform amount = ₹5
    #
    # Traveller pays the platform manually.
    #
    # Admin checks bank/UPI and clicks:
    #
    # "Allow Traveller to Use App"
    #
    # Then:
    #
    # platform_payment_verified = True
    #
    platform_payment_verified = Column(
        Boolean,
        default=False,
        nullable=False
    )

    # ======================================
    # ADMIN VERIFICATION TIME
    # ======================================

    platform_payment_verified_at = Column(
        DateTime,
        nullable=True
    )

    # ======================================
    # ADMIN WHO VERIFIED PAYMENT
    # ======================================

    platform_payment_verified_by = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True
    )