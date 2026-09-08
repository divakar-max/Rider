from datetime import datetime

from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import inspect, text
from pydantic import BaseModel
from pwdlib import PasswordHash

from .database import engine, Base, SessionLocal
from .models import User, DeliveryRequest


# ==========================================
# DATABASE
# ==========================================

Base.metadata.create_all(bind=engine)


# ==========================================
# DATABASE MIGRATION
# ==========================================

def add_missing_columns():

    inspector = inspect(engine)

    # ======================================
    # USERS TABLE
    # ======================================

    existing_user_columns = [
        column["name"]
        for column in inspector.get_columns("users")
    ]

    user_columns_to_add = {

        "role":
            "ALTER TABLE users "
            "ADD COLUMN role VARCHAR "
            "DEFAULT 'customer' NOT NULL",

        "account_locked":
            "ALTER TABLE users "
            "ADD COLUMN account_locked BOOLEAN "
            "DEFAULT 0 NOT NULL"
    }

    with engine.begin() as connection:

        for column_name, sql in user_columns_to_add.items():

            if column_name not in existing_user_columns:

                connection.execute(
                    text(sql)
                )

    # ======================================
    # DELIVERY REQUESTS TABLE
    # ======================================

    inspector = inspect(engine)

    existing_request_columns = [
        column["name"]
        for column in inspector.get_columns(
            "delivery_requests"
        )
    ]

    request_columns_to_add = {

        # ==================================
        # PRICING
        # ==================================

        "distance_km":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN distance_km FLOAT",

        "delivery_amount":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN delivery_amount FLOAT",

        "platform_amount":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN platform_amount FLOAT",

        "traveller_amount":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN traveller_amount FLOAT",

        "distance_finalized":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN distance_finalized BOOLEAN "
            "DEFAULT 0 NOT NULL",

        # ==================================
        # CUSTOMER PAID AMOUNT
        # ==================================

        "customer_paid_amount":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN customer_paid_amount FLOAT",

        # ==================================
        # ADMIN PLATFORM PAYMENT
        # ==================================

        "platform_payment_verified":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN platform_payment_verified BOOLEAN "
            "DEFAULT 0 NOT NULL",

        "platform_payment_verified_at":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN platform_payment_verified_at DATETIME",

        "platform_payment_verified_by":
            "ALTER TABLE delivery_requests "
            "ADD COLUMN platform_payment_verified_by INTEGER"
    }

    with engine.begin() as connection:

        for column_name, sql in request_columns_to_add.items():

            if column_name not in existing_request_columns:

                connection.execute(
                    text(sql)
                )


add_missing_columns()


# ==========================================
# FASTAPI APP
# ==========================================

app = FastAPI()


# ==========================================
# PASSWORD HASH
# ==========================================

password_hash = PasswordHash.recommended()


# ==========================================
# SIGNUP MODEL
# ==========================================

class SignupRequest(BaseModel):

    name: str

    mobile_number: str

    password: str


# ==========================================
# LOGIN MODEL
# ==========================================

class LoginRequest(BaseModel):

    mobile_number: str

    password: str


# ==========================================
# DELIVERY REQUEST MODEL
# ==========================================

class DeliveryRequestCreate(BaseModel):

    customer_id: int

    request_type: str

    # OBJECT

    object_name: str | None = None

    object_state: str | None = None

    object_district: str | None = None

    object_area: str | None = None

    object_vehicle_type: str | None = None

    # PICKUP

    pickup_state: str | None = None

    pickup_district: str | None = None

    pickup_area: str | None = None

    # DROP

    drop_state: str | None = None

    drop_district: str | None = None

    drop_area: str | None = None

    # VEHICLE

    pickup_vehicle_type: str | None = None


# ==========================================
# ACCEPT REQUEST MODEL
# ==========================================

class AcceptRequest(BaseModel):

    traveller_id: int


# ==========================================
# PRICE CALCULATOR MODEL
# ==========================================

class PriceCalculationRequest(BaseModel):

    distance_km: float


# ==========================================
# FINALIZE DISTANCE MODEL
# ==========================================

class FinalizeDistanceRequest(BaseModel):

    user_id: int

    distance_km: float


# ==========================================
# DATABASE SESSION
# ==========================================

def get_db():

    db = SessionLocal()

    try:

        yield db

    finally:

        db.close()


# ==========================================
# PAYMENT HELPER
# ==========================================

def is_payment_confirmed(
    delivery_request: DeliveryRequest
):

    return (
        delivery_request.customer_payment_confirmed is True
        and
        delivery_request.traveller_payment_confirmed is True
    )


# ==========================================
# ACTUAL CUSTOMER PAYMENT CALCULATOR
# ==========================================
#
# IMPORTANT:
#
# The platform fee for the completed request
# is calculated from the ACTUAL amount paid
# by the customer.
#
# It does NOT use the traveller's entered
# distance calculator amount.
#
# Example:
#
# Customer paid = ₹39
#
# Platform = 10% = ₹3.90
#
# Traveller = ₹35.10
#
# Minimum platform fee = ₹3
#
# Example:
#
# Customer paid = ₹20
#
# Platform = ₹3 minimum
#
# Traveller = ₹17
#
# ==========================================

def calculate_actual_payment_split(
    customer_paid_amount: float
):

    if customer_paid_amount <= 0:

        raise HTTPException(

            status_code=400,

            detail="Customer paid amount must be greater than 0."

        )

    customer_paid_amount = round(
        customer_paid_amount,
        2
    )

    platform_amount = (
        customer_paid_amount * 0.10
    )

    if platform_amount < 3:

        platform_amount = 3.00

    # ======================================
    # SAFETY CHECK
    # ======================================
    #
    # Platform fee cannot be greater than
    # the actual amount paid by customer.
    #
    if platform_amount > customer_paid_amount:

        platform_amount = customer_paid_amount

    traveller_amount = (
        customer_paid_amount
        -
        platform_amount
    )

    platform_amount = round(
        platform_amount,
        2
    )

    traveller_amount = round(
        traveller_amount,
        2
    )

    return {

        "customer_paid_amount":
            customer_paid_amount,

        "platform_amount":
            platform_amount,

        "traveller_amount":
            traveller_amount

    }


