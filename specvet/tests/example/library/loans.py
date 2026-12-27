"""Which books are lent, and since when."""


class Loan:
    def __init__(self, book, due):
        self.book, self.due = book, due

    def is_late(self, today):
        return today > self.due


def open_loans(loans, today):
    return [loan for loan in loans if loan.is_late(today)]
