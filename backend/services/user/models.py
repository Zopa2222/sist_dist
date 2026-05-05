from sqlalchemy import Boolean, Column, String

from database import Base


class User(Base):
    __tablename__ = "users"

    rutJuez = Column(String(32), primary_key=True)
    nombreJuez = Column(String(255), nullable=False)
    brevet = Column(String(64), nullable=False, default="")
    status = Column(Boolean, nullable=False, default=True)
    username = Column(String(255), nullable=False, unique=True, index=True)
    password = Column(String(255), nullable=False)
