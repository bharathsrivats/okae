"""A quiz must never show a child a false sum. Regression: Box 2, 2026-11-06, a Grade 4
quiz printed "d) 50 × 9 × 2 = 80"."""
from app.services.arith_check import false_statements as bad


def test_the_live_slip_is_caught():
    assert bad("d) 50 × 9 × 2 = 80") == ["50 × 9 × 2 = 80"]


def test_true_statements_pass():
    for s in ("9 + 16 = 25", "3/6 + 2/6 = 5/6", "1/2 + 1/3 = 5/6", "3/4 + 1/2 = 5/4",
              "1 × 3 = 3", "2 + 3 × 4 = 14", "5/6 = 0.833", "10 - 4 = 6", "12 ÷ 4 = 3",
              "6 * 7 = 42", "3 x 4 = 12", "7 · 8 = 56", "1/2 = 3/6"):
        assert bad(s) == [], s


def test_wrong_in_spanish_text_and_in_answer_keys():
    assert bad("Entonces, 1/2 + 1/3 = 2/5.") == ["1/2 + 1/3 = 2/5"]
    assert bad("Expected: 3 x 4 = 7") == ["3 x 4 = 7"]
    assert bad("7 + 5 = 13 and 2 + 2 = 4") == ["7 + 5 = 13"]


def test_things_it_must_leave_alone():
    for s in ("x + 2 = 5", "3^2 + 4^2 = 25", "3² + 4² = 25", "17 ÷ 5 = 3 remainder 2",
              "17 ÷ 5 = 3 R 2", "2,5 + 1,5 = 4", "1,000 + 2,000 = 3,000",
              "1/2 + 2 = 2 1/2", "(3+2)/6 = 5/6", "25% of 80 = 20", "-3 + 5 = 2",
              "2 + 3 = 5x", "4 + 4 = 8 + 0", "a = 3 + 4", "25 = 25", "1/0 + 1 = 2"):
        assert bad(s) == [], s


def test_a_written_fraction_is_one_number_when_dividing():
    """"1/2 ÷ 1/4 = 2" is true: the divisor is the fraction 1/4, not 1 and then a second division by 4.
    Found 2026-11-12 while checking the chat arithmetic gate's own replies: the checker read it left to
    right (1/2 ÷ 1 ÷ 4 = 1/8), called a correct statement false and would have dropped a correct quiz
    question."""
    assert bad("1/2 ÷ 1/4 = 2") == []
    assert bad("6 ÷ 3/4 = 8") == []
    assert bad("3/4 ÷ 2 = 3/8") == []
    assert bad("1/2 ÷ 1/4 = 1/8") == ["1/2 ÷ 1/4 = 1/8"]
    assert bad("6 ÷ 3/4 = 1/2") == ["6 ÷ 3/4 = 1/2"]
    # unchanged readings
    assert bad("8/2/2 = 2") == []
    assert bad("12 / 4 = 3") == []
    assert bad("3/4 × 2/3 = 1/2") == []
    assert bad("1/2 + 1/3 = 5/6") == []
    assert bad("1.5/2 = 0.75") == []
    assert bad("1/0 ÷ 2 = 3") == []
