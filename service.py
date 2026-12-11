from models import Booking, COMPUTER_TYPES, Computer


class NotFoundError(ValueError):
    pass


class ValidationError(ValueError):
    pass


def validate_hours(hours, computer):
    if type(hours) is not int or hours <= 0:
        raise ValidationError("Количество часов должно быть положительным целым числом")
    if hours > computer.max_hours:
        raise ValidationError(f"Для типа «{computer.type}» максимум {computer.max_hours} ч.")


class GameClubService:
    def __init__(self):
        self.computers = {} # Словарь компьютеров
        self.bookings = {} # Словарь бронирования
        self.next_computer_id = 1
        self.next_booking_id = 1

    def create_computer(self, name, computer_type):
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("Имя компьютера должно быть непустой строкой")
        computer = Computer(self.next_computer_id, name, computer_type)
        self.computers[computer.id] = computer
        self.next_computer_id += 1
        return computer

    def create_booking(self, computer_id, customer_name, hours):
        if type(computer_id) is not int or computer_id <= 0:
            raise ValidationError("ID компьютера должен быть положительным целым числом")
        computer = self.get_computer(computer_id)

        if computer.status != "Доступен":
            raise ValidationError("Компьютер уже занят")

        if not isinstance(customer_name, str) or not customer_name.strip():
            raise ValidationError("Имя пользователя должно быть непустой строкой")

        validate_hours(hours, computer)

        total_price = hours * computer.hourly_price
        booking = Booking(self.next_booking_id, computer_id, customer_name, hours, total_price)
        self.bookings[booking.id] = booking
        self.next_booking_id += 1
        computer.status = "Занят"
        return booking

    def complete_booking(self, booking_id):
        if booking_id not in self.bookings:
            raise NotFoundError("Бронирование не найдено")

        booking = self.bookings[booking_id]

        if booking.status != "Активно":
            raise ValidationError("Бронирование уже не активно")

        computer = self.computers[booking.computer_id]

        booking.status = "Завершено"
        computer.status = "Доступен"
        return booking

    def cancel_booking(self, booking_id):
        if booking_id not in self.bookings:
            raise NotFoundError("Бронирование не найдено")

        booking = self.bookings[booking_id]

        if booking.status != "Активно":
            raise ValidationError("Бронирование неактивно, отменить нельзя")

        computer = self.computers[booking.computer_id]
        booking.status = "Отменено"
        computer.status = "Доступен"
        return booking

    def get_computer(self, computer_id): # получаем компьютер по отдельности
        if computer_id not in self.computers:
            raise NotFoundError("Компьютер не найден")

        return self.computers[computer_id]

    def get_computers(self): # получаем все компьютеры
        return list(self.computers.values())

    def filter_computers(self, computer_type=None, status=None):
        if computer_type is not None and computer_type not in COMPUTER_TYPES:
            raise ValidationError("Неизвестный тип компьютера")
        if status is not None and status not in ("Доступен", "Занят"):
            raise ValidationError("Неизвестный статус компьютера")

        result = []

        for computer in self.computers.values():
            if computer_type is not None and computer.type != computer_type:
                continue
            if status is not None and computer.status != status:
                continue

            result.append(computer)
        return result

    def get_booking(self, booking_id):
        if booking_id not in self.bookings:
            raise NotFoundError("Бронирование не найдено")
        return self.bookings[booking_id]

    def get_bookings(self):
        return list(self.bookings.values())

    def filter_bookings(self, status=None, computer_id=None):
        if status is not None and status not in ("Активно", "Завершено", "Отменено"):
            raise ValidationError("Неизвестный статус бронирования")

        result = []
        for booking in self.bookings.values():
            if status is not None and booking.status != status:
                continue

            if computer_id is not None and booking.computer_id != computer_id:
                continue
            result.append(booking)
        return result

    def update_computer(self, computer_id, name=None, computer_type=None):
        if computer_id not in self.computers:
            raise NotFoundError("Компьютер не найден")

        computer = self.computers[computer_id]

        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise ValidationError("Имя компьютера должно быть непустой строкой")

        if computer_type is not None:
            if computer.status == "Занят":
                raise ValidationError("Нельзя менять тип занятого компьютера")
            computer.set_type(computer_type)

        if name is not None:
            computer.name = name

        return computer

    def update_booking(self, booking_id, customer_name=None, hours=None):
        if booking_id not in self.bookings:
            raise NotFoundError("Бронирование не найдено")

        booking = self.bookings[booking_id]

        if booking.status != "Активно":
            raise ValidationError("Можно менять только активное бронирование")

        if customer_name is not None and (
            not isinstance(customer_name, str) or not customer_name.strip()
        ):
            raise ValidationError("Имя пользователя должно быть непустой строкой")
        if hours is not None:
            computer = self.computers[booking.computer_id]
            validate_hours(hours, computer)
            booking.hours = hours
            booking.total_price = hours * computer.hourly_price
        if customer_name is not None:
            booking.customer_name = customer_name

        return booking

    def delete_booking(self, booking_id):
        if booking_id not in self.bookings:
            raise NotFoundError("Бронирование не найдено")

        booking = self.bookings[booking_id]

        if booking.status == "Активно":
            computer = self.computers[booking.computer_id]
            computer.status = "Доступен"

        del self.bookings[booking_id]

    def delete_computer(self, computer_id):
        if computer_id not in self.computers:
            raise NotFoundError("Компьютер не найден")

        computer = self.computers[computer_id]

        if computer.status == "Занят":
            raise ValidationError("Нельзя удалить занятый компьютер")

        for booking in self.bookings.values():
            if booking.computer_id == computer_id:
                raise ValidationError("Сначала удалите связанные бронирования")

        del self.computers[computer_id]
