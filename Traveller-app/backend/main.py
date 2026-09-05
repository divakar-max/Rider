from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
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

def add_missing_pricing_columns():

    inspector = inspect(engine)

    existing_columns = [
        column["name"]
        for column in inspector.get_columns(
            "delivery_requests"
        )
    ]

    columns_to_add = {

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
            "ADD COLUMN customer_paid_amount FLOAT"

    }

    with engine.begin() as connection:

        for column_name, sql in columns_to_add.items():

            if column_name not in existing_columns:

                connection.execute(
                    text(sql)
                )


add_missing_pricing_columns()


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
# PRICING CALCULATION
# ==========================================
#
# This function ONLY calculates the amount.
#
# It does NOT save anything to the database.
#
# Pricing:
#
# 0 - 3 km
#     ₹15
#
# Above 3 km
#     ₹15 + ₹4 × additional km
#
# Platform:
#     10%
#     Minimum ₹3
#
# Traveller:
#     Delivery amount - platform amount
#
# ==========================================

def calculate_trip_price(
    distance_km: float
):

    # ======================================
    # VALIDATE DISTANCE
    # ======================================

    if distance_km <= 0:

        raise HTTPException(

            status_code=400,

            detail="Distance must be greater than 0 km"

        )

    # ======================================
    # FIRST 3 KM
    # ======================================

    if distance_km <= 3:

        delivery_amount = 15.00

    # ======================================
    # ABOVE 3 KM
    # ======================================

    else:

        additional_distance = (
            distance_km - 3
        )

        delivery_amount = (
            15
            +
            (additional_distance * 4)
        )

    # ======================================
    # PLATFORM FEE
    # ======================================

    platform_amount = (
        delivery_amount * 0.10
    )

    # Minimum platform fee = ₹3

    if platform_amount < 3:

        platform_amount = 3.00

    # ======================================
    # TRAVELLER AMOUNT
    # ======================================

    traveller_amount = (
        delivery_amount
        -
        platform_amount
    )

    # ======================================
    # ROUND VALUES
    # ======================================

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
# GLOBAL LOCK
# ==========================================
#
# A user is locked only when they are already
# connected to a request which is not completed.
#
# Distance finalization has NOTHING to do
# with this lock.
#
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

        .first()

    )

    return active_request


# ==========================================
# GLOBAL LOCK CHECK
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

    # ======================================
    # PENDING REQUEST
    # ======================================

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

    # ======================================
    # ACCEPTED REQUEST
    # ======================================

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

    # ======================================
    # OTHER ACTIVE STATUS
    # ======================================

    raise HTTPException(

        status_code=400,

        detail=(
            "You already have an active "
            "request. Complete it before "
            "creating or accepting another request."
        )

    )


# ==========================================
# CHECK PENDING PAYMENT FOR CUSTOMER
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

        .all()

    )

    for request in requests:

        if not is_payment_confirmed(
            request
        ):

            return True

    return False


# ==========================================
# CHECK PENDING PAYMENT FOR TRAVELLER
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

    new_user = User(

        name=data.name,

        mobile_number=data.mobile_number,

        password_hash=hashed_password

    )

    db.add(new_user)

    db.commit()

    db.refresh(new_user)

    return {

        "message":
            "Account created successfully",

        "user_id":
            new_user.id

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

    return {

        "message":
            "Login successful",

        "user_id":
            user.id,

        "name":
            user.name

    }


# ==========================================
# CREATE DELIVERY REQUEST
# ==========================================

@app.post("/requests")
def create_request(

    data: DeliveryRequestCreate,

    db: Session = Depends(get_db)

):

    # ======================================
    # CHECK USER
    # ======================================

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

            detail="Customer not found"

        )

    # ======================================
    # GLOBAL LOCK
    # ======================================

    check_global_request_lock(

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

        # OBJECT

        object_name=data.object_name,

        object_state=data.object_state,

        object_district=data.object_district,

        object_area=data.object_area,

        object_vehicle_type=data.object_vehicle_type,

        # PICKUP

        pickup_state=data.pickup_state,

        pickup_district=data.pickup_district,

        pickup_area=data.pickup_area,

        # DROP

        drop_state=data.drop_state,

        drop_district=data.drop_district,

        drop_area=data.drop_area,

        # VEHICLE

        pickup_vehicle_type=data.pickup_vehicle_type,

        # STATUS

        status="pending",

        # PRICING

        distance_km=None,

        delivery_amount=None,

        platform_amount=None,

        traveller_amount=None,

        distance_finalized=False,

        # PAYMENT

        customer_payment_confirmed=False,

        traveller_payment_confirmed=False,

        customer_paid_amount=None,

        payment_status="pending"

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
            new_request.payment_status

    }


