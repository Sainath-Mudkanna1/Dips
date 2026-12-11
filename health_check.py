import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app


def main():
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    client = app.test_client()
    res = client.get("/health")
    print("GET /health ->", res.status_code, res.get_json())

    for key in ["APP_NAME", "SECRET_KEY", "ADMIN_KEY", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "DATABASE_URL"]:
        val = os.getenv(key)
        status = "SET" if val else "NOT SET"
        print(f"ENV {key:20s}: {status}")


if __name__ == "__main__":
    main()