# ==========================================
# TRAVELLER PAYMENT LOCK HELPER
# ==========================================
#
# A traveller becomes locked when they have
# completed requests whose PLATFORM PAYMENT
# has not been verified by Admin.
#
# IMPORTANT:
#
# platform_amount is now based on the actual
# customer_paid_amount at completion.
#
# Therefore the lock amount is based on what
# the customer actually paid.
#
# ==========================================

def traveller_has_unverified_platform_payment(
    traveller_id: int,
    db: Session
):

    request = (

        db.query(DeliveryRequest)

        .filter(
            DeliveryRequest.traveller_id
            == traveller_id
        )

        .filter(
            DeliveryRequest.status
            == "completed"
        )

        .filter(
            DeliveryRequest.platform_amount
            != None
        )

        .filter(
            DeliveryRequest.platform_payment_verified
            == False
        )

        .first()

    )

    return request


# ==========================================
# UPDATE TRAVELLER LOCK
# ==========================================

def update_traveller_lock(
    traveller_id: int,
    db: Session
):

    traveller = (

        db.query(User)

        .filter(
            User.id
            == traveller_id
        )

        .first()

    )

    if not traveller:

        return None

    unpaid_request = (
        traveller_has_unverified_platform_payment(
            traveller_id,
            db
        )
    )

    if unpaid_request:

        traveller.account_locked = True

    else:

        traveller.account_locked = False

    db.commit()

    db.refresh(traveller)

    return traveller


# ==========================================
# CHECK TRAVELLER ACCOUNT LOCK
# ==========================================

def check_traveller_account_lock(
    traveller_id: int,
    db: Session
):

    traveller = (

        db.query(User)

        .filter(
            User.id
            == traveller_id
        )

        .first()

    )

    if not traveller:

        raise HTTPException(

            status_code=404,

            detail="Traveller not found"

        )

    # ======================================
    # UPDATE LOCK FROM DATABASE
    # ======================================

    traveller = update_traveller_lock(

        traveller_id,

        db

    )

    # ======================================
    # CHECK LOCK
    # ======================================

    if traveller.account_locked:

        outstanding_requests = (

            db.query(DeliveryRequest)

            .filter(
                DeliveryRequest.traveller_id
                == traveller_id
            )

            .filter(
                DeliveryRequest.status
                == "completed"
            )

            .filter(
                DeliveryRequest.platform_amount
                != None
            )

            .filter(
                DeliveryRequest.platform_payment_verified
                == False
            )

            .all()

        )

        outstanding_amount = 0.00

        for request in outstanding_requests:

            outstanding_amount += (
                request.platform_amount or 0
            )

        outstanding_amount = round(
            outstanding_amount,
            2
        )

        raise HTTPException(

            status_code=403,

            detail=(
                "Your account is locked because "
                "your platform payment is pending. "
                f"Outstanding platform amount: "
                f"₹{outstanding_amount:.2f}. "
                "Please pay the platform amount "
                "and wait for Admin verification."
            )

        )

    return traveller


# ==========================================
# ADMIN AUTHORIZATION
# ==========================================
#
# IMPORTANT:
#
# Customer/Traveller users do NOT need to
# manually change their role.
#
# The role is only important for ADMIN.
#
# Admin accounts are created privately.
#
# ==========================================

def require_admin(
    admin_user_id: int,
    db: Session
):

    admin = (

        db.query(User)

        .filter(
            User.id
            == admin_user_id
        )

        .first()

    )

    if not admin:

        raise HTTPException(

            status_code=404,

            detail="Admin user not found"

        )

    if admin.role != "admin":

        raise HTTPException(

            status_code=403,

            detail="Admin access required"

        )

    return admin


# ==========================================
# PRICING CALCULATION
# ==========================================
#
# This calculator is available for BOTH
# customer and traveller pages.
#
# It is only for displaying the expected
# price based on distance.
#
# It does NOT create the platform payment
# lock.
#
# ==========================================

def calculate_trip_price(
    distance_km: float
):

    if distance_km <= 0:

        raise HTTPException(

            status_code=400,

            detail="Distance must be greater than 0 km"

        )

    if distance_km <= 3:

        delivery_amount = 15.00

    else:

        additional_distance = (
            distance_km - 3
        )

        delivery_amount = (
            15
            +
            (
                additional_distance
                *
                4
            )
        )

    platform_amount = (
        delivery_amount * 0.10
    )

    if platform_amount < 3:

        platform_amount = 3.00

    traveller_amount = (
        delivery_amount
        -
        platform_amount
    )

    delivery_amount = round(
        delivery_amount,
        2
    )

    platform_amount = round(
        platform_amount,
        2
    )

    traveller_amount = round(
        traveller_amount,
        2
    )

    distance_km = round(
        distance_km,
        2
    )

    return {

        "distance_km":
            distance_km,

        "delivery_amount":
            delivery_amount,

        "platform_amount":
            platform_amount,

        "traveller_amount":
            traveller_amount

    }


# ==========================================
# GLOBAL REQUEST LOCK
# ==========================================

def user_has_active_request(
    user_id: int,
    db: Session
):

    active_request = (

        db.query(DeliveryRequest)

        .filter(

            (
                DeliveryRequest.customer_id
                == user_id
            )

            |

            (
                DeliveryRequest.traveller_id
                == user_id
            )

        )

        .filter(

            DeliveryRequest.status
            != "completed"

        )

        .filter(

            DeliveryRequest.status
            != "cancelled"

        )

        .first()

    )

    return active_request


# ==========================================
# GLOBAL REQUEST LOCK CHECK
# ==========================================

def check_global_request_lock(
    user_id: int,
    db: Session
):

    active_request = user_has_active_request(
        user_id,
        db
    )

    if not active_request:

        return

    if active_request.status == "pending":

        raise HTTPException(

            status_code=400,

            detail=(
                "You already have an active "
                "pending request. Complete "
                "this request before creating "
                "or accepting another request."
            )

        )

    if active_request.status == "accepted":

        if is_payment_confirmed(
            active_request
        ):

            raise HTTPException(

                status_code=400,

                detail=(
                    "Your current request is "
                    "ready to be completed. "
                    "Complete the current "
                    "request before creating "
                    "or accepting another request."
                )

            )

        raise HTTPException(

            status_code=400,

            detail=(
                "You already have an active "
                "request. Both sides must "
                "complete payment confirmation "
                "and the current request must "
                "be completed before creating "
                "or accepting another request."
            )

        )

    raise HTTPException(

        status_code=400,

        detail=(
            "You already have an active "
            "request. Complete it before "
            "creating or accepting another request."
        )

    )