# ==========================================
# DYNAMIC PRICE CALCULATOR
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
# ONLY THE ASSIGNED TRAVELLER CAN FINALIZE.
#
# Customer CANNOT finalize.
#
# Finalization is OPTIONAL for continuing
# the request.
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
    # REQUEST MUST BE ACCEPTED
    # ======================================

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail=(
                "Distance can only be "
                "finalized after the request "
                "has been accepted."
            )

        )

    # ======================================
    # ONLY ASSIGNED TRAVELLER
    # ======================================

    if data.user_id != delivery_request.traveller_id:

        raise HTTPException(

            status_code=403,

            detail=(
                "Only the assigned traveller "
                "can finalize the distance."
            )

        )

    # ======================================
    # CHECK IF ALREADY FINALIZED
    # ======================================

    if delivery_request.distance_finalized:

        raise HTTPException(

            status_code=400,

            detail=(
                "Distance has already been "
                "finalized and cannot be changed."
            )

        )

    # ======================================
    # CALCULATE FINAL PRICE
    # ======================================

    price = calculate_trip_price(
        data.distance_km
    )

    # ======================================
    # SAVE FINALIZED VALUES
    # ======================================

    delivery_request.distance_km = (
        price["distance_km"]
    )

    delivery_request.delivery_amount = (
        price["delivery_amount"]
    )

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

    # ======================================
    # SECURITY
    # ======================================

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

    # ======================================
    # NOT FINALIZED
    # ======================================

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

    # ======================================
    # RETURN FINALIZED PRICE
    # ======================================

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

    # ======================================
    # STATE FILTER
    # ======================================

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

    # ======================================
    # DISTRICT FILTER
    # ======================================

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

    # ======================================
    # AREA FILTER
    # ======================================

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

