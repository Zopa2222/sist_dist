import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base
from models import OutboxEvent
from repository import UserRepository
from user_service import UserService


class UserServiceOutboxTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.session = sessionmaker(bind=engine)()
        self.service = UserService(UserRepository(self.session))

    def tearDown(self):
        self.session.close()

    def test_repeated_registration_is_idempotent(self):
        first, first_password = self.service.register_user(
            "11-1", "Judge Test", "A"
        )
        second, second_password = self.service.register_user(
            "11-1", "Judge Test", "A"
        )

        self.assertEqual(first.rutJuez, second.rutJuez)
        self.assertEqual(first_password, second_password)
        self.assertEqual(self.session.query(OutboxEvent).count(), 1)

    def test_status_change_is_committed_with_outbox(self):
        self.service.register_user("22-2", "Judge Status", "E")
        self.assertTrue(self.service.set_user_status("22-2", False))

        self.assertFalse(self.service.get_user("22-2").status)
        self.assertEqual(self.session.query(OutboxEvent).count(), 2)


if __name__ == "__main__":
    unittest.main()

