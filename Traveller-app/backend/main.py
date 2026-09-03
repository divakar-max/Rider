from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from pydantic import BaseModel
from pwdlib import PasswordHash

from .database import engine, Base, SessionLocal
from .models import User, DeliveryRequest


# ==========================================
# DATABASE
# ==========================================

Base.metadata.create_all(bind=engine)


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
# GLOBAL LOCK
# ==========================================
#
# A user is considered LOCKED when the user
# is connected to any request which is not
# completed.
#
# This applies to BOTH:
#
# 1. Customer
# 2. Traveller
#
# Pending request  -> LOCK
# Accepted request -> LOCK
# Payment pending  -> LOCK
# Payment confirmed but not completed -> LOCK
# Completed        -> UNLOCK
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

        # ----------------------------------
        # BOTH PAYMENT CONFIRMED
        # ----------------------------------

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

        # ----------------------------------
        # PAYMENT STILL PENDING
        # ----------------------------------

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
    # ANY OTHER ACTIVE STATUS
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
    #
    # This blocks creating another request
    # if the user already has any request
    # which is not completed.
    #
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

        # PAYMENT

        customer_payment_confirmed=False,

        traveller_payment_confirmed=False,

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

        "customer_payment_confirmed":
            new_request.customer_payment_confirmed,

        "traveller_payment_confirmed":
            new_request.traveller_payment_confirmed,

        "payment_status":
            new_request.payment_status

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
    #
    # Traveller cannot accept another
    # request while already having an
    # active request.
    #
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

    # Payment starts as pending

    delivery_request.customer_payment_confirmed = False

    delivery_request.traveller_payment_confirmed = False

    delivery_request.payment_status = "pending"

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

        "customer_payment_confirmed":
            delivery_request.customer_payment_confirmed,

        "traveller_payment_confirmed":
            delivery_request.traveller_payment_confirmed,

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

            "customer_payment_confirmed":
                request.customer_payment_confirmed,

            "traveller_payment_confirmed":
                request.traveller_payment_confirmed,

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

            # PAYMENT

            "customer_payment_confirmed":
                request.customer_payment_confirmed,

            "traveller_payment_confirmed":
                request.traveller_payment_confirmed,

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

        "customer_payment_confirmed":
            delivery_request.customer_payment_confirmed,

        "traveller_payment_confirmed":
            delivery_request.traveller_payment_confirmed,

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

@app.post(
    "/requests/{request_id}/complete"
)
def complete_request(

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
    # ONLY ASSIGNED TRAVELLER
    # ======================================

    if (

        delivery_request.traveller_id
        != user_id

    ):

        raise HTTPException(

            status_code=403,

            detail=(
                "Only the assigned traveller "
                "can complete this request"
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
    # PAYMENT MUST BE COMPLETED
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
    # COMPLETE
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
            delivery_request.status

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