@app.post(
    "/requests/{request_id}/accept"
)
def accept_request(

    request_id: int,

    data: AcceptRequest,

    db: Session = Depends(get_db)

):

    # ======================================
    # CHECK TRAVELLER
    # ======================================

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

            detail="Traveller not found"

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
    # CHECK STATUS
    # ======================================

    if delivery_request.status != "pending":

        raise HTTPException(

            status_code=400,

            detail="Request has already been accepted"

        )

    # ======================================
    # PREVENT SELF ACCEPT
    # ======================================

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

    # ======================================
    # RESET CUSTOMER PAID AMOUNT
    # ======================================

    delivery_request.customer_paid_amount = None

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
            delivery_request.payment_status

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

            # PRICING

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

            # PAYMENT

            "customer_payment_confirmed":
                request.customer_payment_confirmed,

            "traveller_payment_confirmed":
                request.traveller_payment_confirmed,

            "customer_paid_amount":
                request.customer_paid_amount,

            "payment_status":
                request.payment_status,

            "payment_fully_confirmed":
                is_payment_confirmed(request)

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
    # CHECK TRAVELLER
    # ======================================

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

    # ======================================
    # CHECK REQUEST STATUS
    # ======================================

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not active"

        )

    # ======================================
    # CONFIRM TRAVELLER PAYMENT
    # ======================================

    delivery_request.traveller_payment_confirmed = True

    # ======================================
    # CHECK BOTH PAYMENTS
    # ======================================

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
    # CHECK CUSTOMER
    # ======================================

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

    # ======================================
    # CHECK REQUEST STATUS
    # ======================================

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not active"

        )

    # ======================================
    # CONFIRM CUSTOMER PAYMENT
    # ======================================

    delivery_request.customer_payment_confirmed = True

    # ======================================
    # CHECK BOTH PAYMENTS
    # ======================================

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

    # ======================================
    # CHECK CUSTOMER
    # ======================================

    customer = (

        db.query(User)

        .filter(

            User.id
            == customer_id

        )

        .first()

    )

    if not customer:

        raise HTTPException(

            status_code=404,

            detail="Customer not found"

        )

    # ======================================
    # GET CUSTOMER REQUESTS
    # ======================================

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

        # ==================================
        # IF ACCEPTED
        # ==================================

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

        # ==================================
        # REQUEST DATA
        # ==================================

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

            # OBJECT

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

            # PICKUP

            "pickup_state":
                request.pickup_state,

            "pickup_district":
                request.pickup_district,

            "pickup_area":
                request.pickup_area,

            # DROP

            "drop_state":
                request.drop_state,

            "drop_district":
                request.drop_district,

            "drop_area":
                request.drop_area,

            "pickup_vehicle_type":
                request.pickup_vehicle_type,

            # PRICING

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

            # PAYMENT

            "customer_payment_confirmed":
                request.customer_payment_confirmed,

            "traveller_payment_confirmed":
                request.traveller_payment_confirmed,

            # CUSTOMER PAID AMOUNT

            "customer_paid_amount":
                request.customer_paid_amount,

            "payment_status":
                request.payment_status,

            "payment_fully_confirmed":
                is_payment_confirmed(request)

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
    # SECURITY
    # ======================================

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

    # ======================================
    # TRAVELLER DETAILS
    # ======================================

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

        # PRICING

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

        # PAYMENT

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
    # MUST BE ACCEPTED
    # ======================================

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not accepted yet"

        )

    # ======================================
    # CHECK USER
    # ======================================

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

    # ======================================
    # CHECK CONTACT
    # ======================================

    if not contact_user_id:

        raise HTTPException(

            status_code=400,

            detail="Contact is not available yet"

        )

    # ======================================
    # GET CONTACT USER
    # ======================================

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

    # ======================================
    # RETURN CONTACT
    # ======================================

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
# IMPORTANT:
#
# CUSTOMER NOW COMPLETES THE REQUEST.
#
# Before completing:
#
# 1. Customer must enter the actual
#    amount paid.
#
# 2. Both customer and traveller
#    payment confirmations must
#    be completed.
#
# Distance finalization is NOT required.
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
    # ONLY CUSTOMER CAN COMPLETE
    # ======================================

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

    # ======================================
    # CHECK STATUS
    # ======================================

    if delivery_request.status != "accepted":

        raise HTTPException(

            status_code=400,

            detail="Request is not active"

        )

    # ======================================
    # VALIDATE CUSTOMER PAID AMOUNT
    # ======================================

    if customer_paid_amount <= 0:

        raise HTTPException(

            status_code=400,

            detail=(
                "Customer paid amount must "
                "be greater than 0."
            )

        )

    # ======================================
    # PAYMENT MUST BE CONFIRMED
    # ======================================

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
    # SAVE CUSTOMER PAID AMOUNT
    # ======================================

    delivery_request.customer_paid_amount = round(
        customer_paid_amount,
        2
    )

    # ======================================
    # COMPLETE REQUEST
    # ======================================

    delivery_request.status = "completed"

    db.commit()

    db.refresh(delivery_request)

    return {

        "message":
            "Request completed successfully",

        "request_id":
            delivery_request.id,

        "status":
            delivery_request.status,

        "customer_paid_amount":
            delivery_request.customer_paid_amount

    }


# ==========================================
# FRONTEND
# ==========================================

app.mount(

    "/website",

    StaticFiles(

        directory="frontend",

        html=True

    ),

    name="website"

)