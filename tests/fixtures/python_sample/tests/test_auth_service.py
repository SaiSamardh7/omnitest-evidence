from app.auth_service import authenticate


def test_authenticate_accepts_known_credentials():
    assert authenticate("demo", "correct-horse")

