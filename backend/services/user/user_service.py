import re
import unicodedata

import bcrypt
from sqlalchemy.exc import IntegrityError

from config import settings
from models import User
from messaging import events_pb2
from messaging.outbox import build_event
from repository import UserRepository


class UserService:
    def __init__(self, repository: UserRepository):
        self.repository = repository

    def register_user(self, rut: str, nombre: str, brevet: str):
        rut = rut.strip()
        nombre = " ".join(nombre.strip().split())
        brevet = brevet.strip()
        if not rut or not nombre:
            raise ValueError("rut and nombre are required")

        username = self._generate_username(nombre)
        plain_password = self._generate_initial_password(nombre, rut)

        user = self.repository.get_by_rut(rut)
        if user is None:
            user = User(
                rutJuez=rut,
                nombreJuez=nombre,
                brevet=brevet,
                status=True,
                username=username,
                password=self._hash_password(plain_password),
            )
        else:
            if (
                user.nombreJuez == nombre
                and user.brevet == brevet
                and user.status is True
                and user.username == username
            ):
                return user, plain_password
            user.nombreJuez = nombre
            user.brevet = brevet
            user.status = True
            user.username = username
            # Reimporting a roster must not reset an existing judge's password.

        try:
            saved = self.repository.save(user)
            self.repository.session.add(
                build_event(
                    "gimnasia.user.user-registered",
                    saved.rutJuez,
                    events_pb2.UserRegistered(
                        rut=saved.rutJuez,
                        name=saved.nombreJuez,
                        brevet=saved.brevet,
                        username=saved.username,
                        active=saved.status,
                    ),
                )
            )
            self.repository.session.commit()
            self.repository.session.refresh(saved)
            return saved, plain_password
        except IntegrityError as exc:
            self.repository.session.rollback()
            raise ValueError("username already exists for another user") from exc

    def deactivate_all_users(self):
        users = [user for user in self.repository.list_all() if user.status]
        affected = self.repository.deactivate_all()
        for user in users:
            self.repository.session.add(
                build_event(
                    "gimnasia.user.user-status-changed",
                    user.rutJuez,
                    events_pb2.UserStatusChanged(rut=user.rutJuez, active=False),
                )
            )
        self.repository.session.commit()
        return affected

    def ensure_admin_user(self):
        values = settings.admin_values
        configured = {key: value.strip() for key, value in values.items()}
        present = [key for key, value in configured.items() if value]
        if not present:
            return None
        if len(present) != len(configured):
            missing = sorted(set(configured) - set(present))
            raise ValueError(
                "admin configuration is incomplete: " + ", ".join(missing)
            )

        existing = self.repository.get_by_rut(configured["rut"])
        if existing is not None:
            return existing
        existing_username = self.repository.get_by_username(configured["username"])
        if existing_username is not None:
            raise ValueError("admin username already exists for another user")

        admin = User(
            rutJuez=configured["rut"],
            nombreJuez=configured["nombre"],
            brevet=configured["brevet"],
            status=True,
            username=configured["username"].lower(),
            password=self._hash_password(configured["password"]),
        )
        saved = self.repository.save(admin)
        self.repository.session.add(
            build_event(
                "gimnasia.user.user-registered",
                saved.rutJuez,
                events_pb2.UserRegistered(
                    rut=saved.rutJuez,
                    name=saved.nombreJuez,
                    brevet=saved.brevet,
                    username=saved.username,
                    active=saved.status,
                ),
            )
        )
        self.repository.session.commit()
        self.repository.session.refresh(saved)
        return saved

    def login(self, username: str, password: str):
        user = self.repository.get_by_username(username.strip().lower())
        if user is None or not user.status:
            return {"status": "invalid", "rut": "", "brevet": ""}
        if not bcrypt.checkpw(password.encode("utf-8"), user.password.encode("utf-8")):
            return {"status": "invalid", "rut": "", "brevet": ""}
        return {"status": "ok", "rut": user.rutJuez, "brevet": user.brevet}

    def get_user(self, rut: str):
        return self.repository.get_by_rut(rut.strip())

    def list_users(self):
        return self.repository.list_all()

    def set_user_status(self, rut: str, status: bool):
        rut = rut.strip()
        changed = self.repository.set_status(rut, status)
        if not changed:
            self.repository.session.rollback()
            return False
        self.repository.session.add(
            build_event(
                "gimnasia.user.user-status-changed",
                rut,
                events_pb2.UserStatusChanged(rut=rut, active=status),
            )
        )
        self.repository.session.commit()
        return True

    @staticmethod
    def _generate_username(nombre: str):
        normalized = unicodedata.normalize("NFKD", nombre)
        ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-z0-9]", "", ascii_name.lower())

    @staticmethod
    def _generate_initial_password(nombre: str, rut: str):
        initials = "".join(part[0].upper() for part in nombre.split() if part)
        rut_digits = re.sub(r"[^0-9kK]", "", rut).upper()
        return f"{initials}{rut_digits}"

    @staticmethod
    def _hash_password(password: str):
        salt = bcrypt.gensalt(rounds=settings.bcrypt_rounds)
        return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")
