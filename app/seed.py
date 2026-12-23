import pandas as pd
from app.core.config import engine, SessionLocal, settings
from app.core.security import hash_password
from app.core.logger import logger
from app.models import Base, Employee

from app.core.access import map_department_to_role


def seed():
    # Validate inputs before resetting a disposable seed database.
    if not settings.DEFAULT_PASSWORD or not settings.CSV_PATH:
        raise ValueError("Seeding requires CSV_PATH and DEFAULT_PASSWORD")
    df = pd.read_csv(settings.CSV_PATH)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    created = skipped = 0
    try:
        for _, row in df.iterrows():
            try:
                role = map_department_to_role(row["department"])

                employee = Employee(
                    employee_id=row["employee_id"],
                    full_name=row["full_name"],
                    email=row["email"],
                    department=row["department"],
                    role=role,
                    manager_id=row["manager_id"],
                    salary=float(row["salary"]),
                    leave_balance=int(row["leave_balance"]),
                    leaves_taken=int(row["leaves_taken"]),
                    attendance_pct=float(row["attendance_pct"]),
                    performance_rating=int(row["performance_rating"]),
                    hashed_password=hash_password(settings.DEFAULT_PASSWORD)
                )

                db.add(employee)
                db.commit()
                created += 1

            except Exception:
                db.rollback()
                skipped += 1
                logger.warning("Skipping invalid or duplicate seed row")

    finally:
        db.close()
    print(f"Created {created} employees, skipped {skipped}")
    return created, skipped


if __name__ == "__main__":
    seed()
