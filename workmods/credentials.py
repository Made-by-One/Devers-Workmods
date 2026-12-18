"""Store author credentials outside the portable preferences file."""
SERVICE = "studio.madebyone.devers.workmods"
ACCOUNT = "github"


def read_token():
    try:
        import keyring
        return keyring.get_password(SERVICE, ACCOUNT) or ""
    except Exception:
        return ""


def store_token(token):
    try:
        import keyring
        if token:
            keyring.set_password(SERVICE, ACCOUNT, token)
            return keyring.get_password(SERVICE, ACCOUNT) == token
        if keyring.get_password(SERVICE, ACCOUNT):
            keyring.delete_password(SERVICE, ACCOUNT)
        return not keyring.get_password(SERVICE, ACCOUNT)
    except Exception:
        return False
