import streamlit as st

from database import init_db, register_user, login_user
import farmer
import officer
import insurer

st.set_page_config(page_title="HarvestProof", page_icon="🌾", layout="wide")

init_db()

if "user" not in st.session_state:
    st.session_state.user = None


def show_login_page():
    st.title("🌾 HarvestProof")
    st.caption("AI-verified crop damage claims")

    tab_login, tab_register = st.tabs(["Login", "Register"])

    with tab_login:
        phone = st.text_input("Phone number", key="login_phone")
        password = st.text_input("Password", type="password", key="login_pass")
        if st.button("Login"):
            user = login_user(phone, password)
            if user:
                st.session_state.user = user
                st.rerun()
            else:
                st.error("Wrong phone number or password.")

    with tab_register:
        name = st.text_input("Full name")
        reg_phone = st.text_input("Phone number", key="reg_phone")
        reg_pass = st.text_input("Password", type="password", key="reg_pass")
        village = st.text_input("Village")
        # all 3 roles open for now, will restrict later
        role = st.selectbox("I am a", ["farmer", "officer", "insurer"])
        if st.button("Register"):
            if name == "" or reg_phone == "" or reg_pass == "":
                st.error("Name, phone and password are required.")
            elif register_user(name, reg_phone, reg_pass, role, village):
                st.success("Registered. Now go to the Login tab.")
            else:
                st.error("This phone number is already registered.")


def show_app():
    user = st.session_state.user

    st.sidebar.write(f"Logged in as **{user['name']}**")
    st.sidebar.write(f"Role: {user['role']}")
    if st.sidebar.button("Logout"):
        st.session_state.user = None
        st.rerun()

    if user["role"] == "farmer":
        farmer.show(user)
    elif user["role"] == "officer":
        officer.show(user)
    elif user["role"] == "insurer":
        st.title("Insurer Dashboard")
        insurer.show(user)


if st.session_state.user is None:
    show_login_page()
else:
    show_app()