# ==========================================
# CUSTOMER PENDING PAYMENT
# ==========================================

def customer_has_pending_payment(
    customer_id: int,
    db: Session
):

    requests = (

        db.query(DeliveryRequest)

        .filter(
            DeliveryRequest.customer_id
            == customer_id
        )

        .filter(
            DeliveryRequest.status
            != "completed"
        )

        .filter(
            DeliveryRequest.status
            != "cancelled"
        )

        .all()

    )

    for request in requests:

        if not is_payment_confirmed(
            request
        ):

            return True

    return False


# ==========================================
# TRAVELLER PENDING PAYMENT
# ==========================================

def traveller_has_pending_payment(
    traveller_id: int,
    db: Session
):

    requests = (

        db.query(DeliveryRequest)

        .filter(
            DeliveryRequest.traveller_id
            == traveller_id
        )

        .filter(
            DeliveryRequest.status
            != "completed"
        )

        .filter(
            DeliveryRequest.status
            != "cancelled"
        )

        .all()

    )

    for request in requests:

        if not is_payment_confirmed(
            request
        ):

            return True

    return False


# ==========================================
# HOME
# ==========================================

@app.get("/")
def home():

    return {

        "message":
            "Traveller App is running!"

    }


# ==========================================
# SIGNUP
# ==========================================

@app.post("/signup")
def signup(

    data: SignupRequest,

    db: Session = Depends(get_db)

):

    existing_user = (

        db.query(User)

        .filter(
            User.mobile_number
            == data.mobile_number
        )

        .first()

    )

    if existing_user:

        raise HTTPException(

            status_code=400,

            detail="Mobile number already registered"

        )

    hashed_password = password_hash.hash(
        data.password
    )

    # ======================================
    # NORMAL PUBLIC ACCOUNT
    # ======================================
    #
    # No customer/traveller selection is
    # required during signup.
    #
    # Everyone creates a normal user account.
    #
    new_user = User(

        name=data.name,

        mobile_number=data.mobile_number,

        password_hash=hashed_password,

        role="customer",

        account_locked=False

    )

    db.add(new_user)

    db.commit()

    db.refresh(new_user)

    return {

        "message":
            "Account created successfully",

        "user_id":
            new_user.id,

        "role":
            new_user.role

    }


# ==========================================
# LOGIN
# ==========================================

@app.post("/login")
def login(

    data: LoginRequest,

    db: Session = Depends(get_db)

):

    user = (

        db.query(User)

        .filter(

            User.mobile_number
            == data.mobile_number

        )

        .first()

    )

    if not user:

        raise HTTPException(

            status_code=401,

            detail="Invalid mobile number or password"

        )

    if not password_hash.verify(

        data.password,

        user.password_hash

    ):

        raise HTTPException(

            status_code=401,

            detail="Invalid mobile number or password"

        )

    # ======================================
    # UPDATE TRAVELLER LOCK IF NEEDED
    # ======================================
    #
    # Existing users that are acting as
    # travellers are still protected by the
    # payment lock.
    #
    if user.account_locked:

        user = update_traveller_lock(

            user.id,

            db

        )

    return {

        "message":
            "Login successful",

        "user_id":
            user.id,

        "name":
            user.name,

        "role":
            user.role,

        "account_locked":
            user.account_locked

    }


# ==========================================
# CREATE DELIVERY REQUEST
# ==========================================

