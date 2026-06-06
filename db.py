import os
from dotenv import load_dotenv
from pymongo import MongoClient, ASCENDING

# ------------------------------------------------------
# Load environment variables from .env
# ------------------------------------------------------
load_dotenv()

MONGO_URI = os.getenv("MONGODB_URI")
DB_NAME = os.getenv("MONGODB_DB")

# ------------------------------------------------------
# Validate .env values
# ------------------------------------------------------
if not MONGO_URI:
    raise Exception("❌ ERROR: MONGODB_URI is missing in .env file.")

if not DB_NAME:
    raise Exception("❌ ERROR: MONGODB_DB is missing in .env file.")

# ------------------------------------------------------
# Connect to MongoDB
# ------------------------------------------------------
try:
    client = MongoClient(MONGO_URI)
    db = client[DB_NAME]

    # Test connection
    db.list_collection_names()
    print("✅ Connected to MongoDB successfully!")

except Exception as e:
    print("❌ MongoDB Connection Failed!")
    print("Reason:", e)
    raise e

# ------------------------------------------------------
# Collections
# ------------------------------------------------------
employees_collection = db["employees"]
tasks_collection = db["tasks"]
admin_collection = db["admins"]
attendance_collection = db["attendance"]   # ✅ THIS LINE MUST EXIST
resume_collection = db["resumes"]
activity_collection = db["activities"]
# ------------------------------------------------------
# Create useful indexes (recommended)
# ------------------------------------------------------
employees_collection.create_index([("email", ASCENDING)], unique=True)
tasks_collection.create_index([("assigned_to_id", ASCENDING)])
tasks_collection.create_index([("created_at", ASCENDING)])
tasks_collection.create_index([("deadline", ASCENDING)])
attendance_collection.create_index([("employee_id", ASCENDING)])
print("📌 Indexes ensured for collections: employees, tasks")
