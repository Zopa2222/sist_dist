from sqlalchemy import update
from sqlalchemy.orm import Session

from models import User


class UserRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_rut(self, rut: str):
        return self.session.get(User, rut)

    def get_by_username(self, username: str):
        return self.session.query(User).filter(User.username == username).one_or_none()

    def list_all(self):
        return self.session.query(User).order_by(User.nombreJuez.asc()).all()

    def save(self, user: User):
        self.session.add(user)
        self.session.commit()
        self.session.refresh(user)
        return user

    def deactivate_all(self):
        result = self.session.execute(update(User).values(status=False))
        self.session.commit()
        return result.rowcount or 0

    def set_status(self, rut: str, status: bool):
        user = self.get_by_rut(rut)
        if user is None:
            return False
        user.status = status
        self.session.commit()
        return True