@app.post("/requests")
def create_request(

    data: DeliveryRequestCreate,

    db: Session = Depends(get_db)

):

    customer = (

        db.query(User)

        .filter(

            User.id
            == data.customer_id

        )

        .first()

    )

    if not customer:

        raise HTTPException(

            status_code=404,

            detail="User not found"

        )

    # ======================================
    # GLOBAL LOCK
    # ======================================

    check_global_request_lock(

        data.customer_id,

        db

    )

    # ======================================
    # IF THIS USER HAS A TRAVELLER PAYMENT
    # LOCK, PREVENT NEW REQUEST CREATION.
    #
    # No role check is required here.
    #
    # ======================================

    if customer.account_locked:

        check_traveller_account_lock(

            data.customer_id,

            db

        )

    # ======================================
    # PAYMENT LOCK
    # ======================================

    if customer_has_pending_payment(

        data.customer_id,

        db

    ):

        raise HTTPException(

            status_code=400,

            detail=(
                "Complete the payment "
                "confirmation first before "
                "creating another request."
            )

        )

    # ======================================
    # CHECK REQUEST TYPE
    # ======================================

    if data.request_type not in [

        "object",

        "pickup"

    ]:

        raise HTTPException(

            status_code=400,

            detail="Invalid request type"

        )

    # ======================================
    # OBJECT REQUEST
    # ======================================

    if data.request_type == "object":

        if not data.object_name:

            raise HTTPException(
                status_code=400,
                detail="Object name is required"
            )

        if not data.object_state:

            raise HTTPException(
                status_code=400,
                detail="State is required"
            )

        if not data.object_district:

            raise HTTPException(
                status_code=400,
                detail="District is required"
            )

        if not data.object_area:

            raise HTTPException(
                status_code=400,
                detail="Area is required"
            )

        if not data.object_vehicle_type:

            raise HTTPException(
                status_code=400,
                detail="Vehicle type is required"
            )

        if data.object_vehicle_type not in [

            "bike",
            "car",
            "small_truck",
            "walkable"

        ]:

            raise HTTPException(
                status_code=400,
                detail="Invalid vehicle type"
            )

    # ======================================
    # PICKUP REQUEST
    # ======================================

    if data.request_type == "pickup":

        if not data.pickup_state:

            raise HTTPException(
                status_code=400,
                detail="Pickup state is required"
            )

        if not data.pickup_district:

            raise HTTPException(
                status_code=400,
                detail="Pickup district is required"
            )

        if not data.pickup_area:

            raise HTTPException(
                status_code=400,
                detail="Pickup area is required"
            )

        if not data.drop_state:

            raise HTTPException(
                status_code=400,
                detail="Drop state is required"
            )

        if not data.drop_district:

            raise HTTPException(
                status_code=400,
                detail="Drop district is required"
            )

        if not data.drop_area:

            raise HTTPException(
                status_code=400,
                detail="Drop area is required"
            )

        if not data.pickup_vehicle_type:

            raise HTTPException(
                status_code=400,
                detail="Vehicle type is required"
            )

        if data.pickup_vehicle_type not in [

            "bike",
            "car",
            "small_truck",
            "walkable"

        ]:

            raise HTTPException(
                status_code=400,
                detail="Invalid vehicle type"
            )

    # ======================================
    # CREATE REQUEST
    # ======================================

    new_request = DeliveryRequest(

        customer_id=data.customer_id,

        request_type=data.request_type,

        object_name=data.object_name,

        object_state=data.object_state,

        object_district=data.object_district,

        object_area=data.object_area,

        object_vehicle_type=data.object_vehicle_type,

        pickup_state=data.pickup_state,

        pickup_district=data.pickup_district,

        pickup_area=data.pickup_area,

        drop_state=data.drop_state,

        drop_district=data.drop_district,

        drop_area=data.drop_area,

        pickup_vehicle_type=data.pickup_vehicle_type,

        status="pending",

        distance_km=None,

        delivery_amount=None,

        platform_amount=None,

        traveller_amount=None,

        distance_finalized=False,

        customer_payment_confirmed=False,

        traveller_payment_confirmed=False,

        customer_paid_amount=None,

        payment_status="pending",

        platform_payment_verified=False,

        platform_payment_verified_at=None,

        platform_payment_verified_by=None

    )

    db.add(new_request)

    db.commit()

    db.refresh(new_request)

    return {

        "message":
            "Request created successfully",

        "request_id":
            new_request.id,

        "customer_id":
            new_request.customer_id,

        "status":
            new_request.status,

        "distance_finalized":
            new_request.distance_finalized,

        "customer_payment_confirmed":
            new_request.customer_payment_confirmed,

        "traveller_payment_confirmed":
            new_request.traveller_payment_confirmed,

        "customer_paid_amount":
            new_request.customer_paid_amount,

        "payment_status":
            new_request.payment_status,

        "platform_payment_verified":
            new_request.platform_payment_verified

    }


# ==========================================
# DYNAMIC PRICE CALCULATOR
# ==========================================
#
# SAME calculator can be used on:
#
# Customer page
# Traveller page
#
# Example:
#
# 5 km
# Delivery = ₹23
# Platform = ₹3
# Traveller = ₹20
#
# 10 km
# Delivery = ₹43
# Platform = ₹4.30
# Traveller = ₹38.70
#
# ==========================================

@app.post("/calculate-price")
def calculate_price(

    data: PriceCalculationRequest

):

    return {

        "message":
            "Price calculated successfully",

        **calculate_trip_price(
            data.distance_km
        )

    }


# ==========================================
# FINALIZE DISTANCE
# ==========================================
#
# Only the assigned traveller can finalize.
#
# IMPORTANT:
#
# The finalized calculator amount is NOT
# directly used for the final platform lock.
#
# At completion, the actual customer-paid
# amount determines platform_amount.
#
# ==========================================

@app.post(
    "/requests/{request_id}/finalize-distance"
)
def finalize_distance(

    request_id: int,

    data: FinalizeDistanceRequest,

    db: Session = Depends(get_db)

):

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(
            DeliveryRequest.id
            == request_id
        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail=(
                "Distance can only be "
                "finalized after the request "
                "has been accepted."
            )

        )

    if data.user_id != delivery_request.traveller_id:

        raise HTTPException(

            status_code=403,

            detail=(
                "Only the assigned traveller "
                "can finalize the distance."
            )

        )

    # ======================================
    # CHECK TRAVELLER PAYMENT LOCK
    # ======================================

    check_traveller_account_lock(

        data.user_id,

        db

    )

    if delivery_request.distance_finalized:

        raise HTTPException(

            status_code=400,

            detail=(
                "Distance has already been "
                "finalized and cannot be changed."
            )

        )

    price = calculate_trip_price(
        data.distance_km
    )

    delivery_request.distance_km = (
        price["distance_km"]
    )

    delivery_request.delivery_amount = (
        price["delivery_amount"]
    )

    # ======================================
    # THESE ARE THE CALCULATOR VALUES.
    #
    # Final platform payment will be
    # recalculated from customer_paid_amount
    # when the customer completes.
    #
    # ======================================

    delivery_request.platform_amount = (
        price["platform_amount"]
    )

    delivery_request.traveller_amount = (
        price["traveller_amount"]
    )

    delivery_request.distance_finalized = True

    db.commit()

    db.refresh(delivery_request)

    return {

        "message":
            "Distance and pricing finalized successfully",

        "request_id":
            delivery_request.id,

        "distance_km":
            delivery_request.distance_km,

        "delivery_amount":
            delivery_request.delivery_amount,

        "platform_amount":
            delivery_request.platform_amount,

        "traveller_amount":
            delivery_request.traveller_amount,

        "distance_finalized":
            delivery_request.distance_finalized

    }


# ==========================================
# GET FINALIZED PRICE
# ==========================================

@app.get(
    "/requests/{request_id}/price"
)
def get_request_price(

    request_id: int,

    user_id: int,

    db: Session = Depends(get_db)

):

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if (

        user_id
        != delivery_request.customer_id

        and

        user_id
        != delivery_request.traveller_id

    ):

        raise HTTPException(

            status_code=403,

            detail="You are not part of this request"

        )

    if not delivery_request.distance_finalized:

        return {

            "request_id":
                delivery_request.id,

            "distance_finalized":
                False,

            "distance_km":
                None,

            "delivery_amount":
                None,

            "platform_amount":
                None,

            "traveller_amount":
                None

        }

    return {

        "request_id":
            delivery_request.id,

        "distance_finalized":
            True,

        "distance_km":
            delivery_request.distance_km,

        "delivery_amount":
            delivery_request.delivery_amount,

        "platform_amount":
            delivery_request.platform_amount,

        "traveller_amount":
            delivery_request.traveller_amount

    }


