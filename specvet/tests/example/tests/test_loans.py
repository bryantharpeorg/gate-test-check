from library.loans import Loan


def test_a_book_is_late_after_its_day():
    assert Loan("Emma", 3).is_late(4)
