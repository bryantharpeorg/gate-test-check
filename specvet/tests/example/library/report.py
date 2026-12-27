from library.loans import open_loans


def print_report(loans, today):
    for loan in open_loans(loans, today):
        print(loan.book)