# ==========================================
# GET PENDING REQUESTS
# ==========================================

@app.get("/requests")
def get_requests(

    district: str | None = None,

    area: str | None = None,

    state: str | None = None,

    db: Session = Depends(get_db)

):

    query = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.status
            == "pending"

        )

    )

    if state:

        query = query.filter(

            (

                (

                    DeliveryRequest.request_type
                    == "object"

                )

                &

                (

                    DeliveryRequest.object_state
                    == state

                )

            )

            |

            (

                (

                    DeliveryRequest.request_type
                    == "pickup"

                )

                &

                (

                    DeliveryRequest.pickup_state
                    == state

                )

            )

        )

    if district:

        query = query.filter(

            (

                (

                    DeliveryRequest.request_type
                    == "object"

                )

                &

                (

                    DeliveryRequest.object_district
                    == district

                )

            )

            |

            (

                (

                    DeliveryRequest.request_type
                    == "pickup"

                )

                &

                (

                    DeliveryRequest.pickup_district
                    == district

                )

            )

        )

    if area:

        query = query.filter(

            (

                (

                    DeliveryRequest.request_type
                    == "object"

                )

                &

                (

                    DeliveryRequest.object_area
                    == area

                )

            )

            |

            (

                (

                    DeliveryRequest.request_type
                    == "pickup"

                )

                &

                (

                    DeliveryRequest.pickup_area
                    == area

                )

            )

        )

    return query.all()


# ==========================================
# ACCEPT REQUEST
# ==========================================
#
# IMPORTANT:
#
# NO ROLE CHECK HERE.
#
# Any normal registered user can accept
# a request and become the traveller for
# that request.
#
# This removes:
#
# "Only a traveller can accept requests"
#
# ==========================================

@app.post(
    "/requests/{request_id}/accept"
)
def accept_request(

    request_id: int,

    data: AcceptRequest,

    db: Session = Depends(get_db)

):

    traveller = (

        db.query(User)

        .filter(
            User.id
            == data.traveller_id
        )

        .first()

    )

    if not traveller:

        raise HTTPException(

            status_code=404,

            detail="User not found"

        )

    # ======================================
    # PAYMENT LOCK
    # ======================================

    check_traveller_account_lock(

        data.traveller_id,

        db

    )

    # ======================================
    # GLOBAL LOCK
    # ======================================

    check_global_request_lock(

        data.traveller_id,

        db

    )

    # ======================================
    # PAYMENT LOCK
    # ======================================

    if traveller_has_pending_payment(

        data.traveller_id,

        db

    ):

        raise HTTPException(

            status_code=400,

            detail=(
                "Complete the payment "
                "confirmation first before "
                "accepting another request."
            )

        )

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if delivery_request.status != "pending":

        raise HTTPException(

            status_code=400,

            detail="Request has already been accepted"

        )

    if (

        delivery_request.customer_id
        == data.traveller_id

    ):

        raise HTTPException(

            status_code=400,

            detail="You cannot accept your own request"

        )

    # ======================================
    # ACCEPT
    # ======================================

    delivery_request.traveller_id = (
        data.traveller_id
    )

    delivery_request.status = "accepted"

    # ======================================
    # RESET PRICING
    # ======================================

    delivery_request.distance_km = None

    delivery_request.delivery_amount = None

    delivery_request.platform_amount = None

    delivery_request.traveller_amount = None

    delivery_request.distance_finalized = False

    # ======================================
    # RESET PAYMENT
    # ======================================

    delivery_request.customer_payment_confirmed = False

    delivery_request.traveller_payment_confirmed = False

    delivery_request.payment_status = "pending"

    delivery_request.customer_paid_amount = None

    # ======================================
    # RESET ADMIN PLATFORM PAYMENT
    # ======================================

    delivery_request.platform_payment_verified = False

    delivery_request.platform_payment_verified_at = None

    delivery_request.platform_payment_verified_by = None

    db.commit()

    db.refresh(delivery_request)

    return {

        "message":
            "Request accepted successfully",

        "request_id":
            delivery_request.id,

        "traveller_id":
            delivery_request.traveller_id,

        "status":
            delivery_request.status,

        "distance_finalized":
            delivery_request.distance_finalized,

        "customer_payment_confirmed":
            delivery_request.customer_payment_confirmed,

        "traveller_payment_confirmed":
            delivery_request.traveller_payment_confirmed,

        "customer_paid_amount":
            delivery_request.customer_paid_amount,

        "payment_status":
            delivery_request.payment_status,

        "platform_payment_verified":
            delivery_request.platform_payment_verified

    }


# ==========================================
# TRAVELLER ACCEPTED REQUESTS
# ==========================================

@app.get(
    "/requests/traveller/{traveller_id}"
)
def get_traveller_requests(

    traveller_id: int,

    db: Session = Depends(get_db)

):

    traveller = (

        db.query(User)

        .filter(
            User.id == traveller_id
        )

        .first()

    )

    if not traveller:

        raise HTTPException(

            status_code=404,

            detail="User not found"

        )

    # ======================================
    # UPDATE LOCK
    # ======================================

    traveller = update_traveller_lock(

        traveller_id,

        db

    )

    requests = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.traveller_id
            == traveller_id

        )

        .all()

    )

    result = []

    for request in requests:

        customer = (

            db.query(User)

            .filter(

                User.id
                == request.customer_id

            )

            .first()

        )

        result.append({

            "id":
                request.id,

            "request_type":
                request.request_type,

            "status":
                request.status,

            "customer_id":
                request.customer_id,

            "customer_name":
                customer.name
                if customer
                else "Unknown",

            "customer_mobile":
                customer.mobile_number
                if customer
                else None,

            "distance_km":
                request.distance_km,

            "delivery_amount":
                request.delivery_amount,

            "platform_amount":
                request.platform_amount,

            "traveller_amount":
                request.traveller_amount,

            "distance_finalized":
                request.distance_finalized,

            "customer_payment_confirmed":
                request.customer_payment_confirmed,

            "traveller_payment_confirmed":
                request.traveller_payment_confirmed,

            "customer_paid_amount":
                request.customer_paid_amount,

            "payment_status":
                request.payment_status,

            "payment_fully_confirmed":
                is_payment_confirmed(request),

            "platform_payment_verified":
                request.platform_payment_verified,

            "platform_payment_verified_at":
                request.platform_payment_verified_at,

            "account_locked":
                traveller.account_locked

        })

    return result


