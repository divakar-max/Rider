from pwdlib import PasswordHash

from .database import SessionLocal
from .models import User


# ==========================================
# PASSWORD HASH
# ==========================================

password_hash = PasswordHash.recommended()


# ==========================================
# CREATE ADMIN
# ==========================================

def create_admin():

    db = SessionLocal()

    try:

        print()
        print("==========================================")
        print("        TRAVELLER APP ADMIN SETUP")
        print("==========================================")
        print()

        name = input(
            "Enter admin name: "
        ).strip()

        mobile_number = input(
            "Enter admin mobile number: "
        ).strip()

        password = input(
            "Enter admin password: "
        )

        # ======================================
        # VALIDATION
        # ======================================

        if not name:

            print("Admin name is required.")
            return

        if not mobile_number:

            print("Admin mobile number is required.")
            return

        if not password:

            print("Admin password is required.")
            return

        # ======================================
        # CHECK EXISTING USER
        # ======================================

        existing_user = (

            db.query(User)

            .filter(
                User.mobile_number
                == mobile_number
            )

            .first()

        )

        if existing_user:

            print()
            print(
                "A user with this mobile number "
                "already exists."
            )

            print(
                f"Existing user ID: {existing_user.id}"
            )

            print(
                f"Existing role: {existing_user.role}"
            )

            print()

            return

        # ======================================
        # HASH PASSWORD
        # ======================================

        hashed_password = password_hash.hash(
            password
        )

        # ======================================
        # CREATE ADMIN
        # ======================================

        admin = User(

            name=name,

            mobile_number=mobile_number,

            password_hash=hashed_password,

            role="admin",

            account_locked=False

        )

        db.add(admin)

        db.commit()

        db.refresh(admin)

        print()
        print("==========================================")
        print("       ADMIN CREATED SUCCESSFULLY")
        print("==========================================")
        print()
        print(f"Admin ID : {admin.id}")
        print(f"Name     : {admin.name}")
        print(f"Mobile   : {admin.mobile_number}")
        print(f"Role     : {admin.role}")
        print()
        print(
            "You can now use this mobile number "
            "and password for Admin login."
        )
        print()

    finally:

        db.close()


if __name__ == "__main__":

    create_admin()