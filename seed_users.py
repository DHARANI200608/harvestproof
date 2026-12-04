from database import init_db, register_user

init_db()
print("Officer created:", register_user("Officer Test", "8888888888", "officer123", "officer", "Karur"))
print("Insurer created:", register_user("Insurer Test", "7777777777", "insurer123", "insurer", "Karur"))