# ==========================================
# TRAVELLER PAYMENT CONFIRMATION
# ==========================================

@app.post(
    "/requests/{request_id}/traveller-payment"
)
@app.post(
    "/requests/{request_id}/payment/traveller"
)
def traveller_payment_received(

    request_id: int,

    user_id: int,

    db: Session = Depends(get_db)

):

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if (

        delivery_request.traveller_id
        != user_id

    ):

        raise HTTPException(

            status_code=403,

            detail=(
                "Only the assigned traveller "
                "can confirm payment"
            )

        )

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not active"

        )

    delivery_request.traveller_payment_confirmed = True

    if (

        delivery_request.customer_payment_confirmed

        and

        delivery_request.traveller_payment_confirmed

    ):

        delivery_request.payment_status = "confirmed"

    else:

        delivery_request.payment_status = "pending"

    db.commit()

    db.refresh(delivery_request)

    return {

        "message":
            "Payment received confirmation recorded",

        "request_id":
            delivery_request.id,

        "traveller_payment_confirmed":
            delivery_request.traveller_payment_confirmed,

        "customer_payment_confirmed":
            delivery_request.customer_payment_confirmed,

        "customer_paid_amount":
            delivery_request.customer_paid_amount,

        "payment_status":
            delivery_request.payment_status,

        "payment_fully_confirmed":
            is_payment_confirmed(
                delivery_request
            )

    }


# ==========================================
# CUSTOMER PAYMENT CONFIRMATION
# ==========================================

@app.post(
    "/requests/{request_id}/customer-payment"
)
@app.post(
    "/requests/{request_id}/payment/customer"
)
def customer_payment_sent(

    request_id: int,

    user_id: int,

    db: Session = Depends(get_db)

):

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if (

        delivery_request.customer_id
        != user_id

    ):

        raise HTTPException(

            status_code=403,

            detail=(
                "Only the customer can "
                "confirm payment"
            )

        )

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not active"

        )

    delivery_request.customer_payment_confirmed = True

    if (

        delivery_request.customer_payment_confirmed

        and

        delivery_request.traveller_payment_confirmed

    ):

        delivery_request.payment_status = "confirmed"

    else:

        delivery_request.payment_status = "pending"

    db.commit()

    db.refresh(delivery_request)

    return {

        "message":
            "Customer payment confirmation recorded",

        "request_id":
            delivery_request.id,

        "customer_payment_confirmed":
            delivery_request.customer_payment_confirmed,

        "traveller_payment_confirmed":
            delivery_request.traveller_payment_confirmed,

        "customer_paid_amount":
            delivery_request.customer_paid_amount,

        "payment_status":
            delivery_request.payment_status,

        "payment_fully_confirmed":
            is_payment_confirmed(
                delivery_request
            )

    }


# ==========================================
# CUSTOMER REQUEST TRACKING
# ==========================================

@app.get(
    "/requests/customer/{customer_id}"
)
def get_customer_requests(

    customer_id: int,

    db: Session = Depends(get_db)

):

    customer = (

        db.query(User)

        .filter(
            User.id == customer_id
        )

        .first()

    )

    if not customer:

        raise HTTPException(

            status_code=404,

            detail="User not found"

        )

    requests = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.customer_id
            == customer_id

        )

        .order_by(

            DeliveryRequest.id.desc()

        )

        .all()

    )

    result = []

    for request in requests:

        traveller_name = None

        traveller_mobile = None

        if request.traveller_id:

            traveller = (

                db.query(User)

                .filter(

                    User.id
                    == request.traveller_id

                )

                .first()

            )

            if traveller:

                traveller_name = (
                    traveller.name
                )

                traveller_mobile = (
                    traveller.mobile_number
                )

        request_data = {

            "id":
                request.id,

            "customer_id":
                request.customer_id,

            "request_type":
                request.request_type,

            "status":
                request.status,

            "traveller_id":
                request.traveller_id,

            "traveller_name":
                traveller_name,

            "traveller_mobile":
                traveller_mobile,

            "object_name":
                request.object_name,

            "object_state":
                request.object_state,

            "object_district":
                request.object_district,

            "object_area":
                request.object_area,

            "object_vehicle_type":
                request.object_vehicle_type,

            "pickup_state":
                request.pickup_state,

            "pickup_district":
                request.pickup_district,

            "pickup_area":
                request.pickup_area,

            "drop_state":
                request.drop_state,

            "drop_district":
                request.drop_district,

            "drop_area":
                request.drop_area,

            "pickup_vehicle_type":
                request.pickup_vehicle_type,

            "distance_km":
                request.distance_km,

            "delivery_amount":
                request.delivery_amount,

            "platform_amount":
                request.platform_amount,

            "traveller_amount":
                request.traveller_amount,

            "distance_finalized":
                request.distance_finalized,

            "customer_payment_confirmed":
                request.customer_payment_confirmed,

            "traveller_payment_confirmed":
                request.traveller_payment_confirmed,

            "customer_paid_amount":
                request.customer_paid_amount,

            "payment_status":
                request.payment_status,

            "payment_fully_confirmed":
                is_payment_confirmed(request),

            "platform_payment_verified":
                request.platform_payment_verified,

            "platform_payment_verified_at":
                request.platform_payment_verified_at

        }

        result.append(request_data)

    return result


# ==========================================
# SINGLE REQUEST STATUS
# ==========================================

