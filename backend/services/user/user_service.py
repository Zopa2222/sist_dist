import re
import unicodedata

import bcrypt
from sqlalchemy.exc import IntegrityError

from config import settings
from models import User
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
        password_hash = self._hash_password(plain_password)

        user = self.repository.get_by_rut(rut)
        if user is None:
            user = User(
                rutJuez=rut,
                nombreJuez=nombre,
                brevet=brevet,
                status=True,
                username=username,
                password=password_hash,
            )
        else:
            user.nombreJuez = nombre
            user.brevet = brevet
            user.status = True
            user.username = username
            user.password = password_hash

        try:
            return self.repository.save(user), plain_password
        except IntegrityError as exc:
            raise ValueError("username already exists for another user") from exc

    def deactivate_all_users(self):
        return self.repository.deactivate_all()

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
        return self.repository.save(admin)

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
        return self.repository.set_status(rut.strip(), status)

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
