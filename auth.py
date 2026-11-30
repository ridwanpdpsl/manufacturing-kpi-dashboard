
import streamlit as st

from database import read_master_data


def require_login():

    if not st.user.is_logged_in:
        st.title("PDP SOLO")
        st.subheader("Production Data Platform")
        st.write("Please sign in to access the system.")

        if st.button("Sign in with Google"):
            st.login()

        st.stop()

    email = str(
        st.user.get("email", "")
    ).strip().lower()

    if not email or st.user.get("email_verified") is not True:
        st.error("Google email could not be verified.")

        if st.button("Logout"):
            st.logout()

        st.stop()

    try:
        users = read_master_data("MASTER_USER")

    except Exception as e:

        response = getattr(e, "response", None)
        status = getattr(response, "status_code", None)

        print(
            f"User database error: "
            f"{type(e).__name__}, HTTP status: {status}"
        )

        if status == 429:
            st.error(
                "Database request limit reached. "
                "Please wait 60 seconds and try again."
            )
        else:
            st.error("Unable to access user database.")

        if st.button("Retry connection"):
            st.rerun()

        if st.button("Logout"):
            st.logout()

        st.stop()

    matches = [
        user for user in users
        if str(user.get("email", "")).strip().lower() == email
    ]

    if len(matches) != 1:
        st.error(
            "Access Denied. User is not uniquely registered."
        )

        if st.button("Logout"):
            st.logout()

        st.stop()

    user = matches[0]

    is_active = str(
        user.get("is_active", "")
    ).strip().upper() == "TRUE"

    if not is_active:
        st.error("Your account is inactive.")

        if st.button("Logout"):
            st.logout()

        st.stop()

    return user


def show_user_sidebar(user):

    st.sidebar.divider()

    st.sidebar.caption("Logged in as")

    st.sidebar.write(
        user.get("full_name", "")
    )

    st.sidebar.write(
        user.get("email", "")
    )

    st.sidebar.write(
        "Role: " + str(user.get("role", ""))
    )

    st.sidebar.write(
        "Department: " + str(user.get("department", ""))
    )

    if st.sidebar.button("Logout"):
        st.logout()


def has_role(user, allowed_roles):

    role = str(
        user.get("role", "")
    ).strip().upper()

    return role in allowed_roles