@app.get(
    "/requests/{request_id}/status"
)
def get_request_status(

    request_id: int,

    user_id: int,

    db: Session = Depends(get_db)

):

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if (

        user_id
        != delivery_request.customer_id

        and

        user_id
        != delivery_request.traveller_id

    ):

        raise HTTPException(

            status_code=403,

            detail="You are not part of this request"

        )

    traveller_name = None

    traveller_mobile = None

    if delivery_request.traveller_id:

        traveller = (

            db.query(User)

            .filter(

                User.id
                == delivery_request.traveller_id

            )

            .first()

        )

        if traveller:

            traveller_name = (
                traveller.name
            )

            traveller_mobile = (
                traveller.mobile_number
            )

    return {

        "request_id":
            delivery_request.id,

        "status":
            delivery_request.status,

        "request_type":
            delivery_request.request_type,

        "traveller_id":
            delivery_request.traveller_id,

        "traveller_name":
            traveller_name,

        "traveller_mobile":
            traveller_mobile,

        "distance_km":
            delivery_request.distance_km,

        "delivery_amount":
            delivery_request.delivery_amount,

        "platform_amount":
            delivery_request.platform_amount,

        "traveller_amount":
            delivery_request.traveller_amount,

        "distance_finalized":
            delivery_request.distance_finalized,

        "customer_payment_confirmed":
            delivery_request.customer_payment_confirmed,

        "traveller_payment_confirmed":
            delivery_request.traveller_payment_confirmed,

        "customer_paid_amount":
            delivery_request.customer_paid_amount,

        "payment_status":
            delivery_request.payment_status,

        "payment_fully_confirmed":
            is_payment_confirmed(
                delivery_request
            ),

        "platform_payment_verified":
            delivery_request.platform_payment_verified

    }


# ==========================================
# CONTACT CUSTOMER / TRAVELLER
# ==========================================

@app.get(
    "/requests/{request_id}/contact"
)
def get_contact(

    request_id: int,

    user_id: int,

    db: Session = Depends(get_db)

):

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not accepted yet"

        )

    if (

        user_id
        == delivery_request.customer_id

    ):

        contact_user_id = (
            delivery_request.traveller_id
        )

    elif (

        user_id
        == delivery_request.traveller_id

    ):

        contact_user_id = (
            delivery_request.customer_id
        )

    else:

        raise HTTPException(

            status_code=403,

            detail="You are not part of this request"

        )

    if not contact_user_id:

        raise HTTPException(

            status_code=400,

            detail="Contact is not available yet"

        )

    contact_user = (

        db.query(User)

        .filter(

            User.id
            == contact_user_id

        )

        .first()

    )

    if not contact_user:

        raise HTTPException(

            status_code=404,

            detail="Contact user not found"

        )

    return {

        "name":
            contact_user.name,

        "mobile":
            contact_user.mobile_number

    }


# ==========================================
# COMPLETE REQUEST
# ==========================================
#
# CUSTOMER COMPLETES THE REQUEST.
#
# CUSTOMER MUST ENTER ACTUAL PAID AMOUNT.
#
# IMPORTANT:
#
# platform_amount is recalculated here from
# customer_paid_amount.
#
# This is the amount the traveller owes
# the platform.
#
# ==========================================

@app.post(
    "/requests/{request_id}/complete"
)
def complete_request(

    request_id: int,

    user_id: int,

    customer_paid_amount: float,

    db: Session = Depends(get_db)

):

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    if (

        delivery_request.customer_id
        != user_id

    ):

        raise HTTPException(

            status_code=403,

            detail=(
                "Only the customer can "
                "complete this request."
            )

        )

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not active"

        )

    # ======================================
    # FINALIZED AMOUNT IS COMPULSORY
    # ======================================
    #
    # The assigned traveller MUST finalize
    # the distance and delivery amount before
    # the customer can complete the request.
    #
    # This prevents a request from being
    # completed without a finalized amount.
    #
    # ======================================

    if (
        not delivery_request.distance_finalized
        or delivery_request.delivery_amount is None
    ):

        raise HTTPException(

            status_code=400,

            detail=(
                "The traveller must finalize the "
                "distance and delivery amount before "
                "the request can be completed."
            )

        )

    if customer_paid_amount <= 0:

        raise HTTPException(

            status_code=400,

            detail=(
                "Customer paid amount must "
                "be greater than 0."
            )

        )

    if not is_payment_confirmed(

        delivery_request

    ):

        raise HTTPException(

            status_code=400,

            detail=(
                "Complete the payment "
                "confirmation first."
            )

        )

    # ======================================
    # CALCULATE FROM ACTUAL CUSTOMER PAYMENT
    # ======================================

    payment_split = calculate_actual_payment_split(
        customer_paid_amount
    )

    delivery_request.customer_paid_amount = (
        payment_split["customer_paid_amount"]
    )

    # ======================================
    # IMPORTANT
    # ======================================
    #
    # Platform amount is now based on the
    # ACTUAL CUSTOMER PAID AMOUNT.
    #
    delivery_request.platform_amount = (
        payment_split["platform_amount"]
    )

    delivery_request.traveller_amount = (
        payment_split["traveller_amount"]
    )

    # ======================================
    # COMPLETE REQUEST
    # ======================================

    delivery_request.status = "completed"

    # ======================================
    # ADMIN VERIFICATION STARTS FALSE
    # ======================================

    delivery_request.platform_payment_verified = False

    delivery_request.platform_payment_verified_at = None

    delivery_request.platform_payment_verified_by = None

    db.commit()

    db.refresh(delivery_request)

    # ======================================
    # UPDATE TRAVELLER LOCK
    # ======================================

    if delivery_request.traveller_id:

        update_traveller_lock(

            delivery_request.traveller_id,

            db

        )

    return {

        "message":
            "Request completed successfully",

        "request_id":
            delivery_request.id,

        "status":
            delivery_request.status,

        "customer_paid_amount":
            delivery_request.customer_paid_amount,

        "platform_amount":
            delivery_request.platform_amount,

        "traveller_amount":
            delivery_request.traveller_amount,

        "platform_payment_verified":
            delivery_request.platform_payment_verified

    }


# ==========================================
# ADMIN - GET TRAVELLER PAYMENT DETAILS
# ==========================================

