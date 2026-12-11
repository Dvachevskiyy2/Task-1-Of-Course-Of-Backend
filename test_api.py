import json
import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPResponse
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

from main import GameClubHandler
from service import GameClubService


class GameClubApiTests(unittest.TestCase):
    def setUp(self):
        service_patch = patch("main.service", GameClubService())
        service_patch.start()
        self.addCleanup(service_patch.stop)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), GameClubHandler)
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, expected_status, data=None):
        body = json.dumps(data) if data is not None else None
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            headers = {"Content-Type": "application/json"} if body else {}
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            result = json.loads(response.read())
            if isinstance(expected_status, tuple):
                self.assertIn(response.status, expected_status, result)
            else:
                self.assertEqual(response.status, expected_status, result)
            return result
        finally:
            connection.close()

    def create_computer(self):
        return self.request("POST", "/computers", 201, {"name": "PC-1", "type": "Игровой"})

    def create_booking(self, computer_id, hours=3):
        data = {"computer_id": computer_id, "customer_name": "Иван", "hours": hours}
        return self.request("POST", "/bookings", 201, data)

    def test_booking_price_is_recalculated_when_hours_change(self):
        computer = self.create_computer()
        path = "/computers/" + str(computer["id"])
        computer = self.request("PATCH", path, 200, {"type": "Стандарт"})
        self.assertEqual(computer["hourly_price"], 100)

        booking = self.create_booking(computer["id"])
        self.assertEqual(booking["total_price"], 300)
        booking_path = "/bookings/" + str(booking["id"])
        updated = self.request("PATCH", booking_path, 200, {"hours": 5})
        self.assertEqual(updated["total_price"], 500)
        completed = self.request("POST", booking_path + "/complete", 200)
        self.assertEqual(completed["status"], "Завершено")
        self.assertEqual(self.request("GET", path, 200)["status"], "Доступен")

    def test_cancel_releases_computer_for_new_booking(self):
        computer = self.create_computer()
        booking = self.create_booking(computer["id"])
        cancelled = self.request("POST", f"/bookings/{booking['id']}/cancel", 200)
        self.assertEqual(cancelled["status"], "Отменено")

        available = self.request("GET", f"/computers/{computer['id']}", 200)
        self.assertEqual(available["status"], "Доступен")
        new_booking = self.create_booking(computer["id"])
        self.assertNotEqual(new_booking["id"], booking["id"])
        self.assertEqual(new_booking["total_price"], 600)

    def test_missing_resources_return_404(self):
        for method, path, data in (
            ("GET", "/computers/1", None),
            ("GET", "/bookings/1", None),
            ("PATCH", "/computers/1", {"name": "PC-1"}),
            ("DELETE", "/bookings/1", None),
            ("POST", "/bookings/1/complete", None),
            ("POST", "/bookings/1/cancel", None),
            ("POST", "/bookings", {"computer_id": 1, "customer_name": "Иван", "hours": 3}),
        ):
            with self.subTest(method=method, path=path):
                self.assertIn("error", self.request(method, path, 404, data))

    def test_invalid_field_types_return_400(self):
        computer = self.create_computer()
        booking_data = {"computer_id": computer["id"], "customer_name": "Иван", "hours": 3}
        for path, data in (
            ("/computers", {"name": None, "type": "Игровой"}),
            ("/computers", {"name": "PC-2", "type": []}),
            ("/bookings", {**booking_data, "computer_id": True}),
            ("/bookings", {**booking_data, "computer_id": "1"}),
            ("/bookings", {**booking_data, "customer_name": 100}),
            ("/bookings", {**booking_data, "hours": True}),
        ):
            with self.subTest(path=path, data=data):
                self.assertIn("error", self.request("POST", path, 400, data))

        computer_path = f"/computers/{computer['id']}"
        self.assertIn("error", self.request("PATCH", computer_path, 400, {"name": None}))
        self.assertEqual(self.request("GET", computer_path, 200), computer)
        self.assertEqual(self.request("GET", "/bookings", 200), [])

    def test_invalid_patch_leaves_objects_unchanged(self):
        computer = self.create_computer()
        computer_path = f"/computers/{computer['id']}"
        self.request("PATCH", computer_path, 400, {"name": "PC-2", "type": "Неизвестный"})
        self.assertEqual(self.request("GET", computer_path, 200), computer)

        booking = self.create_booking(computer["id"])
        booking_path = f"/bookings/{booking['id']}"
        self.request("PATCH", booking_path, 400, {"customer_name": "Пётр", "hours": 0})
        self.assertEqual(self.request("GET", booking_path, 200), booking)

        self.request("PATCH", computer_path, 400, {"name": "PC-2", "type": "Стандарт"})
        self.assertEqual(self.request("GET", computer_path, 200)["name"], computer["name"])


    def test_booking_limits_depend_on_computer_type(self):
        standard = self.request("POST", "/computers", 201, {"name": "PC-S", "type": "Стандарт"})
        gaming = self.create_computer()
        data = {"computer_id": standard["id"], "customer_name": "Иван", "hours": 7}
        self.request("POST", "/bookings", 400, data)
        self.create_booking(standard["id"], hours=6)
        booking = self.create_booking(gaming["id"], hours=12)

        booking_path = f"/bookings/{booking['id']}"
        self.request("PATCH", booking_path, 400, {"hours": 13})
        self.assertEqual(self.request("GET", booking_path, 200), booking)

    def test_slow_body_does_not_block_another_request(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as conn:
            conn.sendall(b"POST /computers HTTP/1.1\r\nHost: localhost\r\nContent-Length: 20\r\n\r\n{")
            self.assertEqual(self.request("GET", "/computers", 200), [])
            with HTTPResponse(conn) as response:
                response.begin()
                self.assertEqual(response.status, 408)
                self.assertIn("error", json.load(response))

    def test_parallel_requests_cannot_book_same_computer_twice(self):
        computer = self.create_computer()
        data = {"computer_id": computer["id"], "customer_name": "Иван", "hours": 1}
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.request, "POST", "/bookings", (201, 400), data)
            second = pool.submit(self.request, "POST", "/bookings", (201, 400), data)
            responses = [first.result(), second.result()]

        self.assertEqual(sum("error" in result for result in responses), 1)
        self.assertEqual(len(self.request("GET", "/bookings", 200)), 1)


if __name__ == "__main__":
    unittest.main()
