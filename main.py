import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs

from service import GameClubService, NotFoundError

MAX_BODY_SIZE = 64 * 1024
REQUEST_TIMEOUT = 3
ROUTE = re.compile(r"/(computers|bookings)(?:/([^/]+)(?:/(complete|cancel))?)?")

service = GameClubService()
service_lock = Lock()


class RequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def reject_json_constant(value):
    raise ValueError(f"Недопустимое значение JSON: {value}")


def encode_json(data):
    return json.dumps(data, ensure_ascii=False, default=vars).encode("utf-8", "backslashreplace")


class GameClubHandler(BaseHTTPRequestHandler):
    timeout = REQUEST_TIMEOUT

    def send_body(self, body, status):
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionError, TimeoutError):
            return

    def send_result(self, operation, *args, status=200, message=None):
        with service_lock:
            result = operation(*args)
            body = encode_json({"message": message} if message else result)
        self.send_body(body, status)

    def read_json(self):
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") is not None:
            raise RequestError(400, "Transfer-Encoding не поддерживается")
        if not lengths:
            raise RequestError(411, "Требуется Content-Length")
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0]):
            raise RequestError(400, "Некорректный Content-Length")

        size = lengths[0].lstrip("0") or "0"
        if len(size) > len(str(MAX_BODY_SIZE)) or int(size) > MAX_BODY_SIZE:
            raise RequestError(413, "Тело запроса слишком большое")

        body = bytearray()
        length = int(size)
        deadline = monotonic() + self.timeout
        try:
            while len(body) < length:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                self.connection.settimeout(remaining)
                chunk = self.rfile.read1(length - len(body))
                if not chunk:
                    raise RequestError(400, "Тело запроса получено не полностью")
                body.extend(chunk)
        except TimeoutError:
            raise RequestError(408, "Не удалось вовремя получить тело запроса")
        finally:
            self.connection.settimeout(self.timeout)

        try:
            data = json.loads(body.decode("utf-8"), parse_constant=reject_json_constant)
        except (ValueError, RecursionError):
            raise RequestError(400, "Некорректный JSON")
        if not isinstance(data, dict):
            raise RequestError(400, "Тело запроса должно быть JSON-объектом")
        return data

    def read_fields(self, fields):
        data = self.read_json()
        unknown = data.keys() - fields
        if unknown:
            raise RequestError(400, "Неизвестные поля: " + ", ".join(sorted(unknown)))
        if self.command == "POST":
            missing = fields - data.keys()
            if missing:
                raise RequestError(400, "Отсутствуют поля: " + ", ".join(sorted(missing)))
        elif not data:
            raise RequestError(400, "Укажите хотя бы одно поле для изменения")
        if any(value is None for value in data.values()):
            raise RequestError(400, "Значения полей не могут быть null")
        return data

    def read_filters(self, query, allowed):
        params = parse_qs(query, keep_blank_values=True, max_num_fields=16)
        if params.keys() - allowed or any(len(values) != 1 for values in params.values()):
            raise RequestError(400, "Некорректные параметры фильтрации")
        return {key: values[0] for key, values in params.items()}

    def handle_api(self):
        path, _, query = self.path.partition("?")
        try:
            match = ROUTE.fullmatch(path)
            if match is None:
                raise RequestError(404, "Маршрут не найден")
            resource, raw_id, action = match.groups()
            item_id = None if raw_id is None else int(raw_id)
            if item_id is not None and item_id <= 0:
                raise RequestError(400, "ID должен быть положительным целым числом")

            if action is not None:
                if resource != "bookings" or self.command != "POST":
                    raise RequestError(404, "Маршрут не найден")
                operation = service.complete_booking if action == "complete" else service.cancel_booking
                self.send_result(operation, item_id)
            elif resource == "computers":
                self.handle_computers(item_id, query)
            else:
                self.handle_bookings(item_id, query)
        except RequestError as error:
            self.send_body(encode_json({"error": str(error)}), error.status)
        except NotFoundError as error:
            self.send_body(encode_json({"error": str(error)}), 404)
        except ValueError as error:
            self.send_body(encode_json({"error": str(error)}), 400)

    def handle_computers(self, item_id, query):
        if self.command == "GET":
            if item_id is None:
                params = self.read_filters(query, {"type", "status"})
                self.send_result(service.filter_computers, params.get("type"), params.get("status"))
            else:
                self.send_result(service.get_computer, item_id)
        elif self.command == "POST" and item_id is None:
            data = self.read_fields({"name", "type"})
            self.send_result(service.create_computer, data["name"], data["type"], status=201)
        elif self.command == "PATCH" and item_id is not None:
            data = self.read_fields({"name", "type"})
            self.send_result(service.update_computer, item_id, data.get("name"), data.get("type"))
        elif self.command == "DELETE" and item_id is not None:
            self.send_result(service.delete_computer, item_id, message="Компьютер удален")
        else:
            raise RequestError(404, "Маршрут не найден")

    def handle_bookings(self, item_id, query):
        if self.command == "GET":
            if item_id is None:
                params = self.read_filters(query, {"status", "computer_id"})
                computer_id = int(params["computer_id"]) if "computer_id" in params else None
                if computer_id is not None and computer_id <= 0:
                    raise RequestError(400, "ID компьютера должен быть положительным целым числом")
                self.send_result(service.filter_bookings, params.get("status"), computer_id)
            else:
                self.send_result(service.get_booking, item_id)
        elif self.command == "POST" and item_id is None:
            data = self.read_fields({"computer_id", "customer_name", "hours"})
            self.send_result(
                service.create_booking, data["computer_id"], data["customer_name"], data["hours"],
                status=201,
            )
        elif self.command == "PATCH" and item_id is not None:
            data = self.read_fields({"customer_name", "hours"})
            self.send_result(service.update_booking, item_id, data.get("customer_name"), data.get("hours"))
        elif self.command == "DELETE" and item_id is not None:
            self.send_result(service.delete_booking, item_id, message="Бронирование удалено")
        else:
            raise RequestError(404, "Маршрут не найден")

    do_GET = handle_api
    do_POST = handle_api
    do_PATCH = handle_api
    do_DELETE = handle_api


if __name__ == "__main__":
    with ThreadingHTTPServer(("localhost", 8000), GameClubHandler) as server:
        print("Сервер запущен на http://localhost:8000")
        server.serve_forever()