@app.get(
    "/admin/traveller-payments"
)
def admin_get_traveller_payments(

    admin_user_id: int,

    db: Session = Depends(get_db)

):

    require_admin(

        admin_user_id,

        db

    )

    requests = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.status
            == "completed"

        )

        .filter(

            DeliveryRequest.platform_amount
            != None

        )

        .filter(

            DeliveryRequest.platform_payment_verified
            == False

        )

        .order_by(

            DeliveryRequest.id.desc()

        )

        .all()

    )

    result = []

    for request in requests:

        traveller = (

            db.query(User)

            .filter(
                User.id == request.traveller_id
            )

            .first()

        )

        customer = (

            db.query(User)

            .filter(
                User.id == request.customer_id
            )

            .first()

        )

        result.append({

            "request_id":
                request.id,

            "traveller_id":
                request.traveller_id,

            "traveller_name":
                traveller.name
                if traveller
                else "Unknown",

            "customer_id":
                request.customer_id,

            "customer_name":
                customer.name
                if customer
                else "Unknown",

            "distance_km":
                request.distance_km,

            "finalized_amount":
                request.delivery_amount,

            "customer_paid_amount":
                request.customer_paid_amount,

            "platform_amount":
                request.platform_amount,

            "traveller_amount":
                request.traveller_amount,

            "request_status":
                request.status,

            "platform_payment_verified":
                request.platform_payment_verified

        })

    return result


# ==========================================
# ADMIN - VERIFY PLATFORM PAYMENT
# ==========================================

@app.post(
    "/admin/requests/{request_id}/verify-platform-payment"
)
def admin_verify_platform_payment(

    request_id: int,

    admin_user_id: int,

    db: Session = Depends(get_db)

):

    # ======================================
    # CHECK ADMIN
    # ======================================

    require_admin(

        admin_user_id,

        db

    )

    # ======================================
    # FIND REQUEST
    # ======================================

    delivery_request = (

        db.query(DeliveryRequest)

        .filter(

            DeliveryRequest.id
            == request_id

        )

        .first()

    )

    if not delivery_request:

        raise HTTPException(

            status_code=404,

            detail="Request not found"

        )

    # ======================================
    # MUST BE COMPLETED
    # ======================================

    if delivery_request.status != "completed":

        raise HTTPException(

            status_code=400,

            detail=(
                "Platform payment can only "
                "be verified after the "
                "request is completed."
            )

        )

    # ======================================
    # MUST HAVE PLATFORM AMOUNT
    # ======================================

    if delivery_request.platform_amount is None:

        raise HTTPException(

            status_code=400,

            detail=(
                "Platform amount is not "
                "available for this request."
            )

        )

    # ======================================
    # ALREADY VERIFIED
    # ======================================

    if delivery_request.platform_payment_verified:

        raise HTTPException(

            status_code=400,

            detail=(
                "Platform payment has "
                "already been verified."
            )

        )

    # ======================================
    # VERIFY PAYMENT
    # ======================================

    delivery_request.platform_payment_verified = True

    delivery_request.platform_payment_verified_at = (
        datetime.utcnow()
    )

    delivery_request.platform_payment_verified_by = (
        admin_user_id
    )

    db.commit()

    db.refresh(delivery_request)

    # ======================================
    # UPDATE TRAVELLER LOCK
    # ======================================

    if delivery_request.traveller_id:

        traveller = update_traveller_lock(

            delivery_request.traveller_id,

            db

        )

    else:

        traveller = None

    return {

        "message":
            "Platform payment verified successfully",

        "request_id":
            delivery_request.id,

        "platform_amount":
            delivery_request.platform_amount,

        "platform_payment_verified":
            delivery_request.platform_payment_verified,

        "verified_by":
            delivery_request.platform_payment_verified_by,

        "verified_at":
            delivery_request.platform_payment_verified_at,

        "traveller_id":
            delivery_request.traveller_id,

        "traveller_account_locked":
            traveller.account_locked
            if traveller
            else None

    }


# ==========================================
# ADMIN - GET TRAVELLER OUTSTANDING SUMMARY
# ==========================================

@app.get(
    "/admin/travellers/payment-summary"
)
def admin_traveller_payment_summary(

    admin_user_id: int,

    db: Session = Depends(get_db)

):

    require_admin(

        admin_user_id,

        db

    )

    # ======================================
    # FIND USERS WHO HAVE ACTED AS TRAVELLERS
    #
    # We no longer depend on role="traveller".
    # ======================================

    traveller_ids = (

        db.query(
            DeliveryRequest.traveller_id
        )

        .filter(
            DeliveryRequest.traveller_id
            != None
        )

        .distinct()

        .all()

    )

    result = []

    for row in traveller_ids:

        traveller_id = row[0]

        traveller = (

            db.query(User)

            .filter(
                User.id == traveller_id
            )

            .first()

        )

        if not traveller:

            continue

        outstanding_requests = (

            db.query(DeliveryRequest)

            .filter(
                DeliveryRequest.traveller_id
                == traveller.id
            )

            .filter(
                DeliveryRequest.status
                == "completed"
            )

            .filter(
                DeliveryRequest.platform_amount
                != None
            )

            .filter(
                DeliveryRequest.platform_payment_verified
                == False
            )

            .all()

        )

        outstanding_amount = 0.00

        for request in outstanding_requests:

            outstanding_amount += (
                request.platform_amount or 0
            )

        outstanding_amount = round(
            outstanding_amount,
            2
        )

        # ==================================
        # KEEP ACCOUNT LOCK UPDATED
        # ==================================

        traveller = update_traveller_lock(

            traveller.id,

            db

        )

        result.append({

            "traveller_id":
                traveller.id,

            "traveller_name":
                traveller.name,

            "traveller_mobile":
                traveller.mobile_number,

            "outstanding_amount":
                outstanding_amount,

            "outstanding_requests":
                len(outstanding_requests),

            "account_locked":
                traveller.account_locked

        })

    return result


# ==========================================
# FRONTEND
# ==========================================

@app.get("/payment")
def payment_page():
    return FileResponse("frontend/payment.html")


app.mount(

    "/website",

    StaticFiles(

        directory="frontend",

        html=True

    ),

    name="website